"""Растровые шрифты Inter для Venu 2: векторных шрифтов на этих часах нет, а системные слишком крупные.
Запуск: python tools/make_fonts.py -> resources/fonts/*"""
import os
from PIL import Image, ImageDraw, ImageFont

HERE = os.path.dirname(os.path.abspath(__file__))
OUT = os.path.join(HERE, "..", "resources", "fonts")
LETTERS = "".join(chr(c) for c in range(0x410, 0x450)) + "Ёё"
TEXT = " .,:%+-/()0123456789" + LETTERS + "".join(chr(c) for c in (*range(65, 91), *range(97, 123))) + "·…"
FONTS = {"caption": (19, 500, TEXT), "label": (20, 500, TEXT), "value": (31, 600, " .,-%0123456789ч"), "hero": (42, 600, " -%0123456789")}


def build(name, size, weight, chars):
    f = ImageFont.truetype(os.path.join(HERE, "Inter.ttf"), size)
    f.set_variation_by_axes([min(32, max(14, size)), weight])
    up, down = f.getmetrics()
    line = up + down
    im = Image.new("L", (512, 512), 0)
    d = ImageDraw.Draw(im)
    x = y = 1
    rows = []
    for ch in chars:
        l, t, rr, b = d.textbbox((0, 0), ch, font=f)
        w, h = max(1, rr - l), max(1, b - t)
        if x + w + 2 > 512:
            x, y = 1, y + line + 2
        d.text((x - l, y - t), ch, font=f, fill=255)
        rows.append(f"char id={ord(ch)} x={x} y={y} width={w} height={h} xoffset={l} yoffset={t} "
                    f"xadvance={round(f.getlength(ch))} page=0 chnl=15")
        x += w + 2
    im = im.crop((0, 0, 512, y + line + 2))
    im.save(os.path.join(OUT, name + ".png"))
    with open(os.path.join(OUT, name + ".fnt"), "w", encoding="utf-8", newline="\n") as fh:
        fh.write(f'info face="Inter" size={size} bold=0 italic=0 charset="" unicode=1 stretchH=100 smooth=1 aa=1 padding=0,0,0,0 spacing=1,1\n'
                 f"common lineHeight={line} base={up} scaleW=512 scaleH={im.height} pages=1 packed=0\n"
                 f'page id=0 file="{name}.png"\nchars count={len(rows)}\n' + "\n".join(rows) + "\n")


for n, spec in FONTS.items():
    build(n, *spec)
with open(os.path.join(OUT, "fonts.xml"), "w", encoding="utf-8", newline="\n") as fh:
    fh.write("<fonts>\n" + "".join(f'    <font id="{n}" filename="{n}.fnt" antialias="true" />\n' for n in FONTS) + "</fonts>\n")
