from datetime import date, datetime
from typing import Annotated, Literal

from pydantic import BaseModel, Field


class BriefRequest(BaseModel):
    """Optional on-watch snapshot the widget can attach."""

    locale: str = "ru"
    body_battery: int | None = Field(default=None, ge=0, le=100)
    stress: int | None = Field(default=None, ge=0, le=100)
    heart_rate: int | None = Field(default=None, ge=30, le=230)
    steps: int | None = Field(default=None, ge=0)


class WatchSnapshot(BaseModel):
    """Что часы знают прямо сейчас. Всё необязательно: на разных прошивках часть полей пустая."""

    local_time: str | None = Field(default=None, max_length=5)  # "HH:MM" по часам: сервер живёт в UTC
    heart_rate: int | None = Field(default=None, ge=25, le=230)
    hr_min_4h: int | None = Field(default=None, ge=25, le=230)
    hr_avg_4h: int | None = Field(default=None, ge=25, le=230)
    resting_hr: int | None = Field(default=None, ge=25, le=150)
    resting_hr_7d: int | None = Field(default=None, ge=25, le=150)
    stress: int | None = Field(default=None, ge=0, le=100)
    stress_avg_4h: int | None = Field(default=None, ge=0, le=100)
    stress_max_4h: int | None = Field(default=None, ge=0, le=100)
    body_battery: int | None = Field(default=None, ge=0, le=100)
    body_battery_max_24h: int | None = Field(default=None, ge=0, le=100)
    body_battery_min_24h: int | None = Field(default=None, ge=0, le=100)
    respiration: int | None = Field(default=None, ge=3, le=80)
    spo2: int | None = Field(default=None, ge=50, le=100)
    steps: int | None = Field(default=None, ge=0, le=200000)
    calories: int | None = Field(default=None, ge=0, le=20000)
    active_min_day: int | None = Field(default=None, ge=0, le=1440)
    active_min_week: int | None = Field(default=None, ge=0, le=10080)
    floors: int | None = Field(default=None, ge=0, le=1000)
    # последние 14 ч шагом 6 минут, новые в конце, -1 = нет данных: из них сервер сам находит ночь (app.night)
    hr_series: list[Annotated[int, Field(ge=-1, le=230)]] | None = Field(default=None, max_length=200)
    stress_series: list[Annotated[int, Field(ge=-1, le=100)]] | None = Field(default=None, max_length=200)


class AlertRequest(WatchSnapshot):
    """Фон часов решил, что пора предупредить."""

    trigger: Literal["stress", "battery"]
    stress_avg_30m: int | None = Field(default=None, ge=0, le=100)


class BriefResponse(BaseModel):
    """Strict, tiny payload for Connect IQ makeWebRequest JSON parsing."""

    ok: bool = True
    v: Literal[1] = 1
    date: str
    title: str
    lines: list[str]
    tone: Literal["good", "ok", "caution", "rest"] = "ok"
    cached: bool = False
    generated_at: str
    score: int | None = None  # экран тела на часах: Body Battery сейчас, как в телефоне
    level: int = 0  # 0 норма, 1 наблюдай, 2 предупреждение (app.signals)
    norm: int | None = None  # готовность к личной норме, 60 = обычная ночь
    parts: list[dict] = Field(default_factory=list)  # до 4: name, pct, val, norm, pos, info, note (app.report.body)
    week: list[int] = Field(default_factory=list)  # минуты сна за 7 ночей, последняя сегодня, -1 = нет данных
    posted: bool = False  # новый разбор уходит в Telegram; False — прошлый ещё свежий


class HealthDay(BaseModel):
    day: date
    steps: int | None = None
    calories: int | None = None
    resting_hr: int | None = None
    avg_stress: int | None = None
    max_stress: int | None = None
    body_battery_high: int | None = None
    body_battery_low: int | None = None
    sleep_score: int | None = None
    sleep_hours: float | None = None
    deep_sleep_min: int | None = None
    rem_sleep_min: int | None = None
    intense_min: int | None = None


class WeekFeatures(BaseModel):
    as_of: date
    days: list[HealthDay]
    avg_sleep_hours: float | None = None
    avg_stress: float | None = None
    avg_resting_hr: float | None = None
    avg_steps: float | None = None
    sleep_debt_flag: bool = False
    high_stress_flag: bool = False
    low_recovery_flag: bool = False
    notes: list[str] = Field(default_factory=list)
    readiness: dict | None = None  # app.readiness.score_day по ночным данным часов


class ErrorResponse(BaseModel):
    ok: bool = False
    error: str
    generated_at: str = Field(default_factory=lambda: datetime.utcnow().isoformat(timespec="seconds") + "Z")
