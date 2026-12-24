"""Тянет дни из Garmin Connect в data/daily.csv. Запуск: python -m app.collect [дней]"""
from __future__ import annotations

import logging
import statistics as st
import sys
from concurrent.futures import ThreadPoolExecutor
from datetime import date, datetime, timedelta, timezone

from .config import Settings, get_settings
from .daily import merge_into
from .garmin_service import GarminService

logger = logging.getLogger(__name__)


def _min(sec):
    return round(sec / 60) if sec is not None else None


def day_from_garmin(day: str, sleep: dict, stats: dict) -> dict | None:
    """Ответ Garmin Connect за день -> строка daily.csv. None, если часы за день ничего не прислали."""
    dto = sleep.get("dailySleepDTO") or {}
    overall = (dto.get("sleepScores") or {}).get("overall") or {}
    night_hr = [p["value"] for p in sleep.get("sleepHeartRate") or [] if p.get("value")]
    med, high = stats.get("mediumStressDuration"), stats.get("highStressDuration")
    mod, vig = stats.get("moderateIntensityMinutes"), stats.get("vigorousIntensityMinutes")
    row = {
        "date": day,
        "rhr": stats.get("restingHeartRate") or sleep.get("restingHeartRate"),
        "night_hr_min": min(night_hr) if night_hr else None,
        "night_hr_avg": round(st.mean(night_hr), 1) if night_hr else None,
        "night_resp_avg": dto.get("averageRespirationValue"),
        "night_stress_avg": dto.get("avgSleepStress"),
        "day_stress_avg": stats.get("averageStressLevel") if (stats.get("averageStressLevel") or -1) >= 0 else None,
        # как в fit_daily: минуты стресса >= 51 = средний + высокий у Garmin
        "day_stress_high_min": _min((med or 0) + (high or 0)) if med is not None or high is not None else None,
        "day_hr_max": stats.get("maxHeartRate"),
        "sleep_score": overall.get("value"),
        # Garmin кладёт местное время в поле *Local как будто это UTC, поэтому utc-разбор даёт местные часы
        "sleep_start": datetime.fromtimestamp(dto["sleepStartTimestampLocal"] / 1000, timezone.utc).strftime("%H:%M")
        if dto.get("sleepStartTimestampLocal") else None,
        "deep_min": _min(dto.get("deepSleepSeconds")),
        "rem_min": _min(dto.get("remSleepSeconds")),
        "light_min": _min(dto.get("lightSleepSeconds")),
        "awake_min": _min(dto.get("awakeSleepSeconds")),
        "awakenings": dto.get("awakeCount"),
        "steps": stats.get("totalSteps"),
        # интенсивные минуты Garmin: высокая интенсивность считается вдвойне
        "intense_min": (mod or 0) + 2 * (vig or 0) if mod is not None or vig is not None else None,
        "bb_high": stats.get("bodyBatteryHighestValue"),
        "bb_low": stats.get("bodyBatteryLowestValue"),
        "bb_charged": stats.get("bodyBatteryChargedValue"),
    }
    return row if any(v is not None for k, v in row.items() if k != "date") else None


def collect(settings: Settings, days: int = 7) -> int:
    """Возвращает, сколько дней пришло из облака. Ошибка входа поднимается наверх, ошибка дня только в лог."""
    client = GarminService(settings)._login()

    def one(d: str) -> dict | None:
        try:
            return day_from_garmin(d, client.get_sleep_data(d) or {}, client.get_stats(d) or {})
        except Exception as exc:  # noqa: BLE001 — один плохой день не должен ронять остальные
            logger.warning("garmin %s: %s", d, exc)
            return None

    days_list = [(date.today() - timedelta(days=i)).isoformat() for i in range(days - 1, -1, -1)]
    with ThreadPoolExecutor(max_workers=6) as pool:  # 38 дней по очереди ~40 с, лимит функции Vercel 60 с
        rows = [r for r in pool.map(one, days_list) if r]
    if rows:
        merge_into(settings.daily_csv, rows)
    return len(rows)


if __name__ == "__main__":
    sys.stdout.reconfigure(encoding="utf-8")
    n = collect(get_settings(), int(sys.argv[1]) if len(sys.argv) > 1 else 7)
    print(f"из Garmin Connect пришло дней с данными: {n}")
