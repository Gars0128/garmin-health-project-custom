"""Garmin Connect pull for the last N days. Fail soft per-metric."""

from __future__ import annotations

import logging
from datetime import date, datetime, timedelta
from typing import Any

from .config import Settings
from .models import HealthDay

logger = logging.getLogger(__name__)


def _num(value: Any) -> float | None:
    if value is None:
        return None
    try:
        return float(value)
    except (TypeError, ValueError):
        return None


def _int(value: Any) -> int | None:
    n = _num(value)
    return int(n) if n is not None else None


class GarminService:
    def __init__(self, settings: Settings) -> None:
        self.settings = settings
        self._client = None

    def _login(self):
        if self._client is not None:
            return self._client
        from garminconnect import Garmin

        if self.settings.garmin_tokens:
            # в облаке пароля нет: токены (garth.dumps) живут ~год и не упираются в проверки входа
            client = Garmin()
            client.login(self.settings.garmin_tokens)
        else:
            if not self.settings.garmin_email or not self.settings.garmin_password:
                raise RuntimeError("GARMIN_TOKENS или GARMIN_EMAIL/GARMIN_PASSWORD не заданы")
            client = Garmin(self.settings.garmin_email, self.settings.garmin_password)
            client.login()
        self._client = client
        return client

    def fetch_week(self, days: int = 7, as_of: date | None = None) -> list[HealthDay]:
        as_of = as_of or date.today()
        client = self._login()
        out: list[HealthDay] = []

        for i in range(days - 1, -1, -1):
            d = as_of - timedelta(days=i)
            out.append(self._fetch_day(client, d))
        return out

    def _fetch_day(self, client, d: date) -> HealthDay:
        ds = d.isoformat()
        day = HealthDay(day=d)

        try:
            stats = client.get_stats(ds) or {}
            day.steps = _int(stats.get("totalSteps") or stats.get("steps"))
            day.calories = _int(stats.get("totalKilocalories") or stats.get("calories"))
            day.intense_min = _int(
                stats.get("intenseMinutes")
                or stats.get("moderateIntensityMinutes")
                or stats.get("vigorousIntensityMinutes")
            )
            day.resting_hr = _int(stats.get("restingHeartRate"))
        except Exception as exc:  # noqa: BLE001 — soft fail per day
            logger.warning("stats %s: %s", ds, exc)

        try:
            sleep = client.get_sleep_data(ds) or {}
            dto = sleep.get("dailySleepDTO") or sleep.get("sleepDTO") or {}
            score = dto.get("sleepScores") or {}
            overall = score.get("overall") if isinstance(score, dict) else None
            if isinstance(overall, dict):
                day.sleep_score = _int(overall.get("value"))
            else:
                day.sleep_score = _int(overall)
            secs = _num(dto.get("sleepTimeSeconds"))
            if secs is not None:
                day.sleep_hours = round(secs / 3600.0, 2)
            day.deep_sleep_min = _int((_num(dto.get("deepSleepSeconds")) or 0) / 60) or None
            day.rem_sleep_min = _int((_num(dto.get("remSleepSeconds")) or 0) / 60) or None
            if day.deep_sleep_min == 0:
                day.deep_sleep_min = None
            if day.rem_sleep_min == 0:
                day.rem_sleep_min = None
        except Exception as exc:  # noqa: BLE001
            logger.warning("sleep %s: %s", ds, exc)

        try:
            stress = client.get_stress_data(ds) or {}
            day.avg_stress = _int(stress.get("avgStressLevel") or stress.get("averageStressLevel"))
            day.max_stress = _int(stress.get("maxStressLevel"))
        except Exception as exc:  # noqa: BLE001
            logger.warning("stress %s: %s", ds, exc)

        try:
            # Body battery endpoints vary by library version
            bb = None
            if hasattr(client, "get_body_battery"):
                bb = client.get_body_battery(ds)
            elif hasattr(client, "get_body_battery_events"):
                bb = client.get_body_battery_events(ds)
            values: list[int] = []
            if isinstance(bb, list):
                for item in bb:
                    if isinstance(item, dict):
                        for key in ("bodyBatteryValue", "charged", "drained", "value"):
                            v = _int(item.get(key))
                            if v is not None and 0 <= v <= 100:
                                values.append(v)
                    elif isinstance(item, (int, float)):
                        values.append(int(item))
            if values:
                day.body_battery_high = max(values)
                day.body_battery_low = min(values)
        except Exception as exc:  # noqa: BLE001
            logger.warning("body battery %s: %s", ds, exc)

        return day


def demo_week(as_of: date | None = None) -> list[HealthDay]:
    """Offline sample so the widget/API can be tested without Garmin login."""
    as_of = as_of or date.today()
    sample = []
    base = [
        (7200, 48, 54, 78, 22, 7.2, 72),
        (9100, 41, 52, 85, 18, 6.4, 74),
        (5300, 62, 58, 60, 35, 5.8, 76),
        (12000, 35, 50, 90, 15, 7.8, 70),
        (8000, 55, 55, 70, 28, 6.1, 73),
        (4500, 70, 60, 45, 40, 5.2, 78),
        (9800, 38, 51, 82, 20, 7.0, 71),
    ]
    for i, (steps, stress, rhr, bb_hi, bb_lo, sleep_h, score) in enumerate(base):
        d = as_of - timedelta(days=6 - i)
        sample.append(
            HealthDay(
                day=d,
                steps=steps,
                calories=2200 + i * 40,
                resting_hr=rhr,
                avg_stress=stress,
                max_stress=stress + 20,
                body_battery_high=bb_hi,
                body_battery_low=bb_lo,
                sleep_score=score,
                sleep_hours=sleep_h,
                deep_sleep_min=int(sleep_h * 12),
                rem_sleep_min=int(sleep_h * 18),
                intense_min=20 + i * 3,
            )
        )
    return sample
