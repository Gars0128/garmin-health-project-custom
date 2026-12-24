"""Готовность 0–100 к своей личной норме по ночным данным часов (data/daily.csv).

Подход Plews/Altini: каждый показатель сравнивается с собственной нормой за прошлые
дни (до 30, сегодня не входит), z = отклонение / SD. Ночной стресс Garmin считается
по HRV, поэтому это лучший доступный заменитель HRV на Venu 2.
score = 60 + 15 * взвешенное среднее z (знак: + значит лучше нормы), 0..100.

Запуск: python -m app.readiness ../data/daily.csv
"""
from __future__ import annotations

import csv
from datetime import date, timedelta
import statistics as st
import sys

from .daily import current_day

BASELINE_DAYS = 30
MIN_BASELINE = 3
# где «больше отклонение» перестаёт значить «лучше»: сон 12 ч бывает при болезни, а медленное дыхание не лучше обычного
Z_CAP = {"sleep_min": 1.0, "night_resp_avg": 0.0}
SWC = 0.5  # smallest worthwhile change, в SD

# колонка: (вес, направление: +1 больше = лучше, минимальный SD, подпись)
METRICS = {
    "night_stress_avg": (0.30, -1, 3.0, "ночной стресс (HRV)"),
    "night_hr_avg": (0.20, -1, 1.5, "ночной пульс"),
    "sleep_min": (0.20, +1, 30.0, "длительность сна"),
    "night_resp_avg": (0.10, -1, 0.4, "дыхание ночью"),
    "awake_min": (0.10, -1, 15.0, "пробуждения"),
    "prev_stress_high_min": (0.10, -1, 40.0, "вчерашняя нагрузка"),
}


def _f(v):
    try:
        return float(v) if v not in (None, "") else None
    except ValueError:
        return None


def enrich(rows: list[dict]) -> list[dict]:
    """Добавляет производные колонки: sleep_min и вчерашние минуты высокого стресса."""
    out = []
    prev = None
    for r in rows:
        r = dict(r)
        parts = [_f(r.get(k)) for k in ("deep_min", "rem_min", "light_min")]
        r["sleep_min"] = sum(parts) if all(p is not None for p in parts) else None
        yesterday = (date.fromisoformat(r["date"]) - timedelta(days=1)).isoformat()
        r["prev_stress_high_min"] = _f(prev.get("day_stress_high_min")) if prev and prev["date"] == yesterday else None
        out.append(r)
        prev = r
    return out


def label(score: int) -> str:
    """Слова вместо шкалы: в пределах SWC от своей нормы (60) ночь обычная."""
    d = score - 60
    return "Ночь лучше обычной" if d > 15 * SWC else "Ночь слабее обычной" if d < -15 * SWC else "Обычная ночь"


def _sleep_week(rows: list[dict], i: int) -> list[int]:
    """Минуты сна за 7 календарных ночей, последняя — rows[i]; -1, если ночь не записана."""
    by_day = {r["date"]: r.get("sleep_min") for r in rows[max(0, i - 6):i + 1]}
    end = date.fromisoformat(rows[i]["date"])
    week = [by_day.get((end - timedelta(days=d)).isoformat()) for d in range(6, -1, -1)]
    return [-1 if v is None else round(v) for v in week]


def score_day(rows: list[dict], i: int) -> dict:
    """Оценка дня rows[i] против нормы rows[i-30:i]. rows — после enrich, по датам."""
    today = rows[i]
    base = rows[max(0, i - BASELINE_DAYS):i]
    factors = []
    wsum = 0.0
    zsum = 0.0
    for col, (w, sign, sd_min, name) in METRICS.items():
        x = _f(today.get(col))
        hist = [v for v in (_f(r.get(col)) for r in base) if v is not None]
        if x is None or len(hist) < MIN_BASELINE:
            continue
        m = st.mean(hist)
        sd = max(st.pstdev(hist), sd_min)
        z = max(-3.0, min(Z_CAP.get(col, 3.0), sign * (x - m) / sd))
        factors.append({"metric": col, "label": name, "value": x, "norm": round(m, 1), "z": round(z, 2)})
        wsum += w
        zsum += w * z
    res = {"date": today["date"], "score": None, "label": "Калибровка", "factors": factors, "flags": [],
           "extra": {"hr_min": _f(today.get("night_hr_min")), "sleep_start": today.get("sleep_start") or None,
                     "week": _sleep_week(rows, i)}}
    # нужно ядро: ночной стресс и хотя бы ещё один показатель
    if wsum < 0.4 or not any(f["metric"] == "night_stress_avg" for f in factors):
        return res
    score = round(max(0.0, min(100.0, 60 + 15 * zsum / wsum)))
    res["score"] = score
    res["label"] = label(score)

    z = {f["metric"]: f["z"] for f in factors}
    # подъём дыхания и ночного пульса вместе — ранний признак простуды/перегруза
    if z.get("night_resp_avg", 0) <= -2 and z.get("night_hr_avg", 0) <= -1:
        res["flags"].append("дыхание и пульс ночью выше обычного: возможно, начинается простуда")
    # тренд: 3 последних дня ночного стресса хуже нормы больше чем на SWC
    last3 = [v for v in (_f(r.get("night_stress_avg")) for r in rows[max(0, i - 2):i + 1]) if v is not None]
    hist = [v for v in (_f(r.get("night_stress_avg")) for r in base) if v is not None]
    if len(last3) == 3 and len(hist) >= MIN_BASELINE:
        sd = max(st.pstdev(hist), METRICS["night_stress_avg"][2])
        if st.mean(last3) - st.mean(hist) > SWC * sd:
            res["flags"].append("3 дня стресс выше нормы: усталость")
    return res


def load(path: str) -> list[dict]:
    with open(path, newline="", encoding="utf-8") as fh:
        rows = sorted(csv.DictReader(fh), key=lambda r: r["date"])
    return enrich(rows)


def latest(path: str) -> dict | None:
    with open(path, newline="", encoding="utf-8") as fh:
        rows = enrich(current_day(sorted(csv.DictReader(fh), key=lambda r: r["date"])))
    return score_day(rows, len(rows) - 1) if rows else None


def explain(res: dict, n: int = 2) -> list[str]:
    """Две главные причины: самые сильные отклонения от нормы."""
    top = sorted(res["factors"], key=lambda f: abs(f["z"]), reverse=True)[:n]
    return [f"{f['label']} {'лучше' if f['z'] > 0 else 'хуже'} нормы" for f in top if abs(f["z"]) >= SWC]


if __name__ == "__main__":
    sys.stdout.reconfigure(encoding="utf-8")  # консоль Windows по умолчанию cp1250/cp866
    rows = load(sys.argv[1] if len(sys.argv) > 1 else "../data/daily.csv")
    for i in range(len(rows)):
        r = score_day(rows, i)
        s = "--" if r["score"] is None else r["score"]
        print(f"{r['date']}  {s:>3}  {r['label']:<17} {'; '.join(explain(r) + r['flags'])}")
