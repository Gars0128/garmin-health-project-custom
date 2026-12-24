"""Фигура для часов и карточки Telegram: одно тело-голограмма, органы внутри него в правильных пропорциях.
Источники: tools/body_source.png и органы из tools/organs.py. Запуск: python tools/make_body.py"""
import os
import numpy as np
from PIL import Image, ImageDraw, ImageFilter

import organs

HERE = os.path.dirname(os.path.abspath(__file__))
OUT = os.path.join(HERE, "..", "resources", "drawables")
CARD = os.path.join(HERE, "..", "..", "..", "backend", "app", "assets")
BOX = (318, 104, 706, 924)
HEIGHT = 268
CARD_H = 372  # FIG_H в backend/app/card.py: карточка рисует фигуру без растягивания
STATES = {"good": (72, 214, 150), "ok": (74, 178, 236), "low": (255, 132, 92)}
IDLE = (92, 116, 140)
HEART_AT, HEART_H = (528, 312), 74  # центр и высота сердца в координатах источника: около 45% ширины грудной клетки
BRAIN_AT, BRAIN_H = (512, 148), 58


def blur(mask, r):
    im = mask if isinstance(mask, Image.Image) else Image.fromarray((np.clip(mask, 0, 1) * 255).astype(np.uint8))
    return np.asarray(im.filter(ImageFilter.GaussianBlur(r))).astype(float) / 255


def grow(mask, n):
    return np.asarray(Image.fromarray(mask.astype(np.uint8) * 255).filter(ImageFilter.MaxFilter(n))) > 0


a = np.asarray(Image.open(os.path.join(HERE, "body_source.png")).convert("RGB").crop(BOX)).astype(float)
r, g, b = a[..., 0], a[..., 1], a[..., 2]
yy, xx = np.mgrid[0:a.shape[0], 0:a.shape[1]]
xx, yy = xx + BOX[0], yy + BOX[1]

for x0, x1, y0, y1 in ((546, 592, 728, 746), (448, 468, 700, 718), (462, 480, 226, 244), (560, 580, 408, 424)):  # следы выносок
    for c in (r, g, b):
        part = c[y0 - BOX[1]:y1 - BOX[1], x0 - BOX[0]:x1 - BOX[0]]
        top, bot = part[0].copy(), part[-1].copy()
        k = np.linspace(0, 1, part.shape[0])[:, None]
        part[:] = top * (1 - k) + bot * k

raw = Image.fromarray(((b > 78) | (r > 110)).astype(np.uint8) * 255)
flood = raw.filter(ImageFilter.MinFilter(5)).filter(ImageFilter.MaxFilter(5))  # выноски источника тоньше 5 px
for seed in ((512, 300), (465, 800), (555, 800)):
    ImageDraw.floodfill(flood, (seed[0] - BOX[0], seed[1] - BOX[1]), 128)
body = np.array(flood) == 128
for y in range(205 - BOX[1], 262 - BOX[1]):  # у левого плеча след стрелки: берём контур правого
    for x in range(400, 512):
        body[y, x - BOX[0]] = body[y, 1024 - x - BOX[0]]

pink = (r > b + 25) & (r > 120)
brain = pink & (yy < 172)
stem = grow(pink & (yy >= 165) & (yy < 262), 5)
gut = pink & (yy >= 335)
ribs = (r > 125) & (g > 160) & (b > 170) & (yy > 250) & (yy < 395) & (xx > 425) & (xx < 600)
lum = a @ np.array([0.3, 0.59, 0.11])


def norm(lo, hi):
    return np.clip((lum - lo) / (hi - lo), 0, 1)


# рельеф тела: мягкий объём от краёв к центру, кости светлее, кишечник едва заметен, рёбра тонкие и чёткие
soft = blur(body.astype(float), 9)
rim = np.clip(1 - (soft - 0.5) * 2.1, 0, 1) * body
bone = norm(88, 140) * ~(grow(pink, 5) | grow(ribs, 3))
relief = 0.30 + 0.42 * rim + 0.26 * bone
relief = np.where(grow(brain, 9) | stem, 0.30 + 0.42 * rim, relief)
relief = np.where(gut, 0.24 + 0.16 * norm(80, 200), relief)
rib_a = blur(ribs.astype(float), 0.7)
relief = relief * (1 - rib_a) + 0.80 * rib_a
alpha = blur(body.astype(float), 1.0)

W = round(a.shape[1] * HEIGHT / a.shape[0])


def save(im, name):
    for folder, h in ((OUT, HEIGHT), (CARD, CARD_H)):
        small = im.resize((round(im.width * h / im.height), h), Image.LANCZOS)
        (small.convert("RGBA") if im.mode == "RGBa" else small).save(os.path.join(folder, name + ".png"))


def paint(color, k):
    rgb = relief[..., None] * np.array(color, float) * k
    return Image.fromarray(np.clip(rgb * alpha[..., None], 0, 255).astype(np.uint8), "RGB")


def layer(rgb, al):
    full = np.dstack([np.clip(rgb, 0, 255), np.clip(al, 0, 1) * 255]).astype(np.uint8)
    return Image.fromarray(full, "RGBA").convert("RGBa")


def placed(im, mask, at, height):
    """Рисунок нужного размера на холсте тела: яркость 0..1 и маска."""
    size = (round(im.width * height / im.height), height)
    x, y = at[0] - BOX[0] - size[0] // 2, at[1] - BOX[1] - size[1] // 2
    lay, al = Image.new("L", a.shape[1::-1], 0), Image.new("L", a.shape[1::-1], 0)
    lay.paste(im.convert("L").resize(size, Image.LANCZOS), (x, y))
    al.paste(mask.resize(size, Image.LANCZOS), (x, y))
    return np.asarray(lay).astype(float) / 255, np.asarray(al).astype(float) / 255


def small(name, at, height):
    lum_o, mask = organs.flat(name)
    return placed(*(Image.fromarray((f * 255).astype(np.uint8)) for f in (lum_o, mask)), at, height)


(heart_l, heart_a), (brain_l, brain_a) = small("heart", HEART_AT, HEART_H), small("brain", BRAIN_AT, BRAIN_H)
under_ribs = 1 - 0.62 * rib_a  # сердце лежит под рёбрами: ребро перекрывает его, но оно просвечивает
for state, color in {**STATES, "dim": IDLE}.items():
    save(paint(color, 0.90 if state != "dim" else 0.58), "body_" + state)
for state, color in STATES.items():
    c = np.array(color, float)
    glow = blur(heart_a, 7) * 0.55 * (1 - heart_a)
    k = 0.35 + 0.95 * heart_l
    save(layer(k[..., None] * (c * 0.85 + 38), np.maximum(heart_a * 0.95, glow) * under_ribs * alpha), "heart_" + state)
    k = 0.25 + 1.0 * brain_l
    save(layer(k[..., None] * (c * 0.85 + 30), brain_a * 0.85), "brain_" + state)

names = [f"body_{s}" for s in (*STATES, "dim")] + [f"{o}_{s}" for o in ("heart", "brain") for s in STATES]
with open(os.path.join(OUT, "drawables.xml"), "w", encoding="utf-8", newline="\n") as fh:
    fh.write('<drawables>\n    <bitmap id="LauncherIcon" filename="launcher_icon.png" />\n')
    for n in names:
        fh.write(f'    <bitmap id="{n}" filename="{n}.png" packingFormat="png" dithering="none" />\n')
    fh.write("</drawables>\n")
print(W, HEIGHT)
