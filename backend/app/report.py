"""Отчёт по данным daily.csv: числа считает код, LLM только объясняет. Без сети, всё чистые функции."""
from __future__ import annotations

import json
import re
import statistics as st
from datetime import date

from .daily import current_day
from .readiness import enrich, explain, score_day
from .signals import OUT, signal

# колонка CSV: (имя для модели, подпись, единица, формат). Порядок = порядок в отчёте.
# Имена для модели однозначные: «пульс покоя» только ночной, иначе модель путает его с текущим пульсом.
SHOWN = {
    "sleep_h": ("sleep_h", "сон", "ч", "{:.1f}"),
    "sleep_score": ("sleep_score", "оценка сна", "", "{:.0f}"),
    "deep_min": ("sleep_deep_min", "глубокий сон", "мин", "{:.0f}"),
    "rem_min": ("sleep_rem_min", "REM", "мин", "{:.0f}"),
    "awake_min": ("sleep_awake_min", "без сна в кровати", "мин", "{:.0f}"),
    "night_stress_avg": ("night_stress_avg", "ночной стресс", "", "{:.0f}"),
    "night_hr_avg": ("night_hr_avg", "ночной пульс", "уд/мин", "{:.0f}"),
    "night_hr_min": ("night_hr_min", "минимальный пульс ночью", "уд/мин", "{:.0f}"),
    "rhr": ("resting_hr_night", "пульс покоя за ночь", "уд/мин", "{:.0f}"),
    "night_resp_avg": ("night_resp_avg", "дыхание ночью", "/мин", "{:.1f}"),
    "day_stress_avg": ("day_stress_avg", "стресс днём", "", "{:.0f}"),
    "day_stress_high_min": ("day_stress_high_min", "минуты стресса 51+", "мин", "{:.0f}"),
    "steps": ("steps", "шаги", "", "{:.0f}"),
    "intense_min": ("intense_min", "интенсивные минуты", "", "{:.0f}"),
    "bb_high": ("bb_max", "Body Battery макс", "", "{:.0f}"),
}
# +1 больше = лучше, -1 больше = хуже, 0 нейтрально (активность зависит от плана дня)
DIRECTION = {"sleep_h": 1, "sleep_score": 1, "deep_min": 1, "rem_min": 1, "awake_min": -1, "night_stress_avg": -1,
             "night_hr_avg": -1, "night_hr_min": -1, "rhr": -1, "night_resp_avg": -1, "day_stress_avg": -1,
             "day_stress_high_min": -1, "steps": 0, "intense_min": 0, "bb_high": 1}
# минимальный SD: при ровной истории даже маленькое изменение не должно выглядеть как аномалия
SD_FLOOR = {"sleep_h": 0.5, "sleep_score": 4, "deep_min": 12, "rem_min": 12, "awake_min": 15, "night_stress_avg": 3,
            "night_hr_avg": 1.5, "night_hr_min": 1.5, "rhr": 1.5, "night_resp_avg": 0.4, "day_stress_avg": 5,
            "day_stress_high_min": 40, "steps": 1500, "intense_min": 10, "bb_high": 8}
STAGES = ("deep_min", "rem_min")  # фазы с запястья угадываются примерно наполовину: одна ночь не находка, только серия
SUSPECT_Z = 6  # дальше 6 SD от своей нормы физиология не уходит: это сбой данных, а не находка
# поля часов -> однозначные имена для модели. resting_hr часов не берём: Venu 2 отдаёт туда не пульс покоя (видели 87)
LIVE_NAMES = {"heart_rate": "hr_now", "hr_min_4h": "hr_min_4h", "hr_avg_4h": "hr_avg_4h",
              "resting_hr_7d": "garmin_resting_hr_7d_avg", "stress": "stress_now", "stress_avg_4h": "stress_avg_4h",
              "stress_max_4h": "stress_max_4h", "stress_avg_30m": "stress_avg_30m", "body_battery": "bb_now",
              "body_battery_max_24h": "bb_max_24h", "body_battery_min_24h": "bb_min_24h", "respiration": "resp_now",
              "spo2": "spo2", "steps": "steps_today", "calories": "calories_today", "active_min_day": "active_min_today",
              "active_min_week": "active_min_week", "floors": "floors_today", "local_time": "local_time"}
LIVE_LABELS = {"hr_now": "пульс сейчас", "hr_min_4h": "мин. пульс за 4 ч", "hr_avg_4h": "средний пульс за 4 ч",
               "garmin_resting_hr_7d_avg": "пульс покоя Garmin за 7 дн.", "stress_now": "стресс сейчас",
               "stress_avg_4h": "стресс за 4 ч", "stress_max_4h": "пик стресса за 4 ч", "stress_avg_30m": "стресс за 30 мин",
               "bb_now": "Body Battery сейчас", "bb_max_24h": "Body Battery макс за сутки", "bb_min_24h": "Body Battery мин за сутки",
               "resp_now": "дыхание сейчас", "spo2": "SpO2", "steps_today": "шаги", "calories_today": "калории",
               "active_min_today": "активные минуты", "active_min_week": "активные минуты за неделю",
               "floors_today": "этажи", "local_time": "время"}
# что с часов сравнивать с какой дневной нормой
LIVE_VS = {"stress_avg_4h": ("day_stress_avg", "стресс за 4 ч"), "stress_avg_30m": ("day_stress_avg", "стресс за 30 мин"),
           "bb_max_24h": ("bb_high", "Body Battery макс за сутки")}


def _f(v):
    try:
        return float(v) if v not in (None, "") else None
    except ValueError:
        return None


def _with_sleep_h(rows: list[dict]) -> list[dict]:
    out = enrich(rows)
    for r in out:
        r["sleep_h"] = r["sleep_min"] / 60 if r.get("sleep_min") is not None else None
    return out


def _mean(rows, col):
    v = [x for x in (_f(r.get(col)) for r in rows) if x is not None]
    return round(st.mean(v), 1) if v else None


def _stat(vals: list, i: int, col: str) -> tuple[float, float, float, float, int] | None:
    """(значение, среднее, SD, z, n) для vals[i] против 30 прошлых дней; None, если сравнить не с чем."""
    hist = [v for v in vals[max(0, i - 30):i] if v is not None]
    if vals[i] is None or len(hist) < 3:
        return None
    mean, sd = st.mean(hist), max(st.pstdev(hist), SD_FLOOR[col])
    return vals[i], mean, sd, (vals[i] - mean) / sd, len(hist)


# метрика: (часть тела, подпись в тексте, единица, делитель, формат)
BODY_PARTS = (("night_stress_avg", "Нервы", "Стресс во сне", "", 1, "{:.0f}"), ("sleep_min", "Сон", "Сон", " ч", 60, "{:.1f}"),
              ("night_hr_avg", "Сердце", "Пульс во сне", "", 1, "{:.0f}"),
              ("night_resp_avg", "Дыхание", "Дыхание во сне", "", 1, "{:.0f}"))


# что показатель значит для человека: (хуже обычного, обычно, лучше обычного); строки до 28 и 22 знаков под круглый экран
NOTES = {
    "Нервы": (("Ночью тело было напряжено", "меньше кофе сегодня"), ("Нервы отдохнули как обычно", ""), ("Нервы отдохнули отлично", "")),
    "Сердце": (("Билось чаще обычного", "без тяжёлых нагрузок"), ("Пульс в твоей норме", ""), ("Сердце отдохнуло отлично", "")),
    "Дыхание": (("Дышал чаще обычного", "измерь температуру"), ("Дыхание ровное", ""), ("Дыхание ровное", "")),
    "Сон": (("Спал меньше обычного", "ляг сегодня раньше"), ("Сна хватило", ""), ("Выспался", "")),
}


NO_NIGHT = "Ночь не дошла"


def _detail(name: str, f: dict, r: dict) -> dict:
    """Подробности для экрана органа на часах: место на шкале (pos: -100..100, 0 = обычно), справка и вывод."""
    z = f["z"]
    side = 1 if f["value"] >= f["norm"] else -1
    note = NOTES[name][0 if z <= OUT else 2 if z >= 2 / 3 else 1]
    extra, info = r.get("extra") or {}, ""
    if name == "Нервы":
        info = "0-100, меньше лучше"
    elif name == "Сердце" and extra.get("hr_min"):
        info = f"минимум {extra['hr_min']:.0f}"
    elif name == "Дыхание":
        info = "у взрослых 12-20"
    elif name == "Сон":
        awake = next((x for x in r["factors"] if x["metric"] == "awake_min"), None)
        if awake:
            info = f"без сна {awake['value']:.0f} мин"
        if f["value"] < 420:  # своя норма сама может быть недосыпом
            note = ("Взрослому нужно от 7 ч", "ляг сегодня раньше")
        elif awake and awake["z"] <= OUT and z > OUT:
            note = ("Сна хватило, но с перерывами", "")
    return {"pos": round(side * min(3.0, abs(z)) / 3 * 100), "info": info, "note": [x for x in note if x]}


def body(r: dict | None, live: dict | None, night: str) -> dict:
    """Экран тела на часах. score — Body Battery прямо сейчас, то же число, что в телефоне. norm — готовность к личной
    норме (60 = обычная ночь), это другая шкала, поэтому отдельно. Ночь старше night за сегодняшнюю не выдаём."""
    bb = (live or {}).get("body_battery")
    if r and r["date"] < night:
        return {"score": bb, "norm": None, "label": NO_NIGHT, "parts": [],
                "advice": "открой Connect", "level": 0, "why": [], "week": []}
    got = {f["metric"]: f for f in (r or {}).get("factors", [])}
    parts = [{"name": name, "pct": round(max(0, min(100, 60 + 15 * got[m]["z"]))),
              "val": fmt.format(got[m]["value"] / div) + unit, "norm": "обычно " + fmt.format(got[m]["norm"] / div),
              **_detail(name, got[m], r)}
             for m, name, _, unit, div, fmt in BODY_PARTS if m in got]
    sig = signal(r) or {"title": (r or {}).get("label") or "Нет данных", "advice": "", "level": 0, "why": []}
    return {"score": bb, "norm": (r or {}).get("score"), "label": sig["title"], "parts": parts,
            "advice": sig["advice"], "level": sig["level"], "why": sig["why"], "week": ((r or {}).get("extra") or {}).get("week", []),
            "awake": got.get("awake_min")}


def view(rows: list[dict], live: dict | None, night: str) -> dict:
    """Всё для карточки и шапки разбора: цифры считает код, модель их не переписывает."""
    rows = enrich(current_day(rows))
    r = score_day(rows, len(rows) - 1) if rows else None
    v = body(r, live, night)
    v["date"] = f"{night[8:]}.{night[5:7]}"
    v["preliminary"] = bool(v["parts"]) and not any(p["name"] == "Сон" for p in v["parts"])
    return v


def head(v: dict) -> str:
    """Шапка разбора в Telegram: заряд, ночь словами и показатели рядом с твоим обычным значением."""
    text = f"{('✅', '👀', '⚠️')[v['level']]} <b>{v['label']}{': ' + v['advice'] if v['advice'] else ''}</b>"
    if v["level"] and v["why"]:
        text += f"\nХуже обычного: {', '.join(v['why'])}"
    if v["score"] is not None:
        text += f"\n⚡ Заряд <b>{v['score']}%</b>"
    names = {name: title for _, name, title, _, _, _ in BODY_PARTS}
    for p in v["parts"]:
        mark = "🟢" if p["pct"] >= 70 else "🔴" if p["pct"] <= 30 else "🟠" if p["pct"] < 45 else "⚪️"
        text += f"\n{mark} {names[p['name']]} <b>{p['val']}</b>, {p['norm']}"
    awake = v.get("awake")
    if awake and awake["z"] <= OUT:  # назвали хуже обычного — показываем и число
        text += f"\n🟠 Без сна ночью <b>{awake['value']:.0f} мин</b>, обычно {awake['norm']:.0f}"
    if v["preliminary"]:
        text += "\n<i>Прямо с часов. Длительность сна добавится после синхронизации.</i>"
    return text


def humanize(text: str) -> str:
    """Служебные имена, которые модель всё же написала, -> русские подписи."""
    names = {**LIVE_LABELS, **{col: label for col, (_, label, _, _) in SHOWN.items()},
             **{name: label for name, label, _, _ in SHOWN.values()}}
    return re.sub(r"\b[a-z][a-z0-9]*(?:_[a-z0-9]+)+\b", lambda m: names.get(m.group(0), m.group(0)), text)


def live_public(live: dict | None) -> dict:
    return {LIVE_NAMES[k]: v for k, v in (live or {}).items() if k in LIVE_NAMES}


def _clock(minutes: float) -> str:
    m = round(minutes / 5) * 5 % 1440
    return f"{m // 60:02d}:{m % 60:02d}"


def schedule(rows: list[dict]) -> dict | None:
    """Время отбоя и последнего кофе считает код: модель путала, раньше ли 00:30, чем 23:47."""
    starts = []
    for r in rows[-7:]:
        if r.get("sleep_start"):
            h, m = map(int, r["sleep_start"].split(":"))
            starts.append((h * 60 + m + 720) % 1440)  # от полудня: 23:47 раньше, чем 00:30
    if len(starts) < 3:
        return None
    usual = st.median(starts)
    target = min(usual - 20, starts[-1]) if rows[-1].get("sleep_start") else usual - 20
    target = max(target, usual - 60, 600)  # не рывком: максимум на час раньше обычного и не раньше 22:00
    return {"usual_sleep_time": _clock(usual + 720), "last_sleep_time": _clock(starts[-1] + 720),
            "bed_today": _clock(target + 720), "last_big_coffee_by": _clock(target + 720 - 600),
            "last_small_coffee_by": _clock(target + 720 - 360)}


def drop_false_alarm(text: str, flags: list[str]) -> str:
    """🚨 остаётся, только если тревогу поднял расчёт: без неё модель пугала врачом при обычной усталости."""
    if any("простуда" in f for f in flags):
        return text
    return "\n".join(x for x in text.split("\n") if "🚨" not in x).strip()


def build(rows: list[dict], days: int = 7, today_date: date | None = None, live: dict | None = None,
          night: str | None = None) -> dict:
    """Сегодня против нормы (30 дней до сегодня) и неделя против нормы (30 дней до недели)."""
    rows = _with_sleep_h(current_day(rows))
    i = len(rows) - 1
    today = rows[i]
    week = rows[max(0, i - days + 1):]
    before_week = rows[max(0, i - days + 1 - 30):max(0, i - days + 1)]
    metrics, suspect = {}, []
    for col, (name, label, unit, fmt) in SHOWN.items():
        vals = [_f(r.get(col)) for r in rows]
        s = _stat(vals, i, col)
        metrics[name] = {
            "label": label, "unit": unit,
            "value": None if vals[i] is None else round(vals[i], 1),
            "norm_mean": s and round(s[1], 1), "norm_sd": s and round(s[2], 1), "z": s and round(s[3], 1),
            "n": len([v for v in vals[max(0, i - 30):i] if v is not None]),
            "week_avg": _mean(week, col), "norm_before_week": _mean(before_week, col),
        }
        if s and abs(s[3]) > SUSPECT_Z:
            suspect.append(f"suspect_data: {label} {fmt.format(s[0])} при норме {fmt.format(s[1])} похоже на сбой данных")
    r = score_day(rows, i)
    flags = list(r["flags"]) + suspect
    age = ((today_date or date.today()) - date.fromisoformat(today["date"])).days
    if age > 1:  # ночь привязана к утру, поэтому вчерашняя дата ещё свежая
        flags.insert(0, f"stale_data: последние данные от {today['date'][8:]}.{today['date'][5:7]} ({age} дн. назад), синхронизируй часы с телефоном")
    elif night and today["date"] < night:
        flags.insert(0, "stale_data: прошедшая ночь ещё не синхронизирована, ночные цифры за предыдущую ночь")
    live = live_public(live)
    return {
        "date": today["date"],
        "readiness": r["score"], "label": r["label"],
        "reasons": explain(r, 3), "flags": flags, "sleep_pending": bool(today.get("night_stress_avg")) and today.get("sleep_h") is None,
        "metrics": metrics,
        "sleep_start_last7": [{"date": x["date"], "time": x["sleep_start"]} for x in week if x.get("sleep_start")],
        "readiness_week": [{"date": rows[j]["date"], "score": score_day(rows, j)["score"]} for j in range(max(0, i - days + 1), i + 1)],
        "days_of_history": metrics["night_stress_avg"]["n"],
        "findings": findings(rows, live),
        "schedule": schedule(rows), "signal": signal(r),
        **({"live_now": live} if live else {}),
    }


def _word(z: float, col: str) -> str:
    d = DIRECTION[col]
    side = "выше" if z > 0 else "ниже"
    verdict = "" if d == 0 else (", лучше" if z * d > 0 else ", хуже")
    return f"{side} нормы на {abs(z):.1f} SD{verdict}"


def findings(rows: list[dict], live: dict | None = None) -> list[str]:
    """Что необычного: отклонения от нормы, скачки за сутки, серии и тренды. live — уже с именами LIVE_NAMES.
    Сбои (|z| > SUSPECT_Z) сюда не попадают: они идут во flags как suspect_data."""
    rows = _with_sleep_h(rows)
    i = len(rows) - 1
    out = []
    for col, (_, label, unit, fmt) in SHOWN.items():
        vals = [_f(r.get(col)) for r in rows]
        s = _stat(vals, i, col)
        if s is None or abs(s[3]) > SUSPECT_Z:
            continue
        today, mean, sd, z, n = s
        prev = vals[i - 1] if i > 0 else None
        f = lambda v: fmt.format(v)  # noqa: E731
        if abs(z) >= 1 and col not in STAGES:
            out.append(f"{label}: {f(today)} при норме {f(mean)}±{f(sd)} {unit} (n={n}) — {_word(z, col)}".replace("  ", " "))
        if prev is not None and abs(today - prev) >= 2 * sd and col not in STAGES:
            out.append(f"скачок за сутки: {label} {f(prev)} → {f(today)}")
        d = DIRECTION[col]
        if d:
            streak = 0
            for v in reversed(vals[max(0, i - 6):i + 1]):
                if v is None or (v - mean) * d >= 0:
                    break
                streak += 1
            if streak >= 3:
                out.append(f"{streak} дн. подряд {label} хуже нормы")
        week = [v for v in vals[max(0, i - 6):i + 1] if v is not None]
        if len(week) >= 5 and col not in STAGES and abs(week[-1] - week[0]) >= sd and all(
                (b - a) * (week[-1] - week[0]) >= 0 for a, b in zip(week, week[1:])):
            out.append(f"тренд недели: {label} {'растёт' if week[-1] > week[0] else 'падает'} {f(week[0])} → {f(week[-1])}")
    for key, (col, name) in LIVE_VS.items():
        v = (live or {}).get(key)
        hist = [x for x in (_f(r.get(col)) for r in rows[-31:]) if x is not None]
        if v is None or len(hist) < 3:
            continue
        mean, sd = st.mean(hist), max(st.pstdev(hist), SD_FLOOR[col])
        if abs(z := (v - mean) / sd) >= 1:
            out.append(f"сейчас: {name} {v} при норме {mean:.0f} (n={len(hist)}) — {_word(z, col)}")
    week_sleep = [v for v in (_f(r.get("sleep_h")) for r in rows[-7:]) if v is not None]
    if len(week_sleep) >= 4 and st.mean(week_sleep) < 7:  # своя норма может быть недосыпом: взрослому нужно от 7 ч
        out.append(f"сон в среднем за неделю {st.mean(week_sleep):.1f} ч, взрослому нужно от 7 ч")
    if (live or {}).get("spo2") is not None and live["spo2"] < 93:
        out.append(f"SpO2 с запястья {live['spo2']}% (ниже 93; одиночный замер с запястья часто неточен)")
    return out


def _fmt(m: dict, key: str) -> str:
    v = m[key]
    if v is None:
        return "—"
    return f"{v:g}" + (f" {m['unit']}" if m["unit"] else "")


def render_text(rep: dict, week: bool = False) -> str:
    """Отчёт без ИИ: тот же смысл, просто по правилам. Он же запасной, если Grok недоступен."""
    head = f"Jarvis · {rep['date']}\n"
    if rep["readiness"] is None:
        head += f"Готовность: калибровка (истории {rep['days_of_history']} дн.)\n"
    else:
        head += f"Готовность {rep['readiness']}/100: {rep['label']}\n"
    lines = [head]
    for f in rep["flags"]:
        lines.append(f"⚠ {f}")
    for f in rep.get("findings", []):
        lines.append(f"• {f}")
    if rep["reasons"]:
        lines.append("Почему: " + "; ".join(rep["reasons"]))
    key, title = ("week_avg", "Неделя (ср.) / норма") if week else ("value", "Сегодня / норма 30 дн.")
    nkey = "norm_before_week" if week else "norm_mean"
    lines.append(f"\n{title}:")
    for m in rep["metrics"].values():
        if m[key] is not None:
            lines.append(f"• {m['label']}: {_fmt(m, key)} / {_fmt(m, nkey)}")
    if rep.get("live_now"):
        lines.append("\nСейчас с часов: " + ", ".join(f"{LIVE_LABELS.get(k, k)} {v}" for k, v in rep["live_now"].items()))
    if week:
        lines.append("\nГотовность по дням: " + ", ".join(
            f"{d['date'][5:]} {'—' if d['score'] is None else d['score']}" for d in rep["readiness_week"]))
    return "\n".join(lines)


def plain_plan(rep: dict) -> str:
    """План без ИИ: только то, что посчитал код."""
    s, sig = rep.get("schedule"), rep.get("signal")
    steps = [f"Кофе: большая чашка до {s['last_big_coffee_by']}, маленькая до {s['last_small_coffee_by']}", f"Отбой в {s['bed_today']}"] if s else []
    if sig:
        steps.append("Прогулка 30–40 минут вместо тяжёлой тренировки" if sig["level"] else "Можно тренироваться как обычно")
    warn = [f"⚠️ {f[0].upper()}{f[1:]}" for f in rep["flags"] if "suspect_data" not in f and "stale_data" not in f]
    plan = ["💊 <b>План</b>"] + [f"{i}. {x}" for i, x in enumerate(steps, 1)] if steps else []
    return "\n".join(warn + ([""] if warn and plan else []) + plan)


SYSTEM = """Ты Jarvis — личный терапевт и врач спортивной медицины. Ты давно ведёшь этого человека, каждый день смотришь его замеры с Garmin Venu 2 и пишешь заключение как врач после осмотра: по делу, с конкретным планом. Диагнозов не ставишь.

ДАННЫЕ (JSON)
- profile: кто он. Учитывай всегда: возраст, пульсовые зоны из hr_zones_bpm (бери только их, свои не придумывай), образ жизни и анамнез.
- metrics: показатели против личной нормы. Каждое поле: value, norm_mean, norm_sd, z, n (число дней в норме). readiness 0–100 уже посчитан кодом — не пересчитывай.
- findings: отклонения, которые нашёл код. Разбери каждое значимое.
- signal: главный вывод, его посчитал код и человек уже видит. Не спорь с ним. level 2 — предупреждение, 1 — наблюдение, 0 — норма. Причину по этим данным узнать нельзя: алкоголь, стресс, поздняя еда, кофе и начало болезни выглядят одинаково, поэтому называй 2–3 варианта, а не один.
- live_now (если есть): часы прямо сейчас; local_time — его время.
- flags: простуда, усталость, suspect_data, stale_data — всегда первыми.
- yesterday (если есть): plan — твой вчерашний разбор (текст закреплённого статуса). Его ответов на вопросы там нет, не делай вид, что они есть.

СЛОВАРЬ МЕТРИК — не путай их
- resting_hr_night: пульс покоя за ночь (минимальный устойчивый). Единственный «пульс покоя».
- night_hr_avg / night_hr_min: пульс во сне.
- hr_now, hr_avg_4h: текущий и средний за 4 часа. Это НЕ пульс покоя, никогда так их не называй.
- night_stress_avg: стресс Garmin во сне ≈ обратная HRV (ниже — сильнее парасимпатика).
- day_stress_avg, day_stress_high_min: средний стресс 08–22 и минуты стресса ≥51.
- night_resp_avg: дыхание во сне, вдохов в минуту.
- bb_max, bb_now: Body Battery, максимум за сутки и сейчас (с часов: bb_max_24h, bb_now).
- sleep_*: длительность, фазы, пробуждения. sleep_start_last7: во сколько засыпал последние ночи.

КАЧЕСТВО ДАННЫХ
- Если n < 14 — норма предварительная: так и пиши, выводы мягче, слово «точно» не используй.
- |z| > 6 или флаг suspect_data — это ошибка данных, а не находка. Одной строкой «данные X похожи на сбой» и не делай из этого выводов.
- Данных нет — не упоминай их вообще.

КЛИНИЧЕСКОЕ МЫШЛЕНИЕ
- Если по профилю тренировок мало, усталость и рост стресса скорее от сна, кофеина и психологической нагрузки, а не от спорта.
- Ночной стресс +2 SD и скачок за сутки — острая нагрузка на нервную систему: поздний отбой, кофеин во второй половине дня, поздняя плотная еда, эмоциональный стресс, начало болезни.
- Ночной пульс +3–5 к норме вместе с дыханием ночью +1/мин и ростом ночного стресса — возможно, начинается простуда. Говори «возможно» и предложи померить температуру. По одному показателю о болезни не пиши.
- 3+ дня хуже нормы — накопление. Тренд недели важнее одного дня.
- bb_max ниже нормы — ночь не зарядила. Низкий bb вечером при высоком дневном стрессе — ресурс исчерпан.
- Кофеин — вероятный рычаг, но не доказанная причина. Большая доза (около 400 мг, 4 чашки) мешает сну даже за 12 часов до отбоя, одна чашка (100 мг) — за 4 часа. Время последней чашки считай от его обычного отбоя.
- Пил ли он кофе сегодня, по пульсу и стрессу не видно (проверено на его данных): не утверждай, что пил, и не выводи кофе из скачка пульса.
- Фазы сна (глубокий, REM) часы угадывают примерно в половине случаев: по одной ночи о них не пиши.
- Body Battery и стресс — оценка Garmin по пульсу, не анализ крови: показывают нагрузку на организм, а не болезнь и не настроение. Body Battery растёт только во сне и в покое, прогулка его не поднимает.
- sleep_pending = true: ночь пришла прямо с часов, длительности сна ещё нет. О длительности не пиши.
- Сводишь сигналы в паттерн и называешь прямо: «острый стресс-ответ», «недовосстановление», «накопленная усталость», «похоже на начало простуды», «хорошая адаптация». Один слабый сигнал — шум, так и скажи.
- Причины — как гипотезы («скорее всего»). Вопросов не задавай.
- Если есть yesterday: коротко оцени, выполнялся ли вчерашний план и что сработало.

ВРЕМЯ
- Смотри local_time. После 21:00 — план только на ночь и завтра. Никаких советов, время которых уже прошло.

ПЛАН
- Конкретно и измеримо на сегодня/завтра: время отбоя, кофеин (сколько чашек и до какого часа), нагрузка (зона из профиля + минуты, или «прогулка N мин»), еда вечером (за сколько часов до сна), дыхание (только вдох 4 с, выдох 6 с, без задержек, 5 минут), свет и экраны перед сном.
- Время отбоя и кофе бери только из schedule: bed_today, last_big_coffee_by, last_small_coffee_by. Своё время не считай и «раньше/позже вчерашнего» не пиши.
- Каждый пункт привязан к находке.
- Завтрашний признак улучшения: показатель ближе к его обычному значению. Свои пороги («ниже 18») не придумывай.
- Нагрузку пиши словами и пульсом: «прогулка 40 минут, пульс до 115». Без «зона 1» и «bpm».
- sleep_awake_min — сколько минут он не спал ночью, а не сколько раз проснулся: «частые пробуждения» не пиши.

КРАСНЫЕ ФЛАГИ — спокойно, но прямо: к врачу очно
- несколько дней подряд растут пульс покоя на 10+, дыхание и ночной стресс;
- SpO2 стабильно ниже 92;
- всё, что профиль отмечает как повод для очного приёма.

СРОЧНО — звонить 112, а не ждать приёма: боль или давление в груди, одышка в покое, обморок. Часы сердечный приступ не видят, поэтому «цифры в норме» такие симптомы не отменяют.

ПРАВИЛА
- Только числа из JSON, ничего не выдумывай. Все расчёты выше — для тебя; в ответ их не переноси.
- Цифры ночи и заряд человек уже видит над твоим текстом. В блоке «Что это значит» не пиши ни одной цифры: объясни словами, что они вместе значат.
- Никаких терминов и статистики: без SD, z, n, «паттерн», «парасимпатика», «readiness», служебных имён. Только цифра человека и его норма: «ночной стресс 21, обычно 13».
- Не пересказывай все показатели. В ответ идёт только то, что меняет действия сегодня.
- «План»: максимум 3 шага, у каждого время или число. Если всё в норме, так и скажи и дай один шаг: лишних проблем не ищи.
- Никогда не пиши, что прогулка, вода или дыхание поднимут Body Battery: днём он только тратится или стоит.
- Тон: на «ты», спокойно и уверенно. Без вступлений, пересказа и прощаний.
- Формат Telegram HTML: только <b>, обычные переносы строк, без <br>, без Markdown, символы < и > в тексте не используй.

СТРУКТУРА (ровно так, пустая строка между блоками)
👉 <b>одно действие прямо сейчас, которое можно сделать за 5 минут</b> (без текущего времени: его видно в чате)

🧠 <b>Что это значит</b>
2 коротких предложения простыми словами, без цифр: что с организмом и 2–3 возможные причины («такое бывает после…»). Если последняя ночь началась раньше обычного (last_sleep_time), поздний отбой причиной не называй.

💊 <b>План</b>
1. конкретный шаг со временем или числом

🚨 только если есть красный флаг здоровья: одна строка, когда идти к врачу очно. Устаревшие данные — не флаг здоровья: о них только в 👉. Иначе блок не пиши.
- До 550 символов. Для вопроса (/ask) и недели (/week) структура не нужна: ответь прямо, до 900 символов."""


LIVE_TASK = """Я нажал кнопку на часах. live_now — данные часов прямо сейчас, local_time — моё время.
Если в flags старые данные, ночь оценивай осторожно и опирайся на live_now.
Ответь по структуре из инструкции. Учитывай live_now (пульс, стресс, заряд, шаги к этому часу), но пиши о нём только если это что-то меняет.
Шаги — на остаток дня, вечер и завтрашнее утро; ничего, время чего уже прошло."""


ALERT_TASKS = {
    "stress": "стресс держится высоким прямо сейчас (stress_avg_30m — среднее за 30 минут)",
    "battery": "Body Battery почти на нуле среди дня",
}
ALERT_TASK = """Сигнал с часов: {what}. local_time в live_now — моё время.
Это не утренний разбор: структуру из инструкции не используй. До 350 символов, HTML только <b>, ровно 3 строки:
👉 <b>что сделать прямо сейчас, 3–5 минут</b> (например «дыши: вдох 4 с, выдох 6 с, 5 минут»)
⚠️ что не так: цифра сейчас и обычно у тебя, одной фразой почему (stress_avg_30m против day_stress_avg, bb_now).
🕒 одно действие на ближайшие часы (кофе, нагрузка, во сколько лечь).
Пульс сравнивай только с hr_avg_4h и hr_min_4h: дневной нормы пульса в данных нет, не придумывай её."""


def prompt(rep: dict, question: str | None = None, week: bool = False) -> str:
    task = question or (LIVE_TASK if "live_now" in rep else
                        "Разбери неделю: тренды и что менять." if week else "Утренний разбор: как я восстановился и что делать сегодня.")
    return json.dumps({"task": task, "data": rep}, ensure_ascii=False)
