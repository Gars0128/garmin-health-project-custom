"""Главный вывод ночи: что необычно и что с этим делать. Правило как у Apple Vitals: один показатель вне своей нормы —
наблюдение, два и больше вместе — предупреждение. Причину по пульсу узнать нельзя, поэтому её не называем."""
from __future__ import annotations

OUT = -1.0      # заметно хуже своей нормы, в SD
FAR = -1.5      # явно вне нормы
EXTREME = -2.5
SHORT_MIN = 360  # меньше 6 часов сна — недосып для любого взрослого
NAMES = {"night_stress_avg": "стресс во сне", "night_hr_avg": "пульс во сне", "night_resp_avg": "дыхание",
         "sleep_min": "короткий сон", "awake_min": "время без сна"}


def signal(r: dict | None) -> dict | None:
    """{"level": 0 норма / 1 наблюдай / 2 предупреждение, "title", "advice", "why": [...]}; None без оценки ночи."""
    if not r or r.get("score") is None:
        return None
    f = {x["metric"]: x for x in r["factors"] if x["metric"] in NAMES}
    z = {m: x["z"] for m, x in f.items()}
    out = sorted((m for m in z if z[m] <= OUT), key=z.get)
    worst = min(z.values(), default=0.0)
    far = sum(1 for v in z.values() if v <= FAR)
    level = 2 if len(out) >= 2 and (far >= 2 or worst <= EXTREME) else 1 if len(out) >= 2 or far else 0

    def res(title: str, advice: str, lvl: int = level) -> dict:
        return {"level": lvl, "title": title, "advice": advice, "why": [NAMES[m] for m in out]}

    sleep = f.get("sleep_min", {}).get("value")
    if z.get("night_resp_avg", 0) <= FAR and z.get("night_hr_avg", 0) <= OUT:
        return res("Возможна простуда", "есть температура?", 2)
    if sleep is not None and sleep < SHORT_MIN:
        return res(f"Недосып: {sleep / 60:.1f} ч", "сегодня полегче", max(level, 1))
    if level == 2:
        return res("Тело не отдохнуло", "сегодня полегче")
    if len(out) >= 2:
        return res("Отдых неполный", "сегодня полегче")
    if level == 1:
        return res({"night_hr_avg": "Пульс выше обычного", "night_stress_avg": "Стресс выше обычного",
                    "night_resp_avg": "Дыхание чаще", "awake_min": "Беспокойный сон"}.get(out[0], "Сон короче обычного"),
                   "понаблюдай")
    return res(r["label"], "можно нагружать" if r["score"] > 67 else "всё в норме")
