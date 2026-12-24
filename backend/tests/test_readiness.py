"""python tests/test_readiness.py (или pytest)."""
import os
import sys

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))
from app.readiness import enrich, score_day  # noqa: E402


def day(d, stress, hr=55.0, resp=14.0, deep=80, rem=100, light=200, awake=30, high=200):
    return {"date": d, "night_stress_avg": stress, "night_hr_avg": hr, "night_resp_avg": resp,
            "deep_min": deep, "rem_min": rem, "light_min": light, "awake_min": awake,
            "day_stress_high_min": high}


def norm(n=5):
    # норма: стресс 14/16 чередуется (mean 15, SD 1 -> пол 3), пульс 55
    return [day(f"2026-12-{i + 1:02d}", 14 if i % 2 else 16) for i in range(n)]


def score(today, base=None):
    rows = enrich((base or norm()) + [today])
    return score_day(rows, len(rows) - 1)


def test_calibration():
    rows = enrich(norm(2) + [day("2026-12-03", 15)])
    assert score_day(rows, 2)["score"] is None


def test_at_norm_is_60():
    assert score(day("2026-12-06", 15))["score"] == 60


def test_direction():
    base = score(day("2026-12-06", 15))["score"]
    assert score(day("2026-12-06", 9))["score"] > base      # стресс ниже = HRV выше
    assert score(day("2026-12-06", 24))["score"] < base     # стресс выше
    assert score(day("2026-12-06", 15, hr=60))["score"] < base
    assert score(day("2026-12-06", 15, deep=20, rem=40, light=100))["score"] < base  # мало сна


def test_more_is_not_always_better():
    at = score(day("2026-12-06", 15))["score"]
    assert score(day("2026-12-06", 15, resp=11))["score"] == at  # медленное дыхание не «лучше обычного»
    long, longer = (score(day("2026-12-06", 15, light=x))["score"] for x in (260, 700))
    assert at < long == longer                                   # 14 ч сна не лучше 8


def test_label_says_words():
    assert [score(day("2026-12-06", x))["label"] for x in (6, 15, 27)] == [
        "Ночь лучше обычной", "Обычная ночь", "Ночь слабее обычной"]


def test_clamp():
    # z каждого показателя ограничен ±3, поэтому худший день ≈ 60 − 15·3·0.9 = 20, а не 0
    assert score(day("2026-12-06", 60, hr=80, resp=20, deep=0, rem=0, light=60, awake=200))["score"] <= 20
    assert 0 <= score(day("2026-12-06", 0, hr=40))["score"] <= 100


def test_illness_flag():
    r = score(day("2026-12-06", 15, hr=58, resp=15.5))
    assert any("простуда" in f for f in r["flags"])


def test_trend_flag():
    rows = norm(5) + [day("2026-12-06", 19), day("2026-12-07", 19), day("2026-12-08", 19)]
    r = score_day(enrich(rows), len(rows) - 1)
    assert any("усталость" in f for f in r["flags"])


def test_prev_load_needs_consecutive_day():
    rows = enrich([day("2026-12-01", 15), day("2026-12-05", 15)])
    assert rows[1]["prev_stress_high_min"] is None


if __name__ == "__main__":
    for name, fn in list(globals().items()):
        if name.startswith("test_"):
            fn()
            print("ok", name)
