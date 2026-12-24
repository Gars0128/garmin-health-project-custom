using Toybox.Application;
using Toybox.Background;
using Toybox.Time;
using Toybox.WatchUi;

//! Виджет Jarvis Health: кнопка «разбор в Telegram» и фон раз в 15 минут (ночь утром, стресс днём).
(:background, :glance)
class JarvisHealthApp extends Application.AppBase {

    const PERIOD_SEC = 15 * 60;

    function initialize() {
        AppBase.initialize();
    }

    function getServiceDelegate() {
        return [new JarvisAlertDelegate()];
    }

    //! Строка в списке виджетов: заряд и вывод видны без открытия.
    (:glance, :typecheck(false))
    function getGlanceView() {
        return [new JarvisGlance()];
    }

    (:typecheck(false))
    function getInitialView() {
        var every = Background.getTemporalEventRegisteredTime();
        if (!(every instanceof Time.Duration) || every.value() != PERIOD_SEC) {
            Background.registerForTemporalEvent(new Time.Duration(PERIOD_SEC));
        }
        var view = new JarvisHealthView();
        return [view, new JarvisHealthDelegate(view)];
    }
}
