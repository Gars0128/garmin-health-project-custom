"""Анимация для Telegram: скан тела в стиле HUD. Числа только из посчитанных данных, модель сюда ничего не пишет."""
from __future__ import annotations

import io
import os
from functools import lru_cache

from PIL import Image, ImageChops, ImageDraw, ImageFont

ASSETS = os.path.join(os.path.dirname(os.path.abspath(__file__)), "assets")
W = 640
CX, CY = 320, 322
SCAN, HOLD = 22, 30  # кадры: луч сверху вниз, потом пульс
FRAME_MS = 70
FIG_H = 372
BG = (4, 8, 13)
WHITE = (240, 246, 250)
MUTED = (138, 155, 171)
FAINT = (95, 112, 128)
TRACK = (18, 30, 42)
CYAN = (74, 178, 236)
TONES = {"good": (72, 214, 150), "ok": (74, 178, 236), "low": (255, 132, 92)}
CELLS = {"Нервы": ("Стресс", 128, 246), "Сердце": ("Пульс", 512, 246), "Дыхание": ("Дыхание", 128, 408), "Сон": ("Сон", 512, 408)}


@lru_cache
def _font(size: int, weight: int = 500) -> ImageFont.FreeTypeFont:
    f = ImageFont.truetype(os.path.join(ASSETS, "Inter.ttf"), size)
    f.set_variation_by_axes([min(32, max(14, size)), weight])
    return f


@lru_cache
def _img(name: str) -> Image.Image:
    im = Image.open(os.path.join(ASSETS, name + ".png")).convert("RGBA")
    return im.convert("RGBa").resize((round(im.width * FIG_H / im.height), FIG_H), Image.LANCZOS).convert("RGBA")


def tone(pct: int | None) -> str:
    return "low" if pct is None or pct < 45 else "good" if pct >= 70 else "ok"


def _mix(color, k: float):
    return tuple(int(b + (c - b) * max(0.0, min(1.0, k))) for b, c in zip(BG, color))


def _arc(size: int, r: float, a: float, b: float, color, width: float) -> Image.Image:
    """Дуга со сглаживанием: Pillow рисует дуги ступеньками, поэтому считаем втрое крупнее."""
    k = 3
    im = Image.new("L", (size * k, size * k), 0)
    c = size * k / 2
    ImageDraw.Draw(im).arc((c - r * k, c - r * k, c + r * k, c + r * k), a, b, fill=255, width=round(width * k))
    out = Image.new("RGBA", (size, size), (*color, 0))
    out.putalpha(im.resize((size, size), Image.LANCZOS))
    return out


def _ring(im: Image.Image, r: float, a: float, b: float, color, width: float) -> None:
    lay = _arc(W, r, a, b, color, width)
    im.paste(lay, (0, 0), lay)


def _figure(im: Image.Image, view: dict, k: float, beat: bool) -> None:
    parts = {p["name"]: p["pct"] for p in view["parts"]}
    dim, fill = _img("body_dim"), _img("body_" + tone(view["score"]))
    w, h = dim.size
    x, top, reveal = CX - w // 2, CY - h // 2, int(h * k)
    fig = dim.copy()
    level = h - h * (view["score"] or 0) // 100
    if reveal > level:
        fig.paste(fill.crop((0, level, w, reveal)), (0, level))
    for name, layer in (("Нервы", "brain"), ("Сердце", "heart")):
        if name in parts and reveal > 0:
            crop = _img(f"{layer}_{tone(parts[name])}").crop((0, 0, w, reveal))
            for _ in range(2 if beat and layer == "heart" else 1):
                fig.paste(crop, (0, 0), crop)
    # фигура лежит на чёрном: светлее из двух, чтобы вокруг тела не было прямоугольника
    box = (x, top, x + w, top + h)
    im.paste(ImageChops.lighter(im.crop(box), fig.convert("RGB")), box)


def _metric(d: ImageDraw.ImageDraw, part: dict, k: float) -> None:
    title, x, y = CELLS[part["name"]]
    color = WHITE if 45 <= part["pct"] < 70 else TONES[tone(part["pct"])]
    d.text((x, y - 40), title, font=_font(22, 500), fill=_mix(MUTED, k), anchor="mm")
    d.text((x, y), part["val"], font=_font(40, 600), fill=_mix(color, k), anchor="mm")
    d.text((x, y + 36), part["norm"], font=_font(20, 500), fill=_mix(FAINT, k), anchor="mm")


def _frame(view: dict, n: int) -> Image.Image:
    im = Image.new("RGB", (W, W), BG)
    k = min(1.0, n / SCAN)
    ease = 1 - (1 - k) ** 2
    score, color, turn = view["score"], TONES[tone(view["score"])], 360 * n / (SCAN + HOLD)
    _ring(im, 304, 0, 360, TRACK, 5)
    if score and ease > 0:
        _ring(im, 304, -90, -90 + 3.6 * score * ease, color, 5)
    for i in range(3):  # за цикл ровно оборот: шва в повторе не видно
        _ring(im, 288, turn + i * 120, turn + i * 120 + 46, _mix(CYAN, 0.30), 2)
    _figure(im, view, k, beat=n >= SCAN and (n - SCAN) % 10 < 2)
    d = ImageDraw.Draw(im)
    top = CY - FIG_H // 2
    if n < SCAN:
        y = top + int(FIG_H * k)
        for i, a in enumerate((1.0, 0.45, 0.2)):
            d.line((CX - 104, y - i * 3, CX + 104, y - i * 3), fill=_mix(CYAN, a), width=2)
    for p in view["parts"]:
        seen = (top + FIG_H * k - CELLS[p["name"]][2]) / 60
        if seen > 0:
            _metric(d, p, seen)
    d.text((CX, 92), "--" if score is None else f"{round(score * ease)}%", font=_font(58, 600), fill=WHITE, anchor="mm")
    done = n >= SCAN
    d.text((CX, 540), view["label"] if done else "анализирую", font=_font(26, 500), fill=WHITE if done else MUTED, anchor="mm")
    tint = (MUTED, TONES["ok"], TONES["low"])[view.get("level", 0)]
    d.text((CX, 573), (view.get("advice") if done else "") or view["date"], font=_font(21, 500), fill=tint if done else FAINT, anchor="mm")
    return im


def render(view: dict) -> bytes:
    """view: score, label, date, parts [{name, pct, val, norm}] -> GIF."""
    frames = [_frame(view, n) for n in range(SCAN + HOLD)]
    palette = frames[-1].quantize(128)
    small = [f.quantize(palette=palette, dither=Image.Dither.NONE) for f in frames]
    out = io.BytesIO()
    small[0].save(out, "GIF", save_all=True, append_images=small[1:], duration=FRAME_MS, loop=0, optimize=False)
    return out.getvalue()
