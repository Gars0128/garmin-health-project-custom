using Toybox.Lang;
using Toybox.System;
using Toybox.SensorHistory;
using Toybox.ActivityMonitor;
using Toybox.Activity;
using Toybox.UserProfile;
using Toybox.Time;

//! Снимок состояния с часов. Общий для кнопки и для фоновой проверки, поэтому (:background). Мини-экрану нужен только заряд.
(:background, :glance)
module Snapshot {

    //! Всё, что часы знают прямо сейчас. Пустые значения не шлём.
    function collect() as Lang.Dictionary {
        var d = {};
        var ct = System.getClockTime();
        d["local_time"] = ct.hour.format("%02d") + ":" + ct.min.format("%02d");

        var am = ActivityMonitor.getInfo();
        put(d, "steps", am.steps);
        put(d, "calories", am.calories);
        put(d, "floors", am.floorsClimbed);
        if (am.activeMinutesDay != null) {
            put(d, "active_min_day", am.activeMinutesDay.total);
        }
        if (am.activeMinutesWeek != null) {
            put(d, "active_min_week", am.activeMinutesWeek.total);
        }
        if (am has :respirationRate) {
            put(d, "respiration", am.respirationRate);
        }
        if (am has :stressScore) {
            put(d, "stress", am.stressScore);
        }

        var prof = UserProfile.getProfile();
        put(d, "resting_hr", prof.restingHeartRate);
        if (prof has :averageRestingHeartRate) {
            put(d, "resting_hr_7d", prof.averageRestingHeartRate);
        }

        var ai = Activity.getActivityInfo(); // в фоне может быть null
        var hrNow = ai != null ? ai.currentHeartRate : null;
        var four = new Time.Duration(4 * 3600);
        if (Toybox has :SensorHistory) {
            if (SensorHistory has :getHeartRateHistory) {
                var s = stats(SensorHistory.getHeartRateHistory({:period => four, :order => SensorHistory.ORDER_NEWEST_FIRST}));
                if (s != null) {
                    if (hrNow == null) {
                        hrNow = s[0];
                    }
                    put(d, "hr_min_4h", s[1]);
                    put(d, "hr_avg_4h", s[2]);
                }
            }
            if (SensorHistory has :getStressHistory) {
                var s = stats(SensorHistory.getStressHistory({:period => four, :order => SensorHistory.ORDER_NEWEST_FIRST}));
                if (s != null) {
                    if (d.get("stress") == null) {
                        put(d, "stress", s[0]);
                    }
                    put(d, "stress_avg_4h", s[2]);
                    put(d, "stress_max_4h", s[3]);
                }
            }
            if (SensorHistory has :getBodyBatteryHistory) {
                var s = stats(SensorHistory.getBodyBatteryHistory({:period => new Time.Duration(24 * 3600), :order => SensorHistory.ORDER_NEWEST_FIRST}));
                if (s != null) {
                    put(d, "body_battery", s[0]);
                    put(d, "body_battery_min_24h", s[1]);
                    put(d, "body_battery_max_24h", s[3]);
                }
            }
            if (SensorHistory has :getOxygenSaturationHistory) {
                var s = stats(SensorHistory.getOxygenSaturationHistory({:period => 1, :order => SensorHistory.ORDER_NEWEST_FIRST}));
                if (s != null) {
                    put(d, "spo2", s[0]);
                }
            }
        }
        put(d, "heart_rate", hrNow);
        return d;
    }

    //! Пульс и стресс за 14 ч шагом 6 минут (новые в конце, -1 = нет данных): из них сервер находит ночь без Garmin Connect.
    function addNight(d as Lang.Dictionary) as Void {
        if (!(Toybox has :SensorHistory)) {
            return;
        }
        var opt = {:period => new Time.Duration(SLOTS * SLOT_SEC), :order => SensorHistory.ORDER_NEWEST_FIRST};
        if (SensorHistory has :getHeartRateHistory) {
            d["hr_series"] = series(SensorHistory.getHeartRateHistory(opt));
        }
        if (SensorHistory has :getStressHistory) {
            d["stress_series"] = series(SensorHistory.getStressHistory(opt));
        }
    }

    const SLOTS = 140;
    const SLOT_SEC = 360;

    function series(iter) as Lang.Array {
        var out = new [SLOTS];
        for (var i = 0; i < SLOTS; i++) {
            out[i] = -1;
        }
        if (iter == null) {
            return out;
        }
        var now = Time.now().value();
        var slot = -1;
        var sum = 0;
        var n = 0;
        var smp = iter.next();
        while (smp != null) {
            var v = smp.data;
            var at = (now - smp.when.value()) / SLOT_SEC;
            if (at != slot) {
                if (n > 0) {
                    out[SLOTS - 1 - slot] = (sum / n).toNumber();
                }
                slot = at;
                sum = 0;
                n = 0;
            }
            if (v != null && v != ActivityMonitor.INVALID_HR_SAMPLE && v >= 0 && at >= 0 && at < SLOTS) {
                sum += v;
                n += 1;
            }
            smp = iter.next();
        }
        if (n > 0) {
            out[SLOTS - 1 - slot] = (sum / n).toNumber();
        }
        return out;
    }

    //! Body Battery прямо сейчас, то же число, что в Garmin Connect; null, если часы его ещё не посчитали.
    function bodyBattery() as Lang.Number or Null {
        if (!(Toybox has :SensorHistory) || !(SensorHistory has :getBodyBatteryHistory)) {
            return null;
        }
        var s = stats(SensorHistory.getBodyBatteryHistory({:period => new Time.Duration(4 * 3600), :order => SensorHistory.ORDER_NEWEST_FIRST}));
        return s == null ? null : s[0];
    }

    function heartNow() as Lang.Number or Null {
        var ai = Activity.getActivityInfo();
        if (ai != null && ai.currentHeartRate != null) {
            return ai.currentHeartRate;
        }
        if (!(Toybox has :SensorHistory) || !(SensorHistory has :getHeartRateHistory)) {
            return null;
        }
        var s = stats(SensorHistory.getHeartRateHistory({:period => new Time.Duration(600), :order => SensorHistory.ORDER_NEWEST_FIRST}));
        return s == null ? null : s[0];
    }

    function stressNow() as Lang.Number or Null {
        if (!(Toybox has :SensorHistory) || !(SensorHistory has :getStressHistory)) {
            return null;
        }
        var s = stats(SensorHistory.getStressHistory({:period => new Time.Duration(1800), :order => SensorHistory.ORDER_NEWEST_FIRST}));
        return s == null ? null : s[0];
    }

    //! [последнее, мин, среднее, макс, число точек] по истории; null, если валидных точек нет.
    function stats(iter) as Lang.Array or Null {
        if (iter == null) {
            return null;
        }
        var n = 0;
        var sum = 0;
        var last = null;
        var mn = null;
        var mx = null;
        var smp = iter.next();
        while (smp != null) {
            var v = smp.data;
            if (v != null && v != ActivityMonitor.INVALID_HR_SAMPLE) {
                v = v.toNumber();
                if (last == null) {
                    last = v;
                }
                if (mn == null || v < mn) {
                    mn = v;
                }
                if (mx == null || v > mx) {
                    mx = v;
                }
                sum += v;
                n += 1;
            }
            smp = iter.next();
        }
        return n == 0 ? null : [last, mn, sum / n, mx, n];
    }

    function put(d as Lang.Dictionary, key as Lang.String, v) as Void {
        if (v != null) {
            d[key] = v.toNumber();
        }
    }
}
