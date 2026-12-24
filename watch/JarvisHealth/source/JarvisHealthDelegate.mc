using Toybox.WatchUi;
using Toybox.System;
using Toybox.Lang;

//! Управление. Запрос шлёт только реактор («нажми: анализ»); на экране тела тап открывает орган и в Telegram ничего не уходит.
class JarvisHealthDelegate extends WatchUi.BehaviorDelegate {

    var _view as JarvisHealthView;
    var _deeper = WatchUi.SWIPE_DOWN; // куда смахнул с главного экрана, там и «дальше»; обратный жест возвращает к телу

    function initialize(view as JarvisHealthView) {
        BehaviorDelegate.initialize();
        _view = view;
    }

    function onTap(clickEvent) as Lang.Boolean {
        if (_view.canRequest()) {
            BriefService.requestBrief(_view);
        } else if (_view.page() == 0) {
            var xy = clickEvent.getCoordinates();
            var w = System.getDeviceSettings().screenWidth;
            var top = xy[1] < w / 2;
            if (xy[0] < w * 35 / 100) {
                _view.openPart(top ? "Нервы" : "Дыхание");
            } else if (xy[0] > w * 65 / 100) {
                _view.openPart(top ? "Сердце" : "Сон");
            }
        }
        return true;
    }

    function onSwipe(event) as Lang.Boolean {
        var dir = event.getDirection();
        if (dir != WatchUi.SWIPE_UP && dir != WatchUi.SWIPE_DOWN) {
            return false;
        }
        if (_view.page() == 0) {
            _deeper = dir;
        }
        _view.step(dir == _deeper ? 1 : -1);
        return true;
    }

    //! Верхняя кнопка: на реакторе анализ, дальше листает экраны.
    function onKey(keyEvent) as Lang.Boolean {
        if (keyEvent.getKey() != WatchUi.KEY_ENTER) {
            return false;
        }
        if (_view.canRequest()) {
            BriefService.requestBrief(_view);
        } else {
            _view.step(1);
        }
        return true;
    }

    //! Назад с экрана органа — к телу, с тела — выход.
    function onBack() as Lang.Boolean {
        if (_view.page() == 0) {
            return false;
        }
        _view.go(0);
        return true;
    }
}
