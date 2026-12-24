"""python tests/test_cloud.py (или pytest). Без сети: секреты подменены, чужой чат не вызывает отправку."""
import os
import sys

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))
import httpx  # noqa: E402
from fastapi.testclient import TestClient  # noqa: E402

from app.config import Settings, get_settings  # noqa: E402
from app.main import app  # noqa: E402

app.dependency_overrides[get_settings] = lambda: Settings(
    _env_file=None, telegram_webhook_secret="wh", cron_secret="cr", telegram_chat_id=111, telegram_bot_token="x",
    jarvis_api_token="tok", daily_csv="no-such-dir/daily.csv")
c = TestClient(app)
UPD = {"update_id": 1, "message": {"chat": {"id": 999}, "text": "/report"}}


def test_webhook_rejects_without_secret():
    assert c.post("/telegram/webhook", json=UPD).status_code == 401
    assert c.post("/telegram/webhook", json=UPD, headers={"X-Telegram-Bot-Api-Secret-Token": "bad"}).status_code == 401


def test_webhook_ignores_foreign_chat():
    r = c.post("/telegram/webhook", json=UPD, headers={"X-Telegram-Bot-Api-Secret-Token": "wh"})
    assert r.status_code == 200


def test_cron_needs_secret():
    assert c.get("/cron/morning").status_code == 401
    assert c.get("/cron/morning", headers={"Authorization": "Bearer bad"}).status_code == 401


def test_watch_report_needs_token():
    assert c.post("/v1/watch-report", json={}).status_code == 401
    assert c.post("/v1/watch-report", json={}, headers={"X-Jarvis-Token": "bad"}).status_code == 401
    assert c.post("/v1/brief", json={}).status_code == 401


class FakeTelegram:
    """Подменяет HTTP к Telegram: закреплён старый статус id 10 со вчерашнего дня, новое сообщение получает id 20."""

    def __init__(self, pinned_date):
        self.calls = []
        self.pinned_date = pinned_date

    def __call__(self, method, **p):  # объект в атрибуте класса не привязывается, self Telegram не придёт
        self.calls.append((method, p))
        result = {"getChat": {"pinned_message": {"message_id": 10, "date": self.pinned_date, "text": "вчерашний план"}},
                  "sendMessage": {"message_id": 20}, "sendAnimation": {"message_id": 20}}.get(method, True)

        class R:
            status_code = 200
            def raise_for_status(self): pass
            def json(self): return {"ok": True, "result": result}
        return R()


def test_watch_report_replaces_pinned_status():
    import time
    import app.telegram_bot as tb
    seen = {}
    fake = FakeTelegram(pinned_date=int(time.time()) - 2 * 86400)
    import app.main as m
    orig_answer, orig_post, orig_refresh = tb.answer, tb.Telegram._post, m.refresh
    tb.answer = lambda cmd, arg, settings, fresh=True, live=None, yesterday=None: \
        seen.update(cmd=cmd, fresh=fresh, live=live, yesterday=yesterday) or "разбор"
    tb.Telegram._post = fake
    m.refresh = lambda settings: seen.update(refreshed=True)
    try:
        r = c.post("/v1/watch-report", json={"heart_rate": 71, "stress": 35, "body_battery": 44, "local_time": "15:40"},
                   headers={"X-Jarvis-Token": "tok"})
    finally:
        tb.answer, tb.Telegram._post, m.refresh = orig_answer, orig_post, orig_refresh
    assert r.status_code == 200, r.text
    j = r.json()
    assert j["lines"] == [""] and j["level"] == 0
    assert j["score"] == 44 and j["norm"] is None and j["parts"] == []  # ночных данных нет: только честный заряд
    assert seen == {"refreshed": True, "cmd": "/now", "fresh": False,  # данные уже свежие, второй раз Garmin не дёргаем
                    "live": {"heart_rate": 71, "stress": 35, "body_battery": 44, "local_time": "15:40"},
                    "yesterday": {"plan": "вчерашний план"}}
    calls = dict((m, p) for m, p in fake.calls)
    assert calls["sendAnimation"]["caption"] == "разбор" and "sendMessage" not in calls
    assert calls["pinChatMessage"]["message_id"] == 20 and calls["pinChatMessage"]["disable_notification"]
    assert calls["deleteMessage"]["message_id"] == 21
    assert calls["deleteMessages"]["message_ids"] == list(range(10, 20))


def test_same_day_status_is_not_yesterday():
    import time
    import app.telegram_bot as tb
    from app.config import get_settings as gs
    seen = {}
    orig_answer, orig_post = tb.answer, tb.Telegram._post
    tb.answer = lambda cmd, arg, settings, fresh=True, live=None, yesterday=None: seen.update(yesterday=yesterday) or "разбор"
    tb.Telegram._post = FakeTelegram(pinned_date=int(time.time()))
    try:
        tb.post_status(tb.Telegram("x"), 111, app.dependency_overrides[gs]())
    finally:
        tb.answer, tb.Telegram._post = orig_answer, orig_post
    assert seen == {"yesterday": None}


def test_watch_report_survives_telegram_down():
    import app.main as m
    import app.telegram_bot as tb
    orig_post, orig_refresh, orig_answer = tb.Telegram._post, m.refresh, tb.answer
    tb.Telegram._post = lambda self, method, **p: (_ for _ in ()).throw(httpx.ConnectError("down"))
    tb.answer = lambda *a, **k: "разбор"
    m.refresh = lambda settings: None
    try:
        r = c.post("/v1/watch-report", json={"body_battery": 30}, headers={"X-Jarvis-Token": "tok"})
    finally:
        tb.Telegram._post, m.refresh, tb.answer = orig_post, orig_refresh, orig_answer
    assert r.status_code == 200 and r.json()["score"] == 30  # экран тела на часах не зависит от Telegram


def test_body_main_number_is_phone_body_battery():
    from app.report import body
    r = {"date": "2026-12-23", "score": 48, "label": "Ночь слабее обычной", "factors": [
        {"metric": "night_stress_avg", "z": -1.6, "value": 23.0, "norm": 14.9},
        {"metric": "sleep_min", "z": 0.13, "value": 520.0, "norm": 452.7},
        {"metric": "night_hr_avg", "z": -3.0, "value": 57.9, "norm": 55.7}, {"metric": "awake_min", "z": 1, "value": 20, "norm": 35}]}
    b = body(r, {"body_battery": 87}, "2026-12-23")
    assert b["score"] == 87 and b["norm"] == 48  # большое число как в телефоне, оценка ночи отдельно
    assert [{k: p[k] for k in ("name", "pct", "val", "norm")} for p in b["parts"]] == [{"name": "Нервы", "pct": 36, "val": "23", "norm": "обычно 15"},
                          {"name": "Сон", "pct": 62, "val": "8.7 ч", "norm": "обычно 7.5"},
                          {"name": "Сердце", "pct": 15, "val": "58", "norm": "обычно 56"}]
    assert body(r, None, "2026-12-23")["score"] is None  # без заряда не подменяем его другой шкалой
    assert body(None, None, "2026-12-23")["label"] == "Нет данных"


def test_yesterday_night_is_never_shown_as_today():
    """23.12: проснулся, ночь ещё не синхронизирована, часы показывали вчерашние 47% как сегодняшние."""
    from app.report import body, build
    r = {"date": "2026-12-22", "score": 47, "label": "Обычный день", "factors": [{"metric": "night_stress_avg", "z": -1.6, "value": 21, "norm": 14}]}
    assert body(r, {"body_battery": 87}, "2026-12-23") == {
        "score": 87, "norm": None, "label": "Ночь не дошла", "parts": [],
        "advice": "открой Connect", "level": 0, "why": [], "week": []}
    rows = [{"date": f"2026-12-{d:02d}", "night_stress_avg": "12"} for d in range(10, 23)]
    assert any(f.startswith("stale_data") for f in build(rows, night="2026-12-23")["flags"])
    assert not any(f.startswith("stale_data") for f in build(rows, night="2026-12-22")["flags"])


def test_details_for_every_organ_fit_the_round_screen():
    from app.report import NOTES, body
    def one(metric, z, value, norm, **extra):
        r = {"date": "2026-12-23", "score": 50, "label": "Обычная ночь", "extra": {"hr_min": 49.0, "week": [400, -1]},
             "factors": [{"metric": metric, "z": z, "value": value, "norm": norm}, *extra.get("more", [])]}
        return body(r, None, "2026-12-23")["parts"][0]
    p = one("night_hr_avg", -1.12, 57.9, 55.7)
    assert (p["pos"], p["info"], p["note"]) == (37, "минимум 49", ["Билось чаще обычного", "без тяжёлых нагрузок"])  # выше обычного = правее
    assert one("night_hr_avg", 1.5, 52, 55)["pos"] == -50
    assert one("sleep_min", -0.2, 390, 400)["note"][0] == "Взрослому нужно от 7 ч"   # своя норма тоже недосып
    awake = {"metric": "awake_min", "z": -1.1, "value": 48.0, "norm": 25}
    p = one("sleep_min", 0.8, 520, 450, more=[awake])
    assert p["info"] == "без сна 48 мин" and p["note"] == ["Сна хватило, но с перерывами"]
    for states in NOTES.values():
        for a, b in states:
            assert len(a) <= 28 and len(b) <= 22


def test_sleep_week_has_gaps_for_missing_nights():
    from app.readiness import enrich, score_day
    rows = enrich([{"date": d, "deep_min": "60", "rem_min": "60", "light_min": "300"} for d in ("2026-12-10", "2026-12-20", "2026-12-23")])
    assert score_day(rows, 2)["extra"]["week"] == [-1, -1, -1, 420, -1, -1, 420]


def _press(age_sec, rival=None):
    """Нажатие на часах, когда закреплённому разбору age_sec секунд; rival — id чужого разбора, вышедшего, пока мы писали."""
    import time
    import app.main as m
    import app.telegram_bot as tb
    fake = FakeTelegram(pinned_date=int(time.time()) - age_sec)
    asked = []

    def post(method, **p):
        res = fake(method, **p)
        if method == "getChat":
            asked.append(1)
            if rival and len(asked) >= 3:
                res.json = lambda: {"ok": True, "result": {"pinned_message": {"message_id": rival, "date": int(time.time())}}}
        return res
    keep = tb.answer, tb.Telegram._post, m.refresh
    tb.answer, tb.Telegram._post, m.refresh = (lambda *a, **k: "разбор"), staticmethod(post), lambda settings: None
    try:
        r = c.post("/v1/watch-report", json={"body_battery": 84}, headers={"X-Jarvis-Token": "tok"})
    finally:
        tb.answer, tb.Telegram._post, m.refresh = keep
    return r.json(), [m for m, _ in fake.calls if m.startswith("send")]


def test_repeated_press_sends_nothing():
    j, sent = _press(60)
    assert j["posted"] is False and sent == [] and j["score"] == 84   # экран часов обновился, чат молчит
    j, sent = _press(31 * 60)
    assert j["posted"] is True and len(sent) == 1


def test_late_night_replaces_empty_report():
    """Утром нажал до синхронизации: разбор «ночь не дошла» не должен закрыть дорогу настоящему."""
    import time
    from datetime import datetime
    import app.telegram_bot as tb
    keep = tb.local_now
    tb.local_now = lambda settings: datetime.now().replace(hour=9, minute=0).astimezone()
    def tg(text):
        msg = {"date": datetime.now().replace(hour=8, minute=50).timestamp(), "caption": text}
        return type("T", (), {"pinned": lambda self, chat: msg})()
    def fresh(text):
        return type("T", (), {"pinned": lambda self, chat: {"date": time.time() - 60, "caption": text}})()
    s = Settings(_env_file=None)
    try:
        assert tb.posted_today(tg("✅ Обычная ночь"), s) and not tb.posted_today(tg("✅ Ночь не дошла: открой Connect"), s)
        assert tb.just_posted(fresh("Ночь не дошла"), s) and not tb.just_posted(fresh("Ночь не дошла"), s, has_night=True)
        assert tb.just_posted(fresh("Обычная ночь"), s, has_night=True)
    finally:
        tb.local_now = keep


def test_plan_without_ai():
    from app.report import plain_plan
    rep = {"schedule": {"last_big_coffee_by": "13:55", "last_small_coffee_by": "17:55", "bed_today": "23:55"},
           "signal": {"level": 1}, "flags": ["3 дня стресс выше нормы: усталость", "stale_data: x"]}
    t = plain_plan(rep)
    assert "Отбой в 23:55" in t and "Прогулка" in t and "⚠️ 3 дня" in t and "stale_data" not in t
    assert plain_plan({"schedule": None, "signal": None, "flags": []}) == ""


def test_card_figure_is_not_stretched():
    from PIL import Image
    from app.card import ASSETS, FIG_H
    for n in ("body_good", "body_dim", "heart_low", "brain_ok"):
        assert Image.open(os.path.join(ASSETS, n + ".png")).height == FIG_H


def test_two_parallel_presses_send_one_message():
    assert _press(3600, rival=15)[1] == []


def test_expected_night_switches_in_the_morning():
    from datetime import datetime
    from app.daily import expected_night
    assert expected_night(datetime(2026, 12, 23, 1, 30)) == "2026-12-22"  # ещё не ложился: последняя ночь вчерашняя
    assert expected_night(datetime(2026, 12, 23, 5, 0)) == "2026-12-23"


def test_watch_report_rejects_garbage_values():
    assert c.post("/v1/watch-report", json={"heart_rate": 999}, headers={"X-Jarvis-Token": "tok"}).status_code == 422


def test_live_prompt_asks_for_blocks():
    from app.report import LIVE_TASK, prompt
    p = prompt({"date": "2026-12-12", "live_now": {"stress": 35}})
    assert LIVE_TASK.splitlines()[0] in p and '"stress": 35' in p


def test_alert_sends_short_warning():
    import app.main as m
    seen, sent = {}, []
    orig_answer, orig_send = m.answer, m.Telegram.send
    m.answer = lambda cmd, arg, settings, live=None: seen.update(cmd=cmd, arg=arg, live=live) or "сигнал"
    m.Telegram.send = lambda self, chat_id, text: sent.append((chat_id, text))
    try:
        assert c.post("/v1/alert", json={"trigger": "stress"}).status_code == 401
        assert c.post("/v1/alert", json={"trigger": "boom"}, headers={"X-Jarvis-Token": "tok"}).status_code == 422
        r = c.post("/v1/alert", json={"trigger": "stress", "stress_avg_30m": 68, "local_time": "14:10"},
                   headers={"X-Jarvis-Token": "tok"})
    finally:
        m.answer, m.Telegram.send = orig_answer, orig_send
    assert r.status_code == 200
    assert seen == {"cmd": "/alert", "arg": "stress", "live": {"stress_avg_30m": 68, "local_time": "14:10"}}
    assert sent == [(111, "сигнал")]


def test_findings_catch_jump_and_streak():
    from app.report import findings, live_public
    base = {"night_stress_avg": "12", "night_hr_avg": "55", "rhr": "52", "day_stress_avg": "40"}
    rows = [dict(base, date=f"2026-11-{d:02d}") for d in range(1, 11)]
    rows[-3]["night_stress_avg"], rows[-2]["night_stress_avg"], rows[-1]["night_stress_avg"] = "16", "17", "24"
    f = " | ".join(findings(rows, live_public({"stress_avg_30m": 62})))
    assert "ночной стресс: 24 при норме" in f and "скачок за сутки: ночной стресс 17 → 24" in f
    assert "3 дн. подряд ночной стресс хуже нормы" in f
    assert "стресс за 30 мин 62" in f and "ночной пульс" not in f


def test_glitch_goes_to_flags_not_findings():
    from app.report import build
    rows = [{"date": f"2026-11-{d:02d}", "rhr": "52", "night_stress_avg": "12"} for d in range(1, 11)]
    rows[-1]["rhr"] = "87"
    rep = build(rows, today_date=None)
    assert any(x.startswith("suspect_data: пульс покоя за ночь 87") for x in rep["flags"])
    assert not any("пульс покоя" in x for x in rep["findings"])
    m = rep["metrics"]["resting_hr_night"]
    assert m["value"] == 87 and m["n"] == 9 and m["norm_mean"] == 52


def test_live_names_are_unambiguous():
    from app.report import live_public
    assert live_public({"heart_rate": 72, "resting_hr": 87, "body_battery": 30}) == {"hr_now": 72, "bb_now": 30}


def test_unfinished_day_is_not_compared():
    from app.daily import current_day
    full = {"date": "2026-12-12", "night_stress_avg": "21", "day_stress_high_min": "355"}
    just_started = {"date": "2026-12-13", "night_stress_avg": "", "day_stress_high_min": "0"}
    assert current_day([full, just_started]) == [full]
    # синк оборвался посреди дня: строка навсегда недосчитана, хоть дата уже старая («минуты стресса 0» в разборе)
    after_night = {"date": "2026-12-13", "night_stress_avg": "15", "day_stress_high_min": "0", "steps": "300"}
    last = current_day([full, after_night])[-1]
    assert last["night_stress_avg"] == "15" and last["day_stress_high_min"] == "" and last["steps"] == ""
    assert current_day([full, after_night])[0] == full


def test_humanize_replaces_service_names():
    from app.report import humanize
    assert humanize("awake_min 33, resting_hr_night 52, hr_now 78, foo_bar 1") == \
        "без сна в кровати 33, пульс покоя за ночь 52, пульс сейчас 78, foo_bar 1"


def test_send_converts_br_and_falls_back_to_plain():
    import httpx
    from app.telegram_bot import Telegram
    calls = []

    class R:
        def __init__(self, code): self.status_code = code
        def raise_for_status(self): pass
        def json(self): return {"result": {"message_id": 5}}
    orig = httpx.post
    httpx.post = lambda url, json, timeout: calls.append(json) or R(400 if "parse_mode" in json else 200)
    try:
        assert Telegram("x").send(1, "<b>Итог</b><br>ок") == [5]
    finally:
        httpx.post = orig
    assert calls[0]["text"] == "<b>Итог</b>\nок" and calls[1]["text"] == "Итог\nок"


def _series(sleep_h=8.0, awake_min=60, n=140):
    """14 ч по 6 минут: вечер, ночь, подъём awake_min назад."""
    up = awake_min // 6
    night = int(sleep_h * 10)
    eve = n - night - up
    return [78] * eve + [56, 55, 57, 56] * (night // 4) + [80] * (n - eve - night // 4 * 4), \
           [45] * eve + [15, 17, 16, 16] * (night // 4) + [40] * (n - eve - night // 4 * 4)


def test_night_is_found_in_watch_series():
    from datetime import datetime
    from app.night import from_watch
    now = datetime(2026, 12, 23, 9, 30)
    got = from_watch(*_series(), now)
    assert got["awake"] and got["row"]["date"] == "2026-12-23"
    assert abs(got["row"]["night_hr_avg"] - 56) < 1 and abs(got["row"]["night_stress_avg"] - 16) < 1.5
    assert not from_watch(*_series(awake_min=0), now)["awake"]            # ещё спит
    assert from_watch(*_series(sleep_h=1.6), now) is None                 # задремал, не ночь
    assert from_watch(*_series(), datetime(2026, 12, 23, 1, 0)) is None   # сон кончился вчера вечером
    assert from_watch([-1] * 140, [-1] * 140, now) is None and from_watch(None, None, now) is None  # часы сняты


def _post_night(posted, awake=True):
    import app.main as m
    from datetime import datetime
    seen = []
    keep = m.posted_today, m._night_job, m.local_now
    m.posted_today = lambda tg, settings: posted
    m._night_job = lambda settings, live, night: seen.append((live, night["row"]["date"]))
    m.local_now = lambda settings: datetime(2026, 12, 23, 9, 30)
    hr, stress = _series(awake_min=60 if awake else 0)
    try:
        r = c.post("/v1/night", json={"body_battery": 87, "hr_series": hr, "stress_series": stress},
                   headers={"X-Jarvis-Token": "tok"})
    finally:
        m.posted_today, m._night_job, m.local_now = keep
    return r.json(), seen


def test_night_comes_by_itself_once():
    assert c.post("/v1/night", json={}).status_code == 401
    assert _post_night(False) == ({"ok": True, "sent": True}, [({"body_battery": 87}, "2026-12-23")])
    assert _post_night(True) == ({"ok": True, "sent": True}, [])          # ответ часам потерялся, повтор не дублирует
    assert _post_night(False, awake=False) == ({"ok": True, "sent": False}, [])


def test_watch_night_fills_gap_but_never_overwrites_cloud():
    import tempfile
    from app.daily import load_rows, merge_into
    from app.main import _add_night
    with tempfile.TemporaryDirectory() as d:
        s = Settings(_env_file=None, daily_csv=os.path.join(d, "daily.csv"))
        merge_into(s.daily_csv, [{"date": "2026-12-22", "night_stress_avg": 21}])
        for day in ("2026-12-22", "2026-12-23"):
            _add_night(s, {"row": {"date": day, "night_stress_avg": 99, "night_hr_avg": 56}})
        assert [r["night_stress_avg"] for r in load_rows(s.daily_csv)] == ["21", "99"]


def test_posted_today_starts_a_new_day_at_five():
    from datetime import datetime
    import app.telegram_bot as tb
    keep = tb.local_now
    tb.local_now = lambda settings: datetime(2026, 12, 23, 9, 0).astimezone()
    try:
        def at(day, h):
            tg = type("T", (), {"pinned": lambda self, chat: {"date": datetime(2026, 12, day, h).timestamp()}})()
            return tb.posted_today(tg, Settings(_env_file=None))
        assert at(23, 8) and not at(23, 1) and not at(22, 10)  # нажал в час ночи: утренний разбор всё равно придёт
    finally:
        tb.local_now = keep


def test_card_goes_with_caption_and_falls_back_to_text():
    from app.telegram_bot import Telegram
    fake = FakeTelegram(0)
    orig = Telegram._post
    Telegram._post = fake
    try:
        assert Telegram("x").send_card(1, b"gif", "я" * 1001) is None and fake.calls == []  # лимит подписи Telegram
        Telegram("x").replace_status(1, "я" * 1001, 10, b"gif")
    finally:
        Telegram._post = orig
    assert fake.calls[0][0] == "sendMessage"


def test_card_renders_with_and_without_night():
    from app.card import render
    part = {"name": "Сердце", "pct": 43, "val": "58", "norm": "обычно 56"}
    for v in ({"score": 87, "label": "Обычная ночь", "date": "23.12", "parts": [part]},
              {"score": None, "label": "Нет данных", "date": "23.12", "parts": []}):
        assert render(v)[:3] == b"GIF"


def test_signals_table():
    from app.signals import signal
    S, H, R, L, A = "night_stress_avg", "night_hr_avg", "night_resp_avg", "sleep_min", "awake_min"
    cases = [  # отклонения в SD, минуты сна -> уровень и заголовок
        ({S: -0.4, H: -0.6}, 450, 0, "Обычная ночь"),
        ({S: -1.2, H: 0.1}, 450, 0, "Обычная ночь"),             # один слабый признак — шум
        ({S: 0, H: -1.6}, 450, 1, "Пульс выше обычного"),        # один явный — наблюдай
        ({S: -1.88, H: -1.12, A: -1.1}, 520, 1, "Отдых неполный"),  # пример
        ({S: -1.2, H: -2.85}, 499, 2, "Тело не отдохнуло"),      # пример
        ({S: -0.36, H: -1.07, L: -2.74}, 320, 2, "Недосып: 5.3 ч"),  # пример
        ({S: 0.5, H: 0.5}, 300, 1, "Недосып: 5.0 ч"),            # своя норма тоже 5 ч: всё равно недосып
        ({S: -0.5, H: -1.1, R: -2.0}, 450, 2, "Возможна простуда"),
    ]
    for zs, sleep, level, title in cases:
        zs = {L: 0.0, **zs}
        got = signal({"score": 60, "label": "Обычная ночь", "factors": [
            {"metric": m, "z": z, "value": sleep if m == L else 1} for m, z in zs.items()]})
        assert (got["level"], got["title"]) == (level, title), (zs, got)
        assert len(got["title"]) <= 21 and len(got["advice"]) <= 17  # помещается в круг часов
    assert signal(None) is None and signal({"score": None}) is None


def test_schedule_handles_midnight():
    from app.report import schedule
    rows = [{"sleep_start": t} for t in ("01:24", "00:47", "02:18", "00:53", "23:47")]
    s = schedule(rows)
    assert s["usual_sleep_time"] == "00:55" and s["last_sleep_time"] == "23:45"
    assert s["bed_today"] == "23:55" and s["last_big_coffee_by"] == "13:55"  # не позже обычного и не рывком
    assert schedule([{"sleep_start": ""}, {"sleep_start": "00:10"}]) is None


def test_head_shows_number_for_awake_time():
    from app.report import head
    v = {"level": 1, "label": "Отдых неполный", "advice": "", "why": ["время без сна"], "score": 84, "parts": [],
         "preliminary": False, "awake": {"z": -1.1, "value": 48.0, "norm": 25.2}}
    assert "Без сна ночью <b>48 мин</b>, обычно 25" in head(v)
    assert "Без сна" not in head({**v, "awake": {"z": 0.2, "value": 20, "norm": 25}}).split("⚡")[1]


def test_alarm_line_needs_a_real_flag():
    from app.report import drop_false_alarm
    text = "план\n\n🚨 к врачу"
    assert drop_false_alarm(text, ["3 дня стресс выше нормы"]) == "план"
    assert drop_false_alarm(text, ["возможно, начинается простуда"]) == text


def test_medical_guardrails():
    from app.report import SYSTEM, findings
    assert "112" in SYSTEM and "как врач на приёме" not in SYSTEM
    rows = [{"date": f"2026-12-{d:02d}", "deep_min": "80", "rem_min": "90", "light_min": "190"} for d in range(1, 12)]
    rows[-1]["deep_min"] = "20"
    out = " | ".join(findings(rows))
    assert "глубокий сон" not in out             # одна ночь фаз — не находка
    assert "взрослому нужно от 7 ч" in out       # 6 ч каждый день: своя «норма» сама недосып


if __name__ == "__main__":
    for name, fn in list(globals().items()):
        if name.startswith("test_"):
            fn()
            print("ok", name)
