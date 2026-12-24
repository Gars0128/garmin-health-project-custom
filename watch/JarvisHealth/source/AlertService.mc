using Toybox.Background;
using Toybox.Communications;
using Toybox.Lang;
using Toybox.SensorHistory;
using Toybox.System;
using Toybox.Time;
using Toybox.Application.Storage;

//! Фон раз в 15 минут. Утром сам отправляет ночь, пока сервер не ответит, что разбор ушёл. Днём: стресс держится высоким или батарея на нуле -> Jarvis пишет в Telegram, что делать сейчас.
//! Решение принимают часы: сервер и Grok вызываются только при реальном сигнале.
(:background)
class JarvisAlertDelegate extends System.ServiceDelegate {

    const URL = "https://your-backend.vercel.app/v1/alert";
    const NIGHT_URL = "https://your-backend.vercel.app/v1/night";
    const STRESS_HIGH = 60;      // Garmin: 51-75 средний, 76+ высокий; среднее 60+ за 30 мин без движения = держится
    const BATTERY_LOW = 15;
    const COOLDOWN_SEC = 2 * 3600;

    function initialize() {
        ServiceDelegate.initialize();
    }

    function onTemporalEvent() as Void {
        if (nightPending()) {
            var night = Snapshot.collect();
            Snapshot.addNight(night);
            post(NIGHT_URL, night, method(:onNight));
            return;
        }
        var trigger = check();
        if (trigger == null) {
            Background.exit(null);
            return;
        }
        Storage.setValue(trigger, Time.now().value());
        var d = Snapshot.collect();
        d["trigger"] = trigger;
        var s30 = stress30();
        if (s30 != null) {
            d["stress_avg_30m"] = s30;
        }
        post(URL, d, method(:onResponse));
    }

    function post(url as Lang.String, d as Lang.Dictionary, callback) as Void {
        Communications.makeWebRequest(url, d, {
            :method => Communications.HTTP_REQUEST_METHOD_POST,
            :headers => {
                "Content-Type" => Communications.REQUEST_CONTENT_TYPE_JSON,
                "X-Jarvis-Token" => Secrets.API_TOKEN
            },
            :responseType => Communications.HTTP_RESPONSE_CONTENT_TYPE_JSON
        }, callback);
    }

    //! Утро (5-14), и за сегодня ночь ещё не принята. Нет связи с телефоном — попробуем через 15 минут.
    function nightPending() as Lang.Boolean {
        var hour = System.getClockTime().hour;
        return hour >= 5 && hour < 14 && !today().equals(Storage.getValue("night"));
    }

    function today() as Lang.String {
        var t = Time.Gregorian.info(Time.now(), Time.FORMAT_SHORT);
        return t.year + "-" + t.month + "-" + t.day;
    }

    function onNight(code as Lang.Number, data as Lang.Dictionary or Lang.String or Null) as Void {
        if (code == 200 && data instanceof Lang.Dictionary && data.get("sent") == true) {
            Storage.setValue("night", today());
        }
        Background.exit(null);
    }

    function onResponse(code as Lang.Number, data as Lang.Dictionary or Lang.String or Null) as Void {
        Background.exit(null);
    }

    //! "stress", "battery" или null. Ночью (23-08) молчим: стресс во сне меряет восстановление, не тревогу.
    function check() as Lang.String or Null {
        var hour = System.getClockTime().hour;
        if (hour < 8 || hour >= 23) {
            return null;
        }
        var now = Time.now().value();
        var s30 = stress30();
        if (s30 != null && s30 >= STRESS_HIGH && cooled("stress", now)) {
            return "stress";
        }
        if (hour >= 10 && hour < 21 && (Toybox has :SensorHistory) && (SensorHistory has :getBodyBatteryHistory)) {
            var bb = Snapshot.stats(SensorHistory.getBodyBatteryHistory({:period => 1, :order => SensorHistory.ORDER_NEWEST_FIRST}));
            if (bb != null && bb[0] <= BATTERY_LOW && cooled("battery", now)) {
                return "battery";
            }
        }
        return null;
    }

    //! Средний стресс за 30 минут; null, если точек мало (часы сняты или шла тренировка).
    function stress30() as Lang.Number or Null {
        if (!(Toybox has :SensorHistory) || !(SensorHistory has :getStressHistory)) {
            return null;
        }
        var s = Snapshot.stats(SensorHistory.getStressHistory({:period => new Time.Duration(30 * 60), :order => SensorHistory.ORDER_NEWEST_FIRST}));
        return s != null && s[4] >= 5 ? s[2] : null;
    }

    function cooled(key as Lang.String, now as Lang.Number) as Lang.Boolean {
        var last = Storage.getValue(key);
        return !(last instanceof Lang.Number) || now - last >= (key.equals("battery") ? 8 * 3600 : COOLDOWN_SEC);
    }
}
