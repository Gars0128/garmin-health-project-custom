"""LLM coach — returns a watch-sized brief. Falls back to rules if no API key."""

from __future__ import annotations

import json
import logging
import re
from datetime import datetime, timezone

from .llm import chat
from .readiness import explain
from .config import Settings
from .models import BriefRequest, BriefResponse, WeekFeatures

logger = logging.getLogger(__name__)


SYSTEM_PROMPT = """Ты — личный фитнес-коуч и wellness-аналитик пользователя Garmin.
НЕ ставь медицинских диагнозов и не назначай лечение.
Говори коротко, по делу, на русском.
Ответ СТРОГО JSON-объект:
{
  "title": "до 28 символов",
  "lines": ["до 4 строк", "каждая до 42 символов"],
  "tone": "good|ok|caution|rest"
}
tone=rest если нужно восстановление; caution если нагрузку снизить; good если всё отлично.
Никакого markdown, никаких лишних ключей."""


def _clip(text: str, n: int) -> str:
    text = re.sub(r"\s+", " ", text or "").strip()
    if len(text) <= n:
        return text
    return text[: n - 1].rstrip() + "…"


def _tone_from_flags(features: WeekFeatures) -> str:
    r = features.readiness
    if r and r.get("score") is not None:
        s = r["score"]
        return "good" if s >= 70 else "ok" if s >= 45 else "rest"
    if features.low_recovery_flag or features.sleep_debt_flag:
        return "rest"
    if features.high_stress_flag:
        return "caution"
    return "good"


def rule_based_brief(features: WeekFeatures, snap: BriefRequest, settings: Settings) -> BriefResponse:
    tone = _tone_from_flags(features)
    today = features.days[-1] if features.days else None

    if tone == "rest":
        title = "Нужно восстановление"
        lines = [
            f"Сон ~{features.avg_sleep_hours or '?'}ч / 7д",
            f"Стресс ср. {features.avg_stress or '?'}",
            "Сегодня: легко / прогулка",
            "Ложись раньше на 30–45м",
        ]
    elif tone == "caution":
        title = "Стресс повышен"
        lines = [
            f"Стресс ср. {features.avg_stress or '?'}",
            f"RHR ср. {features.avg_resting_hr or '?'}",
            "Без интервалов сегодня",
            "Дыхание 5м + зона 2",
        ]
    else:
        title = "Форма хорошая"
        lines = [
            f"Сон ~{features.avg_sleep_hours or '?'}ч",
            f"Шаги ср. {int(features.avg_steps) if features.avg_steps else '?'}",
            "Можно цель дня",
            "Следи за пульсом в пике",
        ]

    r = features.readiness
    if r and r.get("score") is not None:
        # своя норма важнее общих порогов: причины отклонений идут первыми строками
        title = f"{r['label']} · {r['score']}"
        sl = next((f for f in r["factors"] if f["metric"] == "sleep_min"), None)
        sleep = [f"Сон {sl['value'] / 60:.1f}ч, норма {sl['norm'] / 60:.1f}ч"] if sl else []
        lines = (r["flags"] + explain(r) + sleep + lines)[:4]
    if snap.body_battery is not None:
        lines[0] = _clip(f"BB сейчас {snap.body_battery} · " + lines[0], settings.max_line_chars)
    if today and today.sleep_score is not None and not (r and r.get("score") is not None):
        lines[1] = _clip(f"Сон-скор {today.sleep_score} · " + lines[1], settings.max_line_chars)

    return BriefResponse(
        date=features.as_of.isoformat(),
        title=_clip(title, settings.max_title_chars),
        lines=[_clip(x, settings.max_line_chars) for x in lines[: settings.max_lines]],
        tone=tone,  # type: ignore[arg-type]
        cached=False,
        generated_at=datetime.now(timezone.utc).isoformat(timespec="seconds").replace("+00:00", "Z"),
    )


def _features_payload(features: WeekFeatures, snap: BriefRequest) -> dict:
    return {
        "as_of": features.as_of.isoformat(),
        "avg_sleep_hours": features.avg_sleep_hours,
        "avg_stress": features.avg_stress,
        "avg_resting_hr": features.avg_resting_hr,
        "avg_steps": features.avg_steps,
        "flags": {
            "sleep_debt": features.sleep_debt_flag,
            "high_stress": features.high_stress_flag,
            "low_recovery": features.low_recovery_flag,
        },
        "notes": features.notes,
        "readiness": features.readiness,
        "last_3_days": [
            {
                "day": d.day.isoformat(),
                "sleep_h": d.sleep_hours,
                "sleep_score": d.sleep_score,
                "stress": d.avg_stress,
                "rhr": d.resting_hr,
                "steps": d.steps,
                "bb_hi": d.body_battery_high,
                "bb_lo": d.body_battery_low,
            }
            for d in features.days[-3:]
        ],
        "watch_now": snap.model_dump(exclude_none=True),
    }


def _parse_brief_json(raw: str, features: WeekFeatures, settings: Settings) -> BriefResponse:
    # Claude sometimes wraps JSON in ``` fences
    text = raw.strip()
    if text.startswith("```"):
        text = re.sub(r"^```(?:json)?\s*", "", text)
        text = re.sub(r"\s*```$", "", text)
    data = json.loads(text)
    title = _clip(str(data.get("title") or "Совет"), settings.max_title_chars)
    lines_in = data.get("lines") or []
    if not isinstance(lines_in, list):
        lines_in = [str(lines_in)]
    lines = [_clip(str(x), settings.max_line_chars) for x in lines_in][: settings.max_lines]
    while len(lines) < 2:
        lines.append("Данных мало — обнови позже")
    tone = str(data.get("tone") or _tone_from_flags(features))
    if tone not in {"good", "ok", "caution", "rest"}:
        tone = _tone_from_flags(features)
    return BriefResponse(
        date=features.as_of.isoformat(),
        title=title,
        lines=lines,
        tone=tone,  # type: ignore[arg-type]
        cached=False,
        generated_at=datetime.now(timezone.utc).isoformat(timespec="seconds").replace("+00:00", "Z"),
    )


def llm_brief(features: WeekFeatures, snap: BriefRequest, settings: Settings) -> BriefResponse:
    user = {
        "task": "Собери утренний/дневной совет для часов Garmin (виджет).",
        "data": _features_payload(features, snap),
    }
    try:
        raw = chat(settings, SYSTEM_PROMPT, json.dumps(user, ensure_ascii=False), max_tokens=400)
        return _parse_brief_json(raw or "{}", features, settings)
    except Exception as exc:  # noqa: BLE001
        logger.exception("LLM brief failed: %s", exc)
        fallback = rule_based_brief(features, snap, settings)
        fallback.lines = ([_clip("LLM offline · rule brief", settings.max_line_chars)] + fallback.lines)[: settings.max_lines]
        return fallback
