using Toybox.WatchUi;
using Toybox.Graphics;
using Toybox.Lang;
using Toybox.Timer;
using Toybox.Math;
using Toybox.Attention;
using Toybox.System;
using Toybox.Time;
using Toybox.Application.Storage;

//! Реактор с зарядом -> тап: анализ, разбор уходит в Telegram -> луч сканирует тело, фигура заливается цветом до Body Battery,
//! органы окрашены по частям (нервы, дыхание, сердце), вокруг цифры ночи и «обычно N».
//! Смахнул — камера приближается к мозгу, сердцу, лёгким, сну; обратно — отъезжает к телу. Запрос шлёт только тап на реакторе.
class JarvisHealthView extends WatchUi.View {

    enum { IDLE, SENDING, DONE, FAILED }

    const BLUE = 0x4AB2EC;
    const BLUE_DIM = 0x0F3D5C;
    const BLUE_DEEP = 0x07263B;
    const TRACK = 0x16222E;
    const MUTED = 0x8A9BAB;
    const FAINT = 0x5F7080;
    const CENTER = 5;            // TEXT_JUSTIFY_CENTER | TEXT_JUSTIFY_VCENTER
    const FRAME_MS = 50;          // минимум таймера Venu 2
    const FILL_FRAMES = 24;      // ~1.2 с луч и заливка
    const LIVE_FRAMES = 300;     // ещё ~14 с бьётся сердце, потом экран замирает и бережёт батарею

    var _state = IDLE;
    var _frame = 0;
    var _timer as Timer.Timer or Null = null;
    var _title as Lang.String = "";
    var _score as Lang.Number or Null = null;
    var _parts as Lang.Array = [];
    var _live as Lang.Number or Null = null;
    var _advice as Lang.String = "";
    var _level as Lang.Number = 0;
    var _dim = null;
    var _fill = null;
    var _brain = null;
    var _fCaption;
    var _fLabel;
    var _fValue;
    var _fHero;
    var _heart = null;
    var _error as Lang.String = "";

    const FRESH_SEC = 30 * 60;   // столько прошлый анализ показываем сразу, без нового запроса
    const DIVE_MS = 420;         // один нырок тело <-> орган; орган -> орган это два нырка подряд
    const FLY = 5;               // кадров полёта в Organs.ids, последний без прозрачности
    const TEXT_MS = 220;
    const REVEAL_MS = 300;
    const TOAST_MS = 4000;
    const BEAT_MS = 420;
    const BREATH_MS = 4300;
    const WAVE_MS = 2400;
    const BODY_K = 820 / 268.0;  // пикселей источника в пикселе body_*.png (tools/make_body.py)
    // камера: точка тела в координатах источника, где она на экране, масштаб. У органов масштаб = высота кадра / высота органа в теле
    const CAMS = {
        "" => [512, 514, 208, 208, 268 / 820.0],
        "Нервы" => [512, 148, 208, 108, 3.14],
        "Сердце" => [528, 312, 208, 110, 2.6],
        "Дыхание" => [512, 312, 208, 108, 1.55],
        "Сон" => [512, 148, 208, 108, 1.6]
    };
    const ORDER = ["Нервы", "Сердце", "Дыхание", "Сон"];
    const TITLES = {"Нервы" => "Стресс во сне", "Сердце" => "Пульс во сне", "Дыхание" => "Дыхание во сне", "Сон" => "Сон"};
    const DAYS = ["вс", "пн", "вт", "ср", "чт", "пт", "сб"];

    var _pages as Lang.Array = [""];  // "" — всё тело, дальше только органы, по которым есть данные
    var _page as Lang.Number = 0;
    var _from as Lang.Number = 0;
    var _movedAt as Lang.Number or Null = null;
    var _lockUntil as Lang.Number = 0;
    var _toast as Lang.String = "";
    var _toastUntil as Lang.Number = 0;
    var _week as Lang.Array = [];
    var _snap = null;
    var _ids as Lang.Array = [];      // кадры открытого органа: FLY для полёта, дальше движение
    var _frames as Lang.Array = [];
    var _fly as Lang.Array = [];
    var _flyFrom as Lang.Array = [];
    var _animAt as Lang.Number = 0;
    var _ink = 1.0; // проявление подписей после полёта, 0..1
    var _moveMs as Lang.Number = DIVE_MS;
    var _nowText as Lang.String = "";

    function initialize() {
        View.initialize();
        _fCaption = WatchUi.loadResource(Rez.Fonts.caption);
        _fLabel = WatchUi.loadResource(Rez.Fonts.label);
        _fValue = WatchUi.loadResource(Rez.Fonts.value);
        _fHero = WatchUi.loadResource(Rez.Fonts.hero);
    }

    function onShow() as Void {
        _live = Snapshot.bodyBattery();
        var at = Storage.getValue("lastAt");
        var age = at instanceof Lang.Number ? Time.now().value() - at : -1;
        var fresh = age >= 0 && age < FRESH_SEC;
        if (_state == DONE && !fresh) {
            _state = IDLE;
        } else if (_state == IDLE && fresh) {
            var last = Storage.getValue("last");
            if (last instanceof Lang.Dictionary) {
                showResult(last, false);
            }
        }
        startAnim();
    }

    function onHide() as Void {
        stopAnim();
    }

    //! Ответ сервера. isNew = false — прошлый анализ из памяти часов: без вибрации и без слов про Telegram.
    function showResult(data as Lang.Dictionary, isNew as Lang.Boolean) as Void {
        var title = data.get("title");
        var parts = data.get("parts");
        var lines = data.get("lines");
        var week = data.get("week");
        _week = week instanceof Lang.Array ? week : [];
        setResult(
            title instanceof Lang.String ? title : "Jarvis",
            Snapshot.bodyBattery(),
            parts instanceof Lang.Array ? parts : [],
            lines instanceof Lang.Array && lines.size() > 0 ? lines[0].toString() : "",
            data.get("level") instanceof Lang.Number ? data.get("level") : 0,
            isNew);
        if (isNew && _parts.size() > 0) {
            _toast = data.get("posted") == true ? "разбор в Telegram" : "разбор уже в Telegram";
            _toastUntil = System.getTimer() + TOAST_MS;
        }
    }

    function canRequest() as Lang.Boolean {
        return _state == IDLE || _state == FAILED || (_state == DONE && _pages.size() == 1); // ночь не дошла: можно спросить ещё
    }

    //! Шаг по экранам: +1 глубже, -1 назад к телу. На краях и во время движения ничего не происходит.
    function step(d as Lang.Number) as Void {
        go(_page + d);
    }

    function openPart(name as Lang.String) as Void {
        go(_pages.indexOf(name));
    }

    function page() as Lang.Number {
        return _state == DONE ? _page : 0;
    }

    function go(i as Lang.Number) as Void {
        var now = System.getTimer();
        if (_state != DONE || i < 0 || i >= _pages.size() || i == _page || now < _lockUntil) {
            return;
        }
        if (_snap == null) {
            _snap = snapshot();
        }
        _from = _page;
        _page = i;
        _moveMs = _from > 0 && i > 0 ? 2 * DIVE_MS : DIVE_MS;
        _toastUntil = 0;
        _frame = FILL_FRAMES;
        _flyFrom = _fly;
        var name = _pages[i] as Lang.String;
        var p = part(name);
        _ids = Organs.ids(name, pick(p, "good", "ok", "low"));
        _frames = [];
        _fly = [];
        for (var n = 0; n < FLY && n < _ids.size(); n++) {
            _fly.add(WatchUi.loadResource(_ids[n]));
        }
        var live = null;
        if (name.equals("Нервы")) {
            live = Snapshot.stressNow();
        } else if (name.equals("Сердце")) {
            live = Snapshot.heartNow();
            _beatMs = live == null || live < 30 ? 1000 : 60000 / live;
        }
        _nowText = live == null ? "" : "сейчас " + live;
        _movedAt = System.getTimer(); // после загрузки картинок, иначе полёт начнётся с середины
        _lockUntil = _movedAt + _moveMs;
        startAnim();
        WatchUi.requestUpdate();
    }

    var _beatMs as Lang.Number = 1000;

    //! Тело с заливкой и органами одной картинкой: при зуме масштабируем её одну, а не четыре слоя.
    function snapshot() {
        var w = _dim.getWidth();
        var h = _dim.getHeight();
        var ref = Graphics.createBufferedBitmap({:width => w, :height => h});
        var dc = ref.get().getDc();
        dc.setColor(Graphics.COLOR_BLACK, Graphics.COLOR_BLACK);
        dc.clear();
        dc.drawBitmap(0, 0, _dim);
        if (_score != null) {
            var level = h - h * _score / 100;
            dc.setClip(0, level, w, h - level);
            dc.drawBitmap(0, 0, _fill);
            dc.clearClip();
        }
        if (_brain != null) {
            dc.drawBitmap(0, 0, _brain);
        }
        if (_heart != null) {
            dc.drawBitmap(0, 0, _heart);
        }
        return ref;
    }

    function setBusy(busy as Lang.Boolean) as Void {
        if (busy) {
            _state = SENDING;
            _frame = 0;
            startAnim();
        }
        WatchUi.requestUpdate();
    }

    function setError(msg as Lang.String) as Void {
        _state = FAILED;
        _error = msg;
        stopAnim();
        WatchUi.requestUpdate();
    }

    function setResult(title as Lang.String, score as Lang.Number or Null, parts as Lang.Array,
            advice as Lang.String, level as Lang.Number, isNew as Lang.Boolean) as Void {
        _state = DONE;
        _title = title;
        _score = score;
        _parts = parts;
        _advice = advice;
        _level = level;
        _page = 0;
        _movedAt = null;
        _fly = [];
        _flyFrom = [];
        _ids = [];
        _frames = [];
        _snap = null;
        _lockUntil = System.getTimer() + (isNew ? 1500 : 0); // нетерпеливый тап во время анализа не должен открыть орган
        _pages = [""];
        for (var i = 0; i < ORDER.size(); i++) {
            if (find(ORDER[i]) != null) {
                _pages.add(ORDER[i]);
            }
        }
        if (isNew && level == 2 && (Toybox has :Attention) && (Attention has :vibrate)) {
            Attention.vibrate([new Attention.VibeProfile(50, 200)]);
        }
        _frame = 0;
        _dim = WatchUi.loadResource(Rez.Drawables.body_dim);
        _fill = WatchUi.loadResource(pick(score, Rez.Drawables.body_good, Rez.Drawables.body_ok, Rez.Drawables.body_low));
        _brain = organ("Нервы", Rez.Drawables.brain_good, Rez.Drawables.brain_ok, Rez.Drawables.brain_low);
        _heart = organ("Сердце", Rez.Drawables.heart_good, Rez.Drawables.heart_ok, Rez.Drawables.heart_low);
        startAnim(); // заливка снизу вверх
        WatchUi.requestUpdate();
    }

    function pick(p as Lang.Number or Null, good, ok, low) {
        return p == null || p < 45 ? low : (p >= 70 ? good : ok);
    }

    //! Рисунок органа в цвете его %; null, если данных по органу нет: тогда его не рисуем.
    function organ(name as Lang.String, good, ok, low) {
        var p = part(name);
        return p == null ? null : WatchUi.loadResource(pick(p, good, ok, low));
    }

    function find(name as Lang.String) as Lang.Dictionary or Null {
        for (var i = 0; i < _parts.size(); i++) {
            var d = _parts[i];
            if (d instanceof Lang.Dictionary && name.equals(d.get("name"))) {
                return d;
            }
        }
        return null;
    }

    function part(name as Lang.String) as Lang.Number or Null {
        var d = find(name);
        var p = d == null ? null : d.get("pct");
        return p instanceof Lang.Number ? p : null;
    }

    function startAnim() as Void {
        if (_timer == null) {
            _timer = new Timer.Timer();
            _timer.start(method(:tick), FRAME_MS, true);
        }
    }

    function stopAnim() as Void {
        if (_timer != null) {
            _timer.stop();
            _timer = null;
        }
    }

    function tick() as Void {
        _frame += 1;
        if (_page > 0 && _frames.size() < _ids.size() - FLY && System.getTimer() > _lockUntil) {
            _frames.add(WatchUi.loadResource(_ids[_frames.size() + FLY])); // по кадру за тик, чтобы экран не замирал
            _animAt = System.getTimer(); // движение начнётся с первого кадра, без скачка
        }
        if (_state == DONE && _frame >= LIVE_FRAMES) {
            stopAnim();
        }
        WatchUi.requestUpdate();
    }

    //! Цвет по %: зелёный 70+, синий 45–69, оранжевый ниже.
    function pctColor(p as Lang.Number or Null) as Lang.Number {
        if (p == null) {
            return Graphics.COLOR_LT_GRAY;
        }
        return p >= 70 ? 0x48D696 : (p >= 45 ? BLUE : 0xFF845C);
    }

    function onUpdate(dc as Graphics.Dc) as Void {
        var w = dc.getWidth();
        var h = dc.getHeight();
        dc.setColor(Graphics.COLOR_BLACK, Graphics.COLOR_BLACK);
        dc.clear();
        dc.setAntiAlias(true);

        if (_state == DONE) {
            var t = _movedAt == null ? _moveMs + REVEAL_MS : System.getTimer() - _movedAt;
            _ink = t < _moveMs + TEXT_MS && t >= _moveMs ? (t - _moveMs) / (TEXT_MS * 1.0) : 1.0;
            if (t < _moveMs) {
                drawMove(dc, w, t);
            } else if (_page == 0) {
                drawBody(dc, w, h);
            } else {
                drawPart(dc, w, t - _moveMs);
            }
            drawDots(dc, w);
            return;
        }

        drawReactor(dc, w, h);
    }

    //! Реактор: кольца вращаются, в ядре заряд прямо сейчас. При отправке кольца ускоряются и бегут шаги анализа.
    function drawReactor(dc as Graphics.Dc, w as Lang.Number, h as Lang.Number) as Void {
        var cx = w / 2;
        var cy = h / 2;
        var busy = _state == SENDING;
        var speed = busy ? 7 : 2;
        var breath = Math.sin(_frame * (busy ? 0.35 : 0.12));
        var core = _state == FAILED ? 0xFF5252 : (busy || _live == null ? BLUE : pctColor(_live));

        ring(dc, cx, cy, w * 47 / 100, 2, 36, _frame * speed, BLUE_DIM);
        ring(dc, cx, cy, w * 43 / 100, 3, 3, -_frame * speed, BLUE);
        ring(dc, cx, cy, w * 38 / 100, 1, 12, _frame * speed / 2, BLUE_DIM);
        ring(dc, cx, cy, w * 33 / 100, 4, 6, -_frame * speed / 2, busy ? BLUE : BLUE_DIM);
        if (busy) {
            dc.setPenWidth(2);
            for (var k = 0; k < 3; k++) {
                var p = ((_frame + k * 8) % 24) / 24.0;
                dc.setColor(p < 0.5 ? BLUE : BLUE_DIM, Graphics.COLOR_TRANSPARENT);
                dc.drawCircle(cx, cy, (w * (0.20 + 0.28 * p)).toNumber());
            }
        }
        var r = w * 24 / 100 + (breath * 4).toNumber();
        dc.setColor(BLUE_DEEP, Graphics.COLOR_TRANSPARENT);
        dc.fillCircle(cx, cy, r);
        dc.setPenWidth(2);
        dc.setColor(core, Graphics.COLOR_TRANSPARENT);
        dc.drawCircle(cx, cy, r);

        if (busy) {
            dc.drawText(cx, cy, _fLabel, STEPS[(_frame / 12) % STEPS.size()], CENTER);
        } else if (_state == FAILED) {
            dc.drawText(cx, cy, _fCaption,
                Graphics.fitTextToArea(_error, _fCaption, w * 38 / 100, h * 34 / 100, true), CENTER);
        } else {
            dc.setColor(Graphics.COLOR_WHITE, Graphics.COLOR_TRANSPARENT);
            dc.drawText(cx, cy - h * 2 / 100, _fHero, _live == null ? "--" : _live + "%", CENTER);
            dc.setColor(MUTED, Graphics.COLOR_TRANSPARENT);
            dc.drawText(cx, cy + h * 8 / 100, _fCaption, "нажми: анализ", CENTER);
        }
    }

    const STEPS = ["пульс", "стресс", "ночь", "анализ"];

    //! Кольцо из parts дуг, повёрнутое на turn градусов.
    function ring(dc as Graphics.Dc, cx as Lang.Number, cy as Lang.Number, r as Lang.Number, pen as Lang.Number,
            parts as Lang.Number, turn as Lang.Number, col as Lang.Number) as Void {
        dc.setPenWidth(pen);
        dc.setColor(col, Graphics.COLOR_TRANSPARENT);
        var step = 360 / parts;
        for (var i = 0; i < parts; i++) {
            var a = ((i * step + turn) % 360 + 360) % 360;
            dc.drawArc(cx, cy, r, Graphics.ARC_COUNTER_CLOCKWISE, a, (a + step * 2 / 3) % 360);
        }
    }

    //! Экран тела: заряд по ободу и в фигуре, по бокам четыре показателя ночи.
    function drawBody(dc as Graphics.Dc, w as Lang.Number, h as Lang.Number) as Void {
        var t = _frame >= FILL_FRAMES ? 1.0 : _frame / (FILL_FRAMES * 1.0);
        var ease = 1 - (1 - t) * (1 - t);
        var cx = w / 2;
        var now = _score == null ? 0 : _score * ease;

        dc.setPenWidth(4);
        dc.setColor(inked(TRACK), Graphics.COLOR_TRANSPARENT);
        dc.drawCircle(cx, h / 2, cx - 6);
        if (now >= 1) {
            dc.setColor(inked(pctColor(_score)), Graphics.COLOR_TRANSPARENT);
            dc.drawArc(cx, h / 2, cx - 6, Graphics.ARC_CLOCKWISE, 90, 90 - (now * 3.6).toNumber());
        }
        dc.setColor(inked(Graphics.COLOR_WHITE), Graphics.COLOR_TRANSPARENT);
        dc.drawText(cx, h * 11 / 100, _fHero, _score == null ? "--" : now.toNumber() + "%", CENTER);

        var bh = _dim.getHeight();
        var x = cx - _dim.getWidth() / 2;
        var top = h * 18 / 100;
        dc.drawBitmap(x, top, _dim);
        if (_score != null) {
            var level = top + bh - (bh * now / 100).toNumber();
            dc.setClip(0, level, w, top + bh - level);
            dc.drawBitmap(x, top, _fill);
            dc.clearClip();
        }
        var alive = _frame >= FILL_FRAMES && _frame < LIVE_FRAMES;
        if (_brain != null) {
            glow(dc, x, top, _brain, alive && low("Нервы") && _frame % 20 < 10);
        }
        if (_heart != null) {
            glow(dc, x, top, _heart, alive && _frame % 20 < (low("Сердце") ? 10 : 3)); // удар, при отклонении заметнее
        }

        metric(dc, "Нервы", "Стресс", w * 20 / 100, h * 36 / 100);
        metric(dc, "Сердце", "Пульс", w * 80 / 100, h * 36 / 100);
        metric(dc, "Дыхание", "Дыхание", w * 21 / 100, h * 63 / 100);
        metric(dc, "Сон", "Сон", w * 79 / 100, h * 63 / 100);

        dc.setColor(inked(Graphics.COLOR_WHITE), Graphics.COLOR_TRANSPARENT);
        dc.drawText(cx, h * 86 / 100, _fLabel, _title, CENTER);
        dc.setColor(inked(_level == 2 ? 0xFF845C : (_level == 1 ? BLUE : MUTED)), Graphics.COLOR_TRANSPARENT);
        dc.drawText(cx, h * 915 / 1000, _fCaption, System.getTimer() < _toastUntil ? _toast : _advice, CENTER);
    }

    //! Все переходы собраны из одного движения: вынырнуть из прежнего органа к телу, потом нырнуть в новый.
    //! У главного экрана своего нырка нет, он и есть тело.
    function drawMove(dc as Graphics.Dc, w as Lang.Number, t as Lang.Number) as Void {
        if (_from > 0 && t < DIVE_MS) {
            dive(dc, w, _pages[_from], _flyFrom, 1 - t / (DIVE_MS * 1.0));
        } else {
            dive(dc, w, _pages[_page], _fly, (t % DIVE_MS) / (DIVE_MS * 1.0));
        }
    }

    //! p = 0 — всё тело, как на главном экране; p = 1 — орган крупно. Тело вблизи уходит в темноту, орган проявляется из своего места.
    function dive(dc as Graphics.Dc, w as Lang.Number, name as Lang.String, fly as Lang.Array, p as Lang.Float) as Void {
        var a = CAMS[""] as Lang.Array;
        var b = CAMS[name] as Lang.Array;
        var e = p * p * (3 - 2 * p);
        var k = a[4] * Math.pow(b[4] / a[4], e);
        var x = a[2] + (b[0] - a[0]) * a[4];
        var y = a[3] + (b[1] - a[1]) * a[4];
        x += (b[2] - x) * e; // где сейчас на экране центр органа
        y += (b[3] - y) * e;
        var dark = (k - 0.6) / 0.9;
        if (dark < 1) {
            zoomed(dc, _snap, x - (b[0] - 318) * k, y - (b[1] - 104) * k, k * BODY_K);
            if (dark > 0) {
                dc.setFill(Graphics.createColor((255 * dark).toNumber(), 0, 0, 0));
                dc.fillRectangle(0, 0, w, w);
            }
        }
        var i = ((k - 0.4) / 0.1).toNumber() - 1; // ступень проявления: у тела орган не виден, к 0.9 полностью
        if (fly.size() > 0 && i >= 0) {
            var bmp = fly[i < FLY ? i : FLY - 1];
            var s = k / b[4] * fly[FLY - 1].getHeight() / bmp.getHeight();
            zoomed(dc, bmp, x - bmp.getWidth() * s / 2, y - bmp.getHeight() * s / 2, s);
        }
    }

    //! Сдвиг внутри матрицы: целые x и y у drawBitmap2 давали дрожание на пиксель.
    function zoomed(dc as Graphics.Dc, bmp, x, y, k) as Void {
        var m = new Graphics.AffineTransform();
        m.translate(x.toFloat(), y.toFloat());
        m.scale(k.toFloat(), k.toFloat());
        dc.drawBitmap2(0, 0, bmp, {:transform => m, :filterMode => Graphics.FILTER_MODE_BILINEAR});
    }

    //! Экран органа: крупный план, значение, место на шкале «обычно», справка и что делать. t — мс после полёта камеры.
    function drawPart(dc as Graphics.Dc, w as Lang.Number, t as Lang.Number) as Void {
        var name = _pages[_page] as Lang.String;
        var d = find(name) as Lang.Dictionary;
        var p = part(name);
        var cx = w / 2;
        var color = p == null || (p >= 45 && p < 70) ? Graphics.COLOR_WHITE : pctColor(p);
        if (_fly.size() == 0) {
            drawWeek(dc, cx, t, color);
        } else {
            drawOrgan(dc, name);
        }

        dc.setColor(inked(inked(MUTED)), Graphics.COLOR_TRANSPARENT);
        dc.drawText(cx, 229, _fCaption, TITLES[name], CENTER);
        dc.setColor(inked(inked(color)), Graphics.COLOR_TRANSPARENT);
        dc.drawText(cx, 258, _fValue, text(d, "val"), CENTER);
        dc.setColor(inked(inked(FAINT)), Graphics.COLOR_TRANSPARENT);
        dc.drawText(cx, 285, _fCaption, text(d, "norm"), CENTER);
        if (d.get("pos") instanceof Lang.Number) {
            scale(dc, cx, 306, d.get("pos") as Lang.Number, color);
        }
        var info = text(d, "info");
        if (_nowText.length() > 0) {
            info = info.length() > 0 ? _nowText + " · " + info : _nowText;
        }
        dc.setColor(inked(inked(MUTED)), Graphics.COLOR_TRANSPARENT);
        dc.drawText(cx, 328, _fCaption, info, CENTER);
        var note = d.get("note");
        if (note instanceof Lang.Array) {
            for (var i = 0; i < note.size() && i < 2; i++) {
                dc.setColor(inked(inked(i == 0 ? Graphics.COLOR_WHITE : BLUE)), Graphics.COLOR_TRANSPARENT);
                dc.drawText(cx, 355 + i * 24, _fCaption, note[i].toString(), CENTER);
            }
        }
    }

    //! Цвет подписи, пока она проявляется из чёрного.
    function inked(c as Lang.Number) as Lang.Number {
        if (_ink >= 1) {
            return c;
        }
        return ((((c >> 16) & 255) * _ink).toNumber() << 16) | ((((c >> 8) & 255) * _ink).toNumber() << 8) | ((c & 255) * _ink).toNumber();
    }

    function text(d as Lang.Dictionary, key as Lang.String) as Lang.String {
        var v = d.get(key);
        return v instanceof Lang.String ? v : "";
    }

    //! Движение готовыми кадрами: сердце бьётся в такт пульсу сейчас, лёгкие дышат, по мозгу идёт волна.
    function drawOrgan(dc as Graphics.Dc, name as Lang.String) as Void {
        var now = System.getTimer() - _animAt;
        var n = _frames.size();
        var bmp = _fly[FLY - 1];
        if (n > 0 && n == _ids.size() - FLY) {
            var i = 0;
            if (_frame < LIVE_FRAMES) {
                if (name.equals("Сердце")) {
                    i = (now % _beatMs) * n / (_beatMs < BEAT_MS ? _beatMs : BEAT_MS);
                } else if (name.equals("Дыхание")) {
                    i = (now % BREATH_MS) * (2 * n - 2) / BREATH_MS;
                    i = i < n ? i : 2 * n - 2 - i;
                } else {
                    i = (now % WAVE_MS) * n / WAVE_MS;
                }
            }
            bmp = _frames[i < n ? i : 0];
        }
        var cam = CAMS[name] as Lang.Array;
        dc.drawBitmap(cam[2] - bmp.getWidth() / 2, cam[3] - bmp.getHeight() / 2, bmp);
    }

    //! Шкала: светлая середина — обычно для тебя, точка — эта ночь.
    function scale(dc as Graphics.Dc, cx as Lang.Number, y as Lang.Number, pos as Lang.Number, color as Lang.Number) as Void {
        dc.setColor(inked(inked(TRACK)), Graphics.COLOR_TRANSPARENT);
        dc.fillRoundedRectangle(cx - 78, y - 2, 156, 4, 2);
        dc.setColor(inked(inked(FAINT)), Graphics.COLOR_TRANSPARENT);
        dc.fillRoundedRectangle(cx - 26, y - 2, 52, 4, 2);
        dc.setColor(inked(Graphics.COLOR_BLACK), Graphics.COLOR_TRANSPARENT);
        dc.fillCircle(cx + pos * 78 / 100, y, 8);
        dc.setColor(inked(inked(color)), Graphics.COLOR_TRANSPARENT);
        dc.fillCircle(cx + pos * 78 / 100, y, 5);
    }

    //! Сон за 7 ночей; тонкая линия — 7 часов, минимум для взрослого.
    function drawWeek(dc as Graphics.Dc, cx as Lang.Number, t as Lang.Number, color as Lang.Number) as Void {
        var base = 186;
        var grow = t < REVEAL_MS ? t / (REVEAL_MS * 1.0) : 1.0;
        var line = base - 7 * 13;
        dc.setPenWidth(1);
        dc.setColor(inked(FAINT), Graphics.COLOR_TRANSPARENT);
        dc.drawLine(cx - 112, line, cx + 112, line);
        dc.drawText(cx - 132, line, _fCaption, "7 ч", CENTER);
        var dow = Time.Gregorian.info(Time.now(), Time.FORMAT_SHORT).day_of_week - 1;
        var n = _week.size();
        for (var i = 0; i < n; i++) {
            var x = cx - 102 + i * 34;
            var v = _week[i];
            var last = i == n - 1;
            dc.setColor(inked(last ? color : 0x2C6E99), Graphics.COLOR_TRANSPARENT);
            if (v instanceof Lang.Number && v > 0) {
                var bar = ((v > 600 ? 600 : v) * 13 / 60 * grow).toNumber();
                dc.fillRoundedRectangle(x - 9, base - bar, 18, bar, 4);
            } else {
                dc.setColor(inked(TRACK), Graphics.COLOR_TRANSPARENT);
                dc.fillCircle(x, base - 3, 3);
            }
            dc.setColor(inked(last ? Graphics.COLOR_WHITE : FAINT), Graphics.COLOR_TRANSPARENT);
            dc.drawText(x, base + 16, _fCaption, DAYS[(dow + 7 - (n - 1 - i)) % 7], CENTER);
        }
    }

    //! Точки у правого края: сколько экранов и какой открыт.
    function drawDots(dc as Graphics.Dc, w as Lang.Number) as Void {
        var n = _pages.size();
        for (var i = 0; n > 1 && i < n; i++) {
            var a = (i - (n - 1) / 2.0) * 0.05;
            dc.setColor(inked(i == _page ? Graphics.COLOR_WHITE : 0x3A4A5A), Graphics.COLOR_TRANSPARENT);
            dc.fillCircle(w / 2 + (188 * Math.cos(a)).toNumber(), w / 2 + (188 * Math.sin(a)).toNumber(), i == _page ? 4 : 2);
        }
    }

    function low(name as Lang.String) as Lang.Boolean {
        var p = part(name);
        return p != null && p < 45;
    }

    //! Орган в теле; bright накладывает слой второй раз, и орган вспыхивает.
    function glow(dc as Graphics.Dc, x as Lang.Number, y as Lang.Number, organ, bright as Lang.Boolean) as Void {
        dc.drawBitmap(x, y, organ);
        if (bright) {
            dc.drawBitmap(x, y, organ);
        }
    }

    //! Показатель столбиком: подпись, значение, «обычно N». Цвет только у отклонения от нормы, норма белая.
    function metric(dc as Graphics.Dc, name as Lang.String, title as Lang.String, x as Lang.Number, y as Lang.Number) as Void {
        var d = find(name);
        if (d == null) {
            return;
        }
        var p = part(name);
        var val = d.get("val") instanceof Lang.String ? d.get("val") : p + "%"; // старый сервер шлёт только %
        dc.setColor(inked(MUTED), Graphics.COLOR_TRANSPARENT);
        dc.drawText(x, y - 28, _fCaption, title, CENTER);
        dc.setColor(inked(p == null || (p >= 45 && p < 70) ? Graphics.COLOR_WHITE : pctColor(p)), Graphics.COLOR_TRANSPARENT);
        dc.drawText(x, y, _fValue, val, CENTER);
        if (d.get("norm") instanceof Lang.String) {
            dc.setColor(inked(FAINT), Graphics.COLOR_TRANSPARENT);
            dc.drawText(x, y + 27, _fCaption, d.get("norm"), CENTER);
        }
    }
}
