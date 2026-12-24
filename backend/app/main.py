"""Jarvis API for Garmin Venu 2 AI Health widget."""

from __future__ import annotations

import logging
import os
import secrets
from datetime import datetime, timezone
from typing import Annotated

from fastapi import BackgroundTasks, Depends, FastAPI, Header, HTTPException, Query
from fastapi.middleware.cors import CORSMiddleware

from .collect import collect
from .coach import _clip, _tone_from_flags, llm_brief, rule_based_brief
from .config import Settings, get_settings, local_now
from .daily import expected_night, load_rows, merge_into
from .features import build_features
from .night import from_watch
from .readiness import latest
from .telegram_bot import Telegram, answer, handle, just_posted, post_status, posted_today, refresh, route
from .garmin_service import GarminService, demo_week
from .report import body
from .models import AlertRequest, BriefRequest, BriefResponse, ErrorResponse, WatchSnapshot, WeekFeatures

logging.basicConfig(level=logging.INFO)
logging.getLogger("httpx").setLevel(logging.WARNING)  # httpx пишет URL запроса, а в URL Telegram лежит токен бота
logger = logging.getLogger("jarvis")

app = FastAPI(title="Jarvis Garmin Coach", version="0.1.0")
app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_methods=["*"],
    allow_headers=["*"],
)

# In-memory last brief for watch offline cache via GET without regen
_LAST_BRIEF: BriefResponse | None = None


def _utcnow() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="seconds").replace("+00:00", "Z")


def require_token(
    settings: Annotated[Settings, Depends(get_settings)],
    x_jarvis_token: Annotated[str | None, Header(alias="X-Jarvis-Token")] = None,
    token: Annotated[str | None, Query()] = None,
) -> None:
    expected = settings.jarvis_api_token
    # без настоящего токена закрыто: эндпоинты отдают данные о здоровье и тратят Grok
    if not expected or expected == "change-me" or not secrets.compare_digest(x_jarvis_token or token or "", expected):
        raise HTTPException(status_code=401, detail="invalid token")


@app.get("/health")
def health():
    return {"ok": True, "service": "jarvis-garmin", "ts": _utcnow()}


@app.get("/v1/contract")
def contract():
    """Document the watch payload — keep in sync with Connect IQ parser."""
    return {
        "endpoint": "POST /v1/brief",
        "auth": "Header X-Jarvis-Token or ?token=",
        "request": {
            "locale": "ru",
            "body_battery": "0-100 optional",
            "stress": "0-100 optional",
            "heart_rate": "optional",
            "steps": "optional",
        },
        "response": {
            "ok": True,
            "v": 1,
            "date": "YYYY-MM-DD",
            "title": "<=28 chars",
            "lines": ["<=4 items", "each <=42 chars"],
            "tone": "good|ok|caution|rest",
            "cached": False,
            "generated_at": "ISO-8601 Z",
        },
        "pulls_7d": [
            "steps/calories/intense minutes",
            "resting HR",
            "sleep score + duration (+ deep/rem if present)",
            "avg/max stress",
            "body battery high/low",
        ],
    }


@app.get("/v1/features", response_model=WeekFeatures)
def features(
    _: Annotated[None, Depends(require_token)],
    settings: Annotated[Settings, Depends(get_settings)],
    demo: bool = Query(False, description="Use offline sample week"),
    days: int = Query(7, ge=3, le=14),
):
    use_demo = demo or not settings.garmin_email or not settings.garmin_password
    week = demo_week() if use_demo else GarminService(settings).fetch_week(days=days)
    return build_features(week)


@app.get("/v1/brief/last", response_model=BriefResponse, responses={404: {"model": ErrorResponse}})
def last_brief(_: Annotated[None, Depends(require_token)]):
    if _LAST_BRIEF is None:
        raise HTTPException(status_code=404, detail="no brief yet")
    cached = _LAST_BRIEF.model_copy()
    cached.cached = True
    return cached


@app.post("/v1/brief", response_model=BriefResponse)
@app.get("/v1/brief", response_model=BriefResponse)
def brief(
    _: Annotated[None, Depends(require_token)],
    settings: Annotated[Settings, Depends(get_settings)],
    body: BriefRequest | None = None,
    demo: bool = Query(False),
    rules_only: bool = Query(False, description="Skip LLM, use deterministic rules"),
):
    global _LAST_BRIEF
    snap = body or BriefRequest()

    use_demo = demo or not settings.garmin_email or not settings.garmin_password
    try:
        week = demo_week() if use_demo else GarminService(settings).fetch_week(days=7)
    except Exception as exc:  # noqa: BLE001
        logger.exception("Garmin fetch failed, falling back to demo: %s", exc)
        week = demo_week()

    feats = build_features(week)
    try:
        if not os.path.exists(settings.daily_csv):  # облако: таблицы на диске нет, собираем из Garmin
            collect(settings, days=settings.collect_days)
        feats.readiness = latest(settings.daily_csv)
    except OSError as exc:
        logger.warning("readiness: %s", exc)
    if rules_only or not settings.llm_api_key:
        result = rule_based_brief(feats, snap, settings)
    else:
        result = llm_brief(feats, snap, settings)

    _LAST_BRIEF = result
    return result


@app.post("/v1/watch-report", response_model=BriefResponse)
def watch_report(
    _: Annotated[None, Depends(require_token)],
    settings: Annotated[Settings, Depends(get_settings)],
    snap: WatchSnapshot,
    background: BackgroundTasks,
):
    """Нажали на часах: сразу отвечаем % восстановления для экрана тела, разбор Grok уходит в Telegram после ответа.
    Ждать Grok в запросе нельзя: 10+ с через телефон, Garmin Connect обрывает и повторяет запрос -> дубли и зависание."""
    live = snap.model_dump(exclude_none=True, exclude=SERIES)
    refresh(settings)
    _add_night(settings, from_watch(snap.hr_series, snap.stress_series, local_now(settings)))
    r = latest(settings.daily_csv) if os.path.exists(settings.daily_csv) else None
    b = body(r, live, expected_night(local_now(settings)))
    new = not just_posted(Telegram(settings.telegram_bot_token), settings, has_night=bool(b["parts"]))
    if new:
        background.add_task(_status_job, settings, live)
    feats = WeekFeatures(as_of=local_now(settings).date(), days=[], readiness=r)
    return BriefResponse(
        date=feats.as_of.isoformat(),
        title=_clip(b["label"], settings.max_title_chars),
        lines=[_clip(b["advice"], settings.max_line_chars)],
        tone=_tone_from_flags(feats) if r and r.get("score") is not None else "ok",  # type: ignore[arg-type]
        generated_at=_utcnow(),
        score=b["score"],
        norm=b["norm"],
        level=b["level"],
        parts=b["parts"],
        week=b["week"],
        posted=new,
    )


SERIES = {"hr_series", "stress_series"}


def _add_night(settings: Settings, night: dict | None) -> None:
    """Ночь с часов заполняет пустоту, пока Garmin Connect не синхронизирован. Данные облака точнее и не затираются."""
    if night is None:
        return
    have = {r["date"]: r for r in load_rows(settings.daily_csv)}.get(night["row"]["date"], {})
    if not have.get("night_stress_avg"):
        merge_into(settings.daily_csv, [night["row"]])


@app.post("/v1/night")
def night_from_watch(
    _: Annotated[None, Depends(require_token)],
    settings: Annotated[Settings, Depends(get_settings)],
    snap: WatchSnapshot,
    background: BackgroundTasks,
):
    """Фон часов утром сам присылает ночь. sent=false — человек ещё спит, часы попробуют через 15 минут."""
    night = from_watch(snap.hr_series, snap.stress_series, local_now(settings))
    if night is None or not night["awake"]:
        return {"ok": True, "sent": False}
    if not posted_today(Telegram(settings.telegram_bot_token), settings):
        background.add_task(_night_job, settings, snap.model_dump(exclude_none=True, exclude=SERIES), night)
    return {"ok": True, "sent": True}


def _night_job(settings: Settings, live: dict, night: dict) -> None:
    refresh(settings)
    _add_night(settings, night)
    _status_job(settings, live)


def _status_job(settings: Settings, live: dict) -> None:
    try:
        post_status(Telegram(settings.telegram_bot_token), settings.telegram_chat_id, settings, "/now", live=live, fresh=False)
    except Exception as exc:  # noqa: BLE001 — ответ часам уже ушёл, остаётся только лог
        logger.warning("watch-report telegram: %s", type(exc).__name__)


@app.post("/v1/alert")
def alert(
    _: Annotated[None, Depends(require_token)],
    settings: Annotated[Settings, Depends(get_settings)],
    req: AlertRequest,
):
    """Фон часов увидел высокий стресс или пустую батарею: короткое предупреждение с протоколом в Telegram."""
    live = req.model_dump(exclude_none=True, exclude={"trigger", *SERIES})
    Telegram(settings.telegram_bot_token).send(settings.telegram_chat_id, answer("/alert", req.trigger, settings, live=live))
    return {"ok": True}


@app.post("/telegram/webhook")
def telegram_webhook(
    update: dict,
    settings: Annotated[Settings, Depends(get_settings)],
    secret: Annotated[str | None, Header(alias="X-Telegram-Bot-Api-Secret-Token")] = None,
):
    if not settings.telegram_webhook_secret or secret != settings.telegram_webhook_secret:
        raise HTTPException(status_code=401, detail="bad secret")
    r = route(update, settings)
    if r:
        try:
            handle(Telegram(settings.telegram_bot_token), *r, settings)
        except Exception as exc:  # noqa: BLE001 — 200 всё равно: иначе Telegram будет повторять апдейт
            logger.warning("webhook: %s", type(exc).__name__)
    return {"ok": True}


@app.get("/cron/morning")
def cron_morning(
    settings: Annotated[Settings, Depends(get_settings)],
    authorization: Annotated[str | None, Header()] = None,
):
    if not settings.cron_secret or authorization != f"Bearer {settings.cron_secret}":
        raise HTTPException(status_code=401, detail="bad cron secret")
    tg = Telegram(settings.telegram_bot_token)
    if not posted_today(tg, settings):  # обычно ночь уже прислали часы, cron только страхует
        post_status(tg, settings.telegram_chat_id, settings)
    return {"ok": True}


def main() -> None:
    import uvicorn

    settings = get_settings()
    uvicorn.run("app.main:app", host=settings.host, port=settings.port, reload=True)


if __name__ == "__main__":
    main()
