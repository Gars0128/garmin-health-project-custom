from datetime import datetime, timedelta, timezone
from functools import lru_cache
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_file=".env", env_file_encoding="utf-8", extra="ignore")

    # Любой OpenAI-совместимый /chat/completions, по умолчанию xAI Grok. Только LLM_*: адрес, ключ и модель
    # должны быть от одного провайдера, иначе ключ уйдёт чужому серверу.
    llm_api_key: str = ""
    llm_base_url: str = "https://api.x.ai/v1"
    llm_model: str = "grok-4.20-non-reasoning"  # самый дешёвый уровень xAI, без платных токенов рассуждения

    garmin_email: str = ""
    garmin_password: str = ""
    garmin_tokens: str = ""  # base64 из garth.dumps(): вход без пароля (облако)

    jarvis_api_token: str = "change-me"

    daily_csv: str = "../data/daily.csv"  # таблица из tools/fit_daily.py и app.collect
    garmin_archive: str = r"C:\GARMIN"  # архив FIT с часов (часы старое стирают)

    telegram_bot_token: str = ""
    telegram_chat_id: int = 0  # бот отвечает только этому чату
    report_time: str = "10:30"  # утренняя рассылка, местное время ПК (в облаке время задаёт vercel.json)
    telegram_webhook_secret: str = ""  # Telegram присылает его в заголовке: чужие запросы на webhook отбрасываются
    cron_secret: str = ""  # Vercel Cron шлёт Authorization: Bearer CRON_SECRET
    # сколько дней тянуть из Garmin за раз: на ПК таблица копится (3), в облаке диска нет, берём норму целиком (38)
    tz: str = "Europe/Warsaw"  # сервер в UTC, а «сегодня» и время отбоя — по часам человека
    profile_json: str = ""  # профиль человека для промпта (возраст, зоны пульса, анамнез): только в .env и Vercel
    collect_days: int = 3

    host: str = "0.0.0.0"
    port: int = 8787

    # Keep watch responses tiny (Connect IQ JSON memory limits)
    max_title_chars: int = 28
    max_line_chars: int = 42
    max_lines: int = 4


@lru_cache
def get_settings() -> Settings:
    return Settings()


def local_now(settings: "Settings") -> datetime:
    """Время человека: сервер живёт в UTC."""
    try:
        return datetime.now(ZoneInfo(settings.tz))
    except ZoneInfoNotFoundError:
        # shortcut: на Vercel не находится база поясов, считаем CET/CEST по правилу ЕС; для пояса вне ЕС нужен рабочий tzdata
        now = datetime.now(timezone.utc)
        def last_sunday(month: int) -> datetime:
            d = datetime(now.year, month, 31, 1, tzinfo=timezone.utc)
            return d - timedelta(days=(d.weekday() + 1) % 7)
        summer = last_sunday(3) <= now < last_sunday(10)
        return now.astimezone(timezone(timedelta(hours=2 if summer else 1)))
