using Toybox.WatchUi;
using Toybox.Graphics;
using Toybox.Lang;
using Toybox.Time;
using Toybox.Application.Storage;

//! Мини-экран в списке виджетов: заряд сейчас и вывод последней ночи.
(:glance)
class JarvisGlance extends WatchUi.GlanceView {

    const NIGHT_SEC = 18 * 3600; // вывод старше — уже про прошлую ночь, не показываем

    function initialize() {
        GlanceView.initialize();
    }

    function onUpdate(dc as Graphics.Dc) as Void {
        var h = dc.getHeight();
        var bb = Snapshot.bodyBattery();
        var note = "нажми: анализ";
        var last = Storage.getValue("last");
        var at = Storage.getValue("lastAt");
        if (last instanceof Lang.Dictionary && at instanceof Lang.Number) {
            var age = Time.now().value() - at;
            if (age >= 0 && age < NIGHT_SEC && last.get("title") instanceof Lang.String) {
                note = last.get("title");
            }
        }
        var left = Graphics.TEXT_JUSTIFY_LEFT | Graphics.TEXT_JUSTIFY_VCENTER;
        dc.setColor(Graphics.COLOR_WHITE, Graphics.COLOR_TRANSPARENT);
        dc.drawText(0, h * 28 / 100, Graphics.FONT_GLANCE, "Jarvis  " + (bb == null ? "--" : bb + "%"), left);
        dc.setColor(0x16222E, Graphics.COLOR_TRANSPARENT);
        dc.fillRoundedRectangle(0, h / 2 - 2, dc.getWidth(), 4, 2);
        if (bb != null && bb > 0) {
            dc.setColor(bb >= 70 ? 0x48D696 : (bb >= 45 ? 0x4AB2EC : 0xFF845C), Graphics.COLOR_TRANSPARENT);
            dc.fillRoundedRectangle(0, h / 2 - 2, dc.getWidth() * bb / 100, 4, 2);
        }
        dc.setColor(0x8A9BAB, Graphics.COLOR_TRANSPARENT);
        dc.drawText(0, h * 74 / 100, Graphics.FONT_GLANCE, note, left);
    }
}
