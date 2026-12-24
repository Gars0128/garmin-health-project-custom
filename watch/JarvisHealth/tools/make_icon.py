"""Иконка 70x70 для Venu 2: обод заряда и линия пульса, вокруг прозрачно. Запуск: python tools/make_icon.py"""
import os
from PIL import Image, ImageDraw, ImageFilter

K, N = 8, 70
S = K * N
OUT = os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "resources", "drawables", "launcher_icon.png")
im = Image.new("RGBA", (S, S), (0, 0, 0, 0))
d = ImageDraw.Draw(im)
d.ellipse((0, 0, S - 1, S - 1), fill=(9, 20, 31, 255))
a, b, w, m = (74, 178, 236), (72, 214, 150), 5 * K, 7 * K
d.arc((m, m, S - m, S - m), 0, 360, fill=(26, 44, 60, 255), width=w)
for i in range(300):
    t = i / 299
    d.arc((m, m, S - m, S - m), -90 + i, -88 + i, fill=tuple(int(x + (y - x) * t) for x, y in zip(a, b)) + (255,), width=w)
line = [(x * K, y * K) for x, y in ((18, 36), (26, 36), (30, 28), (36, 46), (41, 33), (44, 36), (52, 36))]
glow = Image.new("RGBA", (S, S), (0, 0, 0, 0))
ImageDraw.Draw(glow).line(line, fill=(72, 214, 150, 150), width=6 * K, joint="curve")
im.alpha_composite(glow.filter(ImageFilter.GaussianBlur(3 * K)))
d.line(line, fill=(255, 255, 255, 255), width=int(3.2 * K), joint="curve")
for x, y in (line[0], line[-1]):
    d.ellipse((x - 1.6 * K, y - 1.6 * K, x + 1.6 * K, y + 1.6 * K), fill=(255, 255, 255, 255))
im.resize((N, N), Image.LANCZOS).save(OUT)
