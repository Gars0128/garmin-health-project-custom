"""Telegram-бот Jarvis: /report, /week, /ask и утренняя рассылка. Запуск: python -m app.telegram_bot

Опрашивает Telegram сам (long polling), поэтому не нужен ни публичный адрес, ни HTTPS.
Отвечает только TELEGRAM_CHAT_ID. Пока он не задан, любому чату сообщает его id и больше ничего.
"""
from __future__ import annotations

import json
import logging
import os
import re
import subprocess
import sys
import time
from datetime import datetime

import httpx

from .collect import collect
from .config import Settings, get_settings, local_now
from .card import render
from .daily import expected_night, load_rows
from .llm import chat
from .report import ALERT_TASK, ALERT_TASKS, NO_NIGHT, SYSTEM, build, drop_false_alarm, head, humanize, plain_plan, prompt, render_text, view

logger = logging.getLogger("jarvis.bot")
BACKEND = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
HELP = (
    "Jarvis. Команды:\n"
    "/report — как я восстановился и что делать сегодня\n"
    "/week — разбор недели и тренды\n"
    "/ask вопрос — спросить про мои данные\n"
    "Каждое утро разбор приходит сам.\n"
    "Последний разбор закреплён наверху чата, старые сообщения удаляются, чтобы не копились."
)


def refresh(settings: Settings) -> None:
    """Подтягивает свежие дни: файлы с часов, если подключены кабелем, и облако Garmin. Ошибки не роняют ответ."""
    if os.name == "nt":  # кабель к часам бывает только у ПК
        script = os.path.join(BACKEND, "tools", "import_watch.ps1")
        try:
            subprocess.run(
                ["powershell", "-NoProfile", "-ExecutionPolicy", "Bypass", "-File", script, "-Archive", settings.garmin_archive],
                cwd=BACKEND, timeout=300, capture_output=True,
            )
        except (OSError, subprocess.SubprocessError) as exc:
            logger.warning("import_watch: %s", exc)
    try:
        collect(settings, days=settings.collect_days)
    except Exception as exc:  # noqa: BLE001 — облако может быть недоступно, отчёт строим из того, что есть
        logger.warning("garmin cloud: %s", exc)


def answer(cmd: str, arg: str, settings: Settings, fresh: bool = True, live: dict | None = None,
           yesterday: dict | None = None) -> str:
    if cmd in ("/start", "/help"):
        return HELP
    if fresh:
        refresh(settings)
    rows = load_rows(settings.daily_csv)
    if not rows:
        return "Данных пока нет: подключи часы кабелем или синхронизируй их с телефоном."
    rep = build(rows, today_date=local_now(settings).date(), live=live, night=expected_night(local_now(settings)))
    if yesterday:
        rep["yesterday"] = yesterday
    if settings.profile_json:
        try:
            rep["profile"] = json.loads(settings.profile_json)
        except ValueError:
            logger.warning("PROFILE_JSON не разобрался, отчёт без профиля")
    week = cmd == "/week"
    question = arg if cmd == "/ask" else ALERT_TASK.format(what=ALERT_TASKS[arg]) if cmd == "/alert" else None
    if cmd == "/ask" and not question:
        return "Напиши вопрос после /ask, например: /ask почему я плохо сплю?"
    top = "" if week or question else head(view(rows, live, expected_night(local_now(settings)))) + "\n\n"
    try:
        text = humanize(chat(settings, SYSTEM, prompt(rep, question, week)))
        return top + (text if question else drop_false_alarm(text, rep["flags"]))
    except Exception as exc:  # noqa: BLE001 — без ИИ отчёт всё равно нужен
        logger.warning("llm: %s", exc)
        if question:
            return "ИИ сейчас недоступен, на вопрос ответить не могу. Вот цифры:\n\n" + render_text(rep, week)
        return render_text(rep, week) + "\n\n" + NO_AI if week else top + plain_plan(rep) + "\n\n" + NO_AI


NO_AI = "<i>Разбор от ИИ сейчас недоступен, цифры и план посчитаны без него.</i>"
COMMANDS = ("/start", "/help", "/report", "/week", "/ask")


def route(update: dict, settings: Settings) -> tuple[int, str, str] | None:
    """(chat_id, команда, аргумент) для разрешённого чата, иначе None. Сеть не трогает."""
    msg = update.get("message") or {}
    chat_id = (msg.get("chat") or {}).get("id")
    text = (msg.get("text") or "").strip()
    if not chat_id or not text:
        return None
    if settings.telegram_chat_id == 0:
        return chat_id, "/setup", ""
    if chat_id != settings.telegram_chat_id:
        logger.warning("чужой чат %s проигнорирован", chat_id)
        return None
    cmd, _, arg = text.partition(" ")
    cmd = cmd.split("@")[0].lower()
    if cmd not in COMMANDS:
        return chat_id, "/ask", text  # обычное сообщение = вопрос
    return chat_id, cmd, arg.strip()


def _final(old: dict) -> bool:
    """Разбор «ночь не дошла» — не итог: когда ночь придёт, шлём новый."""
    return NO_NIGHT not in ((old.get("caption") or old.get("text")) or "")


def posted_today(tg: "Telegram", settings: Settings) -> bool:
    """Закреплён ли уже разбор за эту ночь: повтор запроса часов и утренний cron второй раз не пишут."""
    try:
        old = tg.pinned(settings.telegram_chat_id)
    except httpx.HTTPError as exc:
        logger.warning("getChat: %s", type(exc).__name__)
        return False
    now = local_now(settings)
    return bool(old) and _final(old) and expected_night(datetime.fromtimestamp(old["date"], now.tzinfo)) == expected_night(now) and now.hour >= 5


REPEAT_SEC = 30 * 60  # за полчаса состояние почти не меняется: повторное нажатие новое сообщение не шлёт


def just_posted(tg: "Telegram", settings: Settings, has_night: bool = False) -> bool:
    """Разбор закреплён меньше получаса назад. Пришла ночь, которой в нём не было, — он уже не считается. Telegram недоступен — считаем, что нет: лучше повтор, чем тишина."""
    try:
        old = tg.pinned(settings.telegram_chat_id)
    except httpx.HTTPError as exc:
        logger.warning("getChat: %s", type(exc).__name__)
        return False
    return bool(old) and time.time() - old["date"] < REPEAT_SEC and (_final(old) or not has_night)


def _card(settings: Settings, live: dict | None) -> bytes | None:
    """Анимация — украшение: любая ошибка рисования не должна оставить человека без разбора."""
    try:
        v = view(load_rows(settings.daily_csv), live, expected_night(local_now(settings)))
        return render(v) if v["parts"] or v["score"] is not None else None
    except Exception as exc:  # noqa: BLE001
        logger.warning("card: %s", type(exc).__name__)
        return None


def _pinned_id(tg: "Telegram", chat_id: int) -> int | None:
    try:
        return (tg.pinned(chat_id) or {}).get("message_id")
    except httpx.HTTPError:
        return None


def post_status(tg: "Telegram", chat_id: int, settings: Settings, cmd: str = "/report", live: dict | None = None,
                fresh: bool = True) -> str:
    """Новый разбор становится единственным закреплённым статусом, всё старое между статусами удаляется.
    Прошлый статус с прошлого дня уходит в промпт как yesterday: так модель видит вчерашний план без отдельной базы."""
    old = None
    try:
        old = tg.pinned(chat_id)
    except httpx.HTTPError as exc:
        logger.warning("getChat: %s", type(exc).__name__)
    yesterday = None
    now = local_now(settings)
    old_text = (old or {}).get("text") or (old or {}).get("caption")
    if old_text and datetime.fromtimestamp(old["date"], now.tzinfo).date() < now.date():
        yesterday = {"plan": old_text[:2500]}
    text = answer(cmd, "", settings, fresh=fresh, live=live, yesterday=yesterday)
    card = _card(settings, live)
    if old and _pinned_id(tg, chat_id) not in (None, old["message_id"]):
        logger.info("пока писали разбор, другой запрос уже отправил свой: второй не шлём")
        return text
    tg.replace_status(chat_id, text, old and old["message_id"], card)
    return text


def handle(tg: "Telegram", chat_id: int, cmd: str, arg: str, settings: Settings) -> None:
    if cmd == "/setup":
        tg.send(chat_id, f"Твой chat id: {chat_id}\nВпиши TELEGRAM_CHAT_ID={chat_id} в настройки и перезапусти бота.")
        return
    if cmd not in ("/start", "/help"):
        tg.send(chat_id, "🔵 <b>JARVIS</b> · сканирую организм…")
    if cmd == "/report":
        post_status(tg, chat_id, settings)
    else:
        tg.send(chat_id, answer(cmd, arg, settings))


def due_push(now: datetime, report_time: str, last_push: str | None) -> bool:
    h, m = (int(x) for x in report_time.split(":"))
    return now.strftime("%Y-%m-%d") != last_push and (now.hour, now.minute) >= (h, m)


class Telegram:
    def __init__(self, token: str) -> None:
        self.base = f"https://api.telegram.org/bot{token}"

    def updates(self, offset: int) -> list[dict]:
        r = httpx.get(self.base + "/getUpdates", params={"offset": offset, "timeout": 50}, timeout=60)
        r.raise_for_status()
        return r.json()["result"]

    def _post(self, method: str, files: dict | None = None, **payload) -> httpx.Response:
        if files:
            return httpx.post(f"{self.base}/{method}", data=payload, files=files, timeout=60)
        return httpx.post(f"{self.base}/{method}", json=payload, timeout=5 if method == "getChat" else 30)  # getChat идёт до ответа часам

    def send(self, chat_id: int, text: str) -> list[int]:
        text = re.sub(r"<br\s*/?>", "\n", text)  # Telegram HTML не знает <br>, а модели его ставят
        ids = []
        for i in range(0, len(text), 4000):  # лимит Telegram 4096 символов
            part = text[i:i + 4000]
            r = self._post("sendMessage", chat_id=chat_id, text=part, parse_mode="HTML")
            if r.status_code == 400:  # ИИ сломал разметку или в тексте есть < & — шлём как есть, без форматирования
                r = self._post("sendMessage", chat_id=chat_id, text=re.sub(r"</?[bi]>", "", part))
            r.raise_for_status()
            ids.append(r.json()["result"]["message_id"])
        return ids

    def send_card(self, chat_id: int, gif: bytes, caption: str) -> list[int] | None:
        """Анимация с разбором в подписи. None, если не вышло (подпись длиннее 1024, битая разметка): тогда шлём текстом."""
        if len(re.sub(r"<[^>]+>", "", caption)) > 1000:
            return None
        try:
            r = self._post("sendAnimation", files={"animation": ("jarvis.gif", gif, "image/gif")},
                           chat_id=chat_id, caption=caption, parse_mode="HTML")
            return [r.json()["result"]["message_id"]] if r.status_code == 200 else None
        except httpx.HTTPError as exc:
            logger.warning("sendAnimation: %s", type(exc).__name__)
            return None

    def pinned(self, chat_id: int) -> dict | None:
        r = self._post("getChat", chat_id=chat_id)
        r.raise_for_status()
        return r.json()["result"].get("pinned_message")

    def replace_status(self, chat_id: int, text: str, old_id: int | None, card: bytes | None = None) -> None:
        """Шлёт статус (с уведомлением), закрепляет его и чистит всё, что было с прошлого статуса.
        id в личном чате идут подряд, поэтому старое — это просто диапазон. Бот может удалять только за 48 ч:
        что старше, Telegram пропустит. Ошибки чистки не роняют отправку."""
        ids = (self.send_card(chat_id, card, text) if card else None) or self.send(chat_id, text)
        self._post("pinChatMessage", chat_id=chat_id, message_id=ids[0], disable_notification=True)
        self._post("deleteMessage", chat_id=chat_id, message_id=ids[-1] + 1)  # служебное «Jarvis закрепил сообщение»
        sweep = list(range(max(old_id or 0, ids[0] - 300, 1), ids[0]))
        for i in range(0, len(sweep), 100):
            self._post("deleteMessages", chat_id=chat_id, message_ids=sweep[i:i + 100])


def _state_path(settings: Settings) -> str:
    return os.path.join(os.path.dirname(os.path.abspath(settings.daily_csv)), "bot_state.json")


def _load_state(settings: Settings) -> dict:
    try:
        with open(_state_path(settings), encoding="utf-8") as fh:
            return json.load(fh)
    except (OSError, ValueError):
        return {"offset": 0, "last_push": None}


def _save_state(settings: Settings, state: dict) -> None:
    with open(_state_path(settings), "w", encoding="utf-8") as fh:
        json.dump(state, fh)


def run(settings: Settings) -> None:
    if not settings.telegram_bot_token:
        sys.exit("TELEGRAM_BOT_TOKEN не задан в backend/.env")
    tg = Telegram(settings.telegram_bot_token)
    if httpx.get(tg.base + "/getWebhookInfo", timeout=30).json()["result"].get("url"):
        # бот уже живёт в облаке (Vercel): локальный опрос конфликтовал бы и дублировал утренний отчёт
        logger.info("webhook настроен, бот работает в облаке: локальный бот не нужен")
        sys.exit(0)
    state = _load_state(settings)
    logger.info("бот запущен, чат %s, рассылка в %s", settings.telegram_chat_id or "не задан", settings.report_time)
    while True:
        try:
            if settings.telegram_chat_id and due_push(datetime.now(), settings.report_time, state["last_push"]):
                # отметка до отправки: при сбое лучше пропустить рассылку, чем слать её в цикле
                state["last_push"] = datetime.now().strftime("%Y-%m-%d")
                _save_state(settings, state)
                tg.send(settings.telegram_chat_id, answer("/report", "", settings))
            for upd in tg.updates(state["offset"]):
                state["offset"] = upd["update_id"] + 1
                _save_state(settings, state)
                r = route(upd, settings)
                if r is None:
                    continue
                handle(tg, *r, settings)
        except Exception as exc:  # noqa: BLE001 — бот должен жить дальше
            # не печатаем exc целиком: в URL запроса к Telegram лежит токен бота
            status = exc.response.status_code if isinstance(exc, httpx.HTTPStatusError) else ""
            logger.warning("ошибка цикла: %s %s", type(exc).__name__, status)
            time.sleep(10)


if __name__ == "__main__":
    sys.stdout.reconfigure(encoding="utf-8")
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(name)s %(message)s")
    logging.getLogger("httpx").setLevel(logging.WARNING)  # httpx пишет URL запроса, а в нём токен бота
    run(get_settings())
