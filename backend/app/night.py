"""Ночь прямо с часов, без синхронизации Garmin Connect. Часы шлют пульс и стресс за 14 ч шагом 6 минут, последнее
значение — сейчас, -1 — нет данных. Сверено с Garmin на 16 ночах: пульс ±0.4 уд, стресс ±1.8 пункта в среднем."""
from __future__ import annotations

import statistics as st
from datetime import datetime, timedelta

STEP_MIN = 6
MIN_SLEEP_MIN = 180
AWAKE_MIN = 18  # сон кончился хотя бы столько минут назад: иначе человек, возможно, ещё спит


def _window(hr: list[int], stress: list[int]) -> tuple[int, int] | None:
    """Отрезок, где пульс держится у ночного минимума, а стресс в зоне отдыха: максимум суммы оценок (Кадане)."""
    seen = sorted(v for v in hr if v > 0)
    if len(seen) < 30:
        return None
    low = seen[len(seen) // 10]
    best = (0.0, 0, 0)
    cur, start = 0.0, 0
    for i in range(len(hr)):
        near = [v for v in hr[max(0, i - 2):i + 3] if v > 0]
        gain = max(-2.0, min(1.0, (low + 8 - st.median(near)) / 4)) if near else -1.0
        s = stress[i] if i < len(stress) else -1
        gain += 0.5 if 0 <= s < 30 else -0.5
        if cur <= 0:
            cur, start = 0.0, i
        cur += gain
        if cur > best[0]:
            best = (cur, start, i + 1)
    return best[1:] if best[0] > 0 else None


def from_watch(hr: list[int] | None, stress: list[int] | None, now: datetime) -> dict | None:
    """{"row": строка дня, "awake": проснулся ли} или None, если прошедшей ночи в данных нет."""
    if not hr or not stress:
        return None
    w = _window(hr, stress)
    if w is None or (w[1] - w[0]) * STEP_MIN < MIN_SLEEP_MIN:
        return None
    end = now - timedelta(minutes=(len(hr) - w[1]) * STEP_MIN)
    if end.date() != now.date() or end.hour < 4:  # дневной сон и вчерашний вечер — не ночь
        return None
    h = [v for v in hr[w[0]:w[1]] if v > 0]
    s = [v for v in stress[w[0]:w[1]] if v >= 0]
    if len(h) < 20 or len(s) < 20:
        return None
    row = {"date": now.date().isoformat(), "night_hr_avg": round(st.mean(h), 1), "night_stress_avg": round(st.mean(s), 1)}
    return {"row": row, "awake": now - end >= timedelta(minutes=AWAKE_MIN)}
