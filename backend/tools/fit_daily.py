"""Сводит сырые FIT-файлы с часов (папка GARMIN) в таблицу по дням.

Запуск:
    pip install garmin-fit-sdk
    python tools/fit_daily.py "C:/GARMIN" ../data/daily.csv

Что берётся (Venu 2 пишет всё это раз в минуту):
    Monitor/*.FIT  -> пульс, стресс, дыхание, пульс в покое
    Sleep/*.fit    -> окно и оценка сна, пробуждения (минуты стадий только из облака: app.collect)
Время переводится в Europe/Warsaw. «Ночь» = окно сна из Sleep, иначе 01:00–06:00.
"""
from __future__ import annotations

import glob
import os
import statistics as st
import sys
from datetime import datetime, timedelta, timezone
from zoneinfo import ZoneInfo

from garmin_fit_sdk import Decoder, Stream

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), ".."))
from app.daily import merge_into  # noqa: E402

TZ = ZoneInfo("Europe/Warsaw")
FIT_EPOCH = 631065600  # 1989-12-31T00:00:00Z в Unix-секундах


def read(path: str) -> dict:
    messages, _errors = Decoder(Stream.from_file(path)).read()
    return messages


def files(root: str, sub: str) -> list[str]:
    out = set()
    for ext in ("FIT", "fit"):
        out.update(glob.glob(os.path.join(root, sub, f"*.{ext}")))
    return sorted(out)


def monitor_series(root: str):
    hr, stress, resp, rhr = [], [], [], {}
    for f in files(root, "Monitor"):
        m = read(f)
        last = None
        for r in m.get("monitoring_mesgs", []):
            if r.get("timestamp"):
                last = r["timestamp"]
                ts = last
            elif r.get("timestamp_16") is not None and last is not None:
                # timestamp_16 = младшие 16 бит времени FIT (эпоха 1989-12-31), а не Unix
                base = int(last.timestamp()) - FIT_EPOCH
                fit_ts = base + ((r["timestamp_16"] - (base & 0xFFFF)) & 0xFFFF)
                ts = datetime.fromtimestamp(fit_ts + FIT_EPOCH, timezone.utc)
                last = ts
            else:
                continue
            if r.get("heart_rate"):
                hr.append((ts, r["heart_rate"]))
        for r in m.get("stress_level_mesgs", []):
            v = r.get("stress_level_value")
            if r.get("stress_level_time") and v is not None and v >= 0:  # -1/-2 = нет данных/активность
                stress.append((r["stress_level_time"], v))
        for r in m.get("respiration_rate_mesgs", []):
            v = r.get("respiration_rate")
            if r.get("timestamp") and v is not None and v > 0:
                resp.append((r["timestamp"], v))
        for r in m.get("monitoring_hr_data_mesgs", []):
            if r.get("timestamp") and r.get("resting_heart_rate"):
                rhr[r["timestamp"].astimezone(TZ).date()] = r["resting_heart_rate"]
    return sorted(set(hr)), sorted(set(stress)), sorted(set(resp)), rhr


def sleep_nights(root: str):
    nights = {}
    for f in files(root, "Sleep"):
        m = read(f)
        lv = sorted(m.get("sleep_level_mesgs", []), key=lambda r: r["timestamp"])
        if not lv:
            continue
        ends = [e["timestamp"] for e in m.get("event_mesgs", []) if e.get("timestamp")]
        end = max(ends + [lv[-1]["timestamp"]])
        a = (m.get("sleep_assessment_mesgs") or [{}])[0]
        day = end.astimezone(TZ).date()  # ночь привязываем к утру
        nights[day] = {
            "start": lv[0]["timestamp"],
            "end": end,
            # стадии в FIT — черновая разметка часов, Garmin Connect пересчитывает их в облаке.
            # Она спорит с оценкой самих часов (0 пробуждений, но 4.6 ч "awake"), поэтому минуты берём из облака.
            "deep_min": None,
            "light_min": None,
            "rem_min": None,
            "awake_min": None,
            "sleep_score": a.get("overall_sleep_score"),
            "awakenings": a.get("awakenings_count"),
        }
    return nights


def window(series, start, end):
    return [v for t, v in series if start <= t < end]


def avg(v):
    return round(st.mean(v), 1) if v else None


def main(root: str, out: str) -> None:
    hr, stress, resp, rhr = monitor_series(root)
    nights = sleep_nights(root)
    days = sorted({t.astimezone(TZ).date() for t, _ in stress + hr})
    rows = []
    for d in days:
        day_start = datetime(d.year, d.month, d.day, 8, tzinfo=TZ)
        day_end = datetime(d.year, d.month, d.day, 22, tzinfo=TZ)
        n = nights.get(d)
        if n:
            ns, ne = n["start"], n["end"]
        else:
            ns = datetime(d.year, d.month, d.day, 1, tzinfo=TZ)
            ne = datetime(d.year, d.month, d.day, 6, tzinfo=TZ)
        night_hr = window(hr, ns, ne)
        day_stress = window(stress, day_start, day_end)
        rows.append({
            "date": d.isoformat(),
            "rhr": rhr.get(d),
            "night_hr_min": min(night_hr) if night_hr else None,
            "night_hr_avg": avg(night_hr),
            "night_resp_avg": avg(window(resp, ns, ne)),
            "night_stress_avg": avg(window(stress, ns, ne)),
            "day_stress_avg": avg(day_stress),
            "day_stress_high_min": sum(1 for v in day_stress if v >= 51),  # минут высокого стресса
            "day_hr_max": max(window(hr, day_start, day_end), default=None),
            "sleep_score": n["sleep_score"] if n else None,
            "deep_min": n["deep_min"] if n else None,
            "rem_min": n["rem_min"] if n else None,
            "light_min": n["light_min"] if n else None,
            "awake_min": n["awake_min"] if n else None,
            "awakenings": n["awakenings"] if n else None,
        })
    total = merge_into(out, rows)
    print(f"{len(rows)} дней из FIT, всего {total} -> {out}")


if __name__ == "__main__":
    if len(sys.argv) != 3:
        sys.exit("usage: python fit_daily.py <GARMIN dir> <out.csv>")
    main(sys.argv[1], sys.argv[2])
