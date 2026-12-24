"""Одна запись дня для всех источников (облако Garmin, FIT с часов) и слияние в data/daily.csv."""
from __future__ import annotations

import csv
import os
from datetime import datetime, timedelta

COLUMNS = [
    "date",
    "rhr", "night_hr_min", "night_hr_avg", "night_resp_avg", "night_stress_avg",
    "day_stress_avg", "day_stress_high_min", "day_hr_max",
    "sleep_score", "sleep_start", "deep_min", "rem_min", "light_min", "awake_min", "awakenings",
    "steps", "intense_min", "bb_high", "bb_low", "bb_charged",
]


def load_rows(path: str) -> list[dict]:
    if not os.path.exists(path):
        return []
    with open(path, newline="", encoding="utf-8") as fh:
        return sorted(csv.DictReader(fh), key=lambda r: r["date"])


def merge_into(path: str, rows: list[dict]) -> int:
    """Дописывает дни по дате; пустое значение не затирает заполненное (часы и облако знают разное)."""
    merged = {r["date"]: r for r in load_rows(path)}
    for r in rows:
        old = merged.get(r["date"], {})
        merged[r["date"]] = {k: (r.get(k) if r.get(k) not in (None, "") else old.get(k, "")) for k in COLUMNS}
    os.makedirs(os.path.dirname(os.path.abspath(path)), exist_ok=True)
    tmp = path + ".tmp"
    with open(tmp, "w", newline="", encoding="utf-8") as fh:
        w = csv.DictWriter(fh, fieldnames=COLUMNS, extrasaction="ignore")
        w.writeheader()
        w.writerows(merged[d] for d in sorted(merged))
    os.replace(tmp, path)  # бот и импорт могут писать по очереди: файл никогда не остаётся наполовину записан
    return len(merged)


def expected_night(now: datetime) -> str:
    """Дата ночи, которая уже должна быть в данных. Ночь привязана к утру; до 5:00 человек ещё мог не ложиться."""
    return (now - timedelta(hours=5)).date().isoformat()


# дневные колонки: у сегодняшней строки день ещё идёт, сравнивать её с полными днями нельзя (было «стресс 0, скачок 355 → 0»)
DAY_COLS = ("day_stress_avg", "day_stress_high_min", "steps", "intense_min", "bb_high")


def current_day(rows: list[dict]) -> list[dict]:
    """Последняя строка — день последней синхронизации, он почти всегда не закончен (сегодня, или часы
    перестали синхронизироваться посреди дня). Его дневные колонки с полными днями не сравниваем;
    если ночь ещё не записана, строку убираем совсем. Текущий день видно по live_now с часов."""
    if not rows:
        return rows
    if not rows[-1].get("night_stress_avg") and len(rows) > 1:
        return rows[:-1]
    return rows[:-1] + [{**rows[-1], **{c: "" for c in DAY_COLS}}]
