"""Deterministic week features so the LLM does not invent baselines."""

from __future__ import annotations

from statistics import mean

from .models import HealthDay, WeekFeatures


def _avg(values: list[float | int | None]) -> float | None:
    nums = [float(v) for v in values if v is not None]
    return round(mean(nums), 2) if nums else None


def build_features(days: list[HealthDay]) -> WeekFeatures:
    as_of = days[-1].day if days else None
    assert as_of is not None

    avg_sleep = _avg([d.sleep_hours for d in days])
    avg_stress = _avg([d.avg_stress for d in days])
    avg_rhr = _avg([d.resting_hr for d in days])
    avg_steps = _avg([d.steps for d in days])

    today = days[-1]
    notes: list[str] = []

    sleep_debt = False
    if avg_sleep is not None and avg_sleep < 6.5:
        sleep_debt = True
        notes.append(f"avg sleep {avg_sleep}h < 6.5h")
    if today.sleep_hours is not None and today.sleep_hours < 6.0:
        sleep_debt = True
        notes.append(f"last night {today.sleep_hours}h")

    high_stress = False
    if avg_stress is not None and avg_stress >= 50:
        high_stress = True
        notes.append(f"avg stress {avg_stress}")
    if today.avg_stress is not None and today.avg_stress >= 60:
        high_stress = True
        notes.append(f"today stress {today.avg_stress}")

    low_recovery = False
    if today.body_battery_high is not None and today.body_battery_high < 40:
        low_recovery = True
        notes.append(f"BB peak {today.body_battery_high}")
    if today.sleep_score is not None and today.sleep_score < 60:
        low_recovery = True
        notes.append(f"sleep score {today.sleep_score}")

    return WeekFeatures(
        as_of=as_of,
        days=days,
        avg_sleep_hours=avg_sleep,
        avg_stress=avg_stress,
        avg_resting_hr=avg_rhr,
        avg_steps=avg_steps,
        sleep_debt_flag=sleep_debt,
        high_stress_flag=high_stress,
        low_recovery_flag=low_recovery,
        notes=notes,
    )
