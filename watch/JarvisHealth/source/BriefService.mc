using Toybox.Communications;
using Toybox.Lang;
using Toybox.System;
using Toybox.Timer;
using Toybox.Time;
using Toybox.Application.Storage;

//! Tap: собрать свежие данные часов -> Jarvis в облаке -> разбор Grok уходит в Telegram, на часы короткий итог.
module BriefService {

    const URL = "https://your-backend.vercel.app/v1/watch-report";

    var _view as JarvisHealthView or Null = null;
    var _pending as Lang.Boolean = false;
    var _guard as Timer.Timer or Null = null;
    // свой предел ожидания: если телефон потерял запрос, колбэк не придёт никогда и экран висел бы вечно
    const TIMEOUT_MS = 25000;

    function requestBrief(view as JarvisHealthView) as Void {
        if (_pending) {
            return; // второй тап во время отправки не шлёт второй отчёт
        }
        _pending = true;
        _view = view;
        view.setBusy(true);

        var data = Snapshot.collect();
        if (System.getClockTime().hour < 14) { // позже ночь уже не помещается в 14 часов истории
            Snapshot.addNight(data);
        }
        var options = {
            :method => Communications.HTTP_REQUEST_METHOD_POST,
            :headers => {
                "Content-Type" => Communications.REQUEST_CONTENT_TYPE_JSON,
                "X-Jarvis-Token" => Secrets.API_TOKEN
            },
            :responseType => Communications.HTTP_RESPONSE_CONTENT_TYPE_JSON
        };
        Communications.makeWebRequest(URL, data, options, new Lang.Method(BriefService, :onResponse));
        _guard = new Timer.Timer();
        _guard.start(new Lang.Method(BriefService, :onTimeout), TIMEOUT_MS, false);
    }

    function onTimeout() as Void {
        if (_pending && _view != null) {
            _pending = false;
            _view.setError("Нет ответа. Проверь телефон и нажми ещё");
        }
    }

    function onResponse(responseCode as Lang.Number, data as Lang.Dictionary or Lang.String or Null) as Void {
        var late = !_pending;
        _pending = false;
        if (_guard != null) {
            _guard.stop();
            _guard = null;
        }
        var view = _view;
        if (view == null || (late && !view.canRequest())) {
            return; // ответ опоздал, а человек уже смотрит другой результат: экран из-под него не выдёргиваем
        }
        if (responseCode != 200 || !(data instanceof Lang.Dictionary)) {
            view.setError(errorText(responseCode));
            return;
        }
        var parts = data.get("parts");
        if (parts instanceof Lang.Array && parts.size() > 0) { // без ночи не запоминаем: через минуту она может прийти
            Storage.setValue("last", data);
            Storage.setValue("lastAt", Time.now().value());
        }
        view.showResult(data, true);
    }

    function errorText(code as Lang.Number) as Lang.String {
        if (code == Communications.BLE_CONNECTION_UNAVAILABLE || code == Communications.BLE_HOST_TIMEOUT) {
            return "Нет связи с телефоном";
        }
        if (code == Communications.NETWORK_REQUEST_TIMED_OUT || code == Communications.BLE_SERVER_TIMEOUT) {
            return "Сервер не ответил, нажми ещё";
        }
        if (code >= 500) {
            return "Сервер занят, нажми ещё";
        }
        if (code == 401) {
            return "Ошибка доступа (токен)";
        }
        return "Ошибка связи " + code.toString();
    }
}
