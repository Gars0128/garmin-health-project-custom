"""python tests/test_bot.py (или pytest). Без сети: .env не читается, ключа LLM нет."""
import os
import sys
from datetime import datetime

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))
from app.config import Settings  # noqa: E402
from app.telegram_bot import answer, due_push, route  # noqa: E402

ME = 111
CSV = os.path.join(os.path.dirname(__file__), "..", "..", "data", "daily.csv")


def settings(chat_id=ME):
    return Settings(_env_file=None, telegram_chat_id=chat_id, daily_csv=CSV)


def msg(text, chat_id=ME):
    return {"update_id": 1, "message": {"chat": {"id": chat_id}, "text": text}}


def test_only_my_chat_gets_answers():
    assert route(msg("/report", chat_id=999), settings()) is None
    assert route(msg("/report"), settings()) == (ME, "/report", "")


def test_setup_mode_only_reveals_chat_id():
    assert route(msg("/report", chat_id=999), settings(chat_id=0)) == (999, "/setup", "")


def test_commands_and_free_text():
    s = settings()
    assert route(msg("/ask почему мало сна"), s) == (ME, "/ask", "почему мало сна")
    assert route(msg("/week@JarvisBot"), s) == (ME, "/week", "")
    assert route(msg("как дела с пульсом?"), s) == (ME, "/ask", "как дела с пульсом?")


def test_push_once_per_day_after_time():
    assert not due_push(datetime(2026, 12, 13, 10, 29), "10:30", None)
    assert due_push(datetime(2026, 12, 13, 10, 30), "10:30", "2026-12-12")
    assert not due_push(datetime(2026, 12, 13, 18, 0), "10:30", "2026-12-13")


def test_report_without_llm_falls_back_to_rules():
    text = answer("/report", "", settings(), fresh=False)
    assert "ИИ сейчас недоступен" in text and "LLM_API_KEY" not in text  # человеку не показываем настройки


if __name__ == "__main__":
    for name, fn in list(globals().items()):
        if name.startswith("test_"):
            fn()
            print("ok", name)
