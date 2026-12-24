"""Органы крупным планом: вырезаем фон, свечение красим по состоянию, рендерим готовые кадры движения.
Кадры считаются из исходника в полном размере и уменьшаются один раз: на часах ничего не растягивается, поэтому нет мыла и дрожания.
heart_neon.png и brain_neon.png — с Pinterest (для личного использования), lungs_source.png — NIH BioArt 231, общественное достояние.
Запуск: python tools/organs.py"""
import os
import numpy as np
from PIL import Image, ImageDraw, ImageFilter

HERE = os.path.dirname(os.path.abspath(__file__))
OUT = os.path.join(HERE, "..", "resources", "drawables")
STATES = {"good": (60, 226, 150), "ok": (62, 176, 255), "low": (255, 112, 52)}
STEEL = np.array((96, 146, 184), float) / 255
FRAMES = {"brain": 12, "heart": 8, "lungs": 12}
SIZE = {"brain": 200, "heart": 212, "lungs": 208}  # высота на экране
FADES = 4  # ступени проявления органа в полёте, последняя — полный размер без прозрачности
PAD = 0.05  # поля под свечение и вдох

HEART = [(102, 92), (118, 88), (122, 73), (165, 90), (203, 116), (212, 122), (212, 58), (228, 48), (250, 36), (285, 60), (305, 100), (315, 146), (358, 151),
         (395, 95), (445, 58), (482, 92), (455, 118), (425, 145), (408, 190), (428, 212), (480, 207), (497, 235), (525, 231), (540, 260),
         (540, 290), (518, 293), (518, 302), (551, 305), (551, 362), (518, 366), (528, 400), (533, 450), (525, 495), (527, 560), (510, 630),
         (475, 705), (430, 775), (380, 840), (340, 870), (300, 884), (260, 872), (215, 838), (165, 775), (110, 700), (70, 620), (48, 540),
         (43, 480), (50, 400), (75, 330), (110, 285), (150, 257), (170, 262), (172, 235), (195, 200), (185, 160), (160, 137), (135, 130), (102, 128)]
BRAIN = [(480, 95), (500, 60), (540, 32), (600, 40), (680, 75), (750, 110), (810, 165), (860, 235), (890, 300), (912, 380), (930, 460),
         (934, 520), (915, 590), (890, 640), (862, 710), (838, 790), (800, 850), (740, 890), (690, 930), (640, 970), (590, 988), (540, 975),
         (505, 930), (485, 885), (470, 885), (450, 930), (410, 985), (370, 988), (310, 965), (250, 920), (190, 870), (140, 800), (105, 710),
         (88, 650), (60, 590), (35, 520), (32, 460), (50, 370), (70, 290), (110, 220), (160, 150), (220, 95), (300, 60), (380, 32), (430, 30), (465, 60)]


def blur(m, r):
    """Гаусс через Фурье: Pillow размывает только 8-битные картинки, а в тенях это даёт полосы."""
    p = int(3 * r) + 1
    f = np.pad(np.asarray(m, float), p)
    h, w = f.shape
    g = np.exp(-2 * (np.pi * r) ** 2 * (np.fft.fftfreq(h)[:, None] ** 2 + np.fft.rfftfreq(w)[None] ** 2))
    return np.fft.irfft2(np.fft.rfft2(f) * g, s=(h, w))[p:-p, p:-p]


def pad(arr, p):
    return np.pad(arr, ((p, p), (p, p)) + ((0, 0),) * (arr.ndim - 2))


def cutout(name, box, poly, feather):
    im = Image.open(os.path.join(HERE, name)).convert("RGB").crop(box)
    m = Image.new("L", (im.width * 2, im.height * 2), 0)
    ImageDraw.Draw(m).polygon([(x * 2, y * 2) for x, y in poly], fill=255)
    m = m.filter(ImageFilter.GaussianBlur(9)).point(lambda v: 255 if v > 127 else 0).resize(im.size, Image.LANCZOS)  # углы ломаной скруглены
    return np.asarray(im).astype(float) / 255, np.clip(blur(np.asarray(m) / 255, feather), 0, 1)


def heart():
    """(металл, свечение, маска): вены горят отдельно от мышцы, поэтому цвет состояния получают только они."""
    a, m = cutout("heart_neon.png", (40, 140, 640, 1060), HEART, 1.6)
    hot = np.clip(a[..., 0] - 0.75 * a[..., 2], 0, 1) * 1.15
    steel = np.clip(a.max(axis=2) - hot, 0, 1)
    return np.clip(steel * 1.3, 0, 1), np.clip(hot, 0, 1), m


def brain():
    a, m = cutout("brain_neon.png", (60, 440, 1040, 1460), BRAIN, 1.6)
    lum = a @ np.array([0.3, 0.55, 0.15])
    hot = np.clip((lum - 0.24) / 0.62, 0, 1)
    return np.clip(lum * 0.9, 0, 0.26), hot, m


def lungs():
    """Контур и бронхи из NIH BioArt, свет как у сердца: тёмная ткань, яркий край, горящие бронхи."""
    im = Image.open(os.path.join(HERE, "lungs_source.png")).convert("RGBA").crop((0, 215, 1238, 1645))
    im = im.resize((im.width * 2 // 3, im.height * 2 // 3), Image.LANCZOS)
    a = np.asarray(im).astype(float) / 255
    g, m = a[..., 0], a[..., 3]
    h, w = m.shape
    yy, xx = np.mgrid[0:h, 0:w]
    tube = np.abs(xx - w * 0.495) < w * 0.075
    tube &= yy < h * 0.29
    light = np.clip((g - 0.915) / 0.04, 0, 1) * m
    tree = np.where(tube, 0, light)
    rim = np.clip(1 - blur(m, 26), 0, 1) * 1.5 * m
    thin = np.clip((0.80 - g) / 0.12, 0, 1) * m
    rng = np.random.default_rng(3)
    n = rng.standard_normal((h, w))
    alveoli = blur(n, 2.4) * 2.4 * 3 + blur(n, 7) * 7 * 1.6  # мелкая зернистость ткани
    tissue = np.clip(0.20 + 0.055 * alveoli, 0.06, 0.5) * np.where(tube, 0, 1)
    rings = np.where(tube, 0.16 + 0.42 * np.clip((g - 0.80) / 0.16, 0, 1) * (1 - np.abs(xx - w * 0.495) / (w * 0.10)), 0)
    steel = np.clip(tissue + rim * 0.75 + rings, 0, 1.1)
    hot = np.clip(tree * 0.78 + blur(tree, 7) * 0.55 * (1 - tree) + thin * 0.35, 0, 1)
    return steel * m, hot * m, m


def glow(hot, color):
    """Свечение: у слабого света чистый цвет, у сильного — раскалённая белая сердцевина."""
    c = np.array(color, float) / 255
    k = np.clip((hot - 0.62) / 0.38, 0, 1)[..., None] ** 1.5 * 0.75
    return (hot[..., None] ** 1.15 * 1.18) * (c * (1 - k) + np.array((1, 1, 0.94)) * k)


def sample(field, sx, sy):
    h, w = field.shape
    sx, sy = np.clip(sx, 0, w - 1.001), np.clip(sy, 0, h - 1.001)
    x, y = sx.astype(int), sy.astype(int)
    fx, fy = sx - x, sy - y
    return ((field[y, x] * (1 - fx) + field[y, x + 1] * fx) * (1 - fy) + (field[y + 1, x] * (1 - fx) + field[y + 1, x + 1] * fx) * fy)


def frame(name, layers, n):
    """Кадр n: сердце сжимается (0 = расслаблено), лёгкие вдыхают (от первого кадра к последнему — вдох, обратно — выдох), по мозгу идёт волна света."""
    steel, hot, m = layers
    h, w = m.shape
    yy, xx = np.mgrid[0:h, 0:w].astype(float)
    if name == "heart":
        s = np.sin(np.pi * n / FRAMES[name]) ** 1.3
        t = np.clip((yy / h - 0.28) / 0.3, 0, 1)
        k = 1 - 0.065 * s * t * t * (3 - 2 * t)
        cx, cy = w * 0.5, h * 0.50
        steel, hot, m = (sample(f, cx + (xx - cx) / k, cy + (yy - cy) / k) for f in layers)
        return steel * (1 + 0.10 * s), np.clip(hot * (0.86 + 0.50 * s), 0, 1.2), m
    if name == "lungs":
        s = 0.5 - 0.5 * np.cos(np.pi * n / (FRAMES[name] - 1))
        t = np.clip((yy / h - 0.12) / 0.3, 0, 1)
        k = 1 + 0.065 * (s - 0.5) * t * t * (3 - 2 * t)
        cx, cy = w * 0.5, h * 0.42
        steel, hot, m = (sample(f, cx + (xx - cx) / k, cy + (yy - cy) / k) for f in layers)
        return steel * (0.92 + 0.22 * s), np.clip(hot * (0.70 + 0.52 * s), 0, 1.2), m
    d = np.hypot((xx - w * 0.49) / (w * 0.5), (yy - h * 0.60) / (h * 0.55))
    wave = np.exp(-((d - n / FRAMES[name] * 1.75 + 0.2) / 0.2) ** 2)
    return steel * (1 + 0.5 * wave), np.clip(hot * (0.78 + 0.55 * wave), 0, 1.2), m


def planes(name, layers, n, height):
    """Слои кадра и ореол, уменьшенные до экрана. Цвет накладываем после: один расчёт на все три состояния."""
    steel, hot, m = frame(name, layers, n)
    size = (round(m.shape[1] * height / m.shape[0]), height)
    steel, hot, m = (np.asarray(Image.fromarray(np.asarray(f, np.float32)).resize(size, Image.LANCZOS)).astype(float) for f in (steel * m, hot * m, m))
    return np.clip(steel, 0, 2), np.clip(hot, 0, 1.2), np.clip(m, 0, 1), np.clip(blur(hot, 5.5), 0, 1)


def paint(layers, color):
    steel, hot, m, light = layers
    halo = np.clip(light * 1.1, 0, 0.55)[..., None] * np.array(color, float) / 255 * (1 - m[..., None])
    rgb = np.clip(steel[..., None] * STEEL * 1.25 + glow(hot, color) + halo, 0, 1)
    return rgb, np.maximum(m, np.clip(light * 1.6, 0, 1) * (1 - m))


def layers(name):
    return tuple(pad(f, round(max(f.shape) * PAD)) for f in {"heart": heart, "brain": brain, "lungs": lungs}[name]())


def flat(name):
    """Маленький орган для фигуры во весь рост: (яркость, маска) без полей, цвет даёт make_body.py."""
    steel, hot, m = {"heart": heart, "brain": brain}[name]()
    return np.clip(steel * 0.75 + hot, 0, 1), m


def main():
    names = []
    for name, height in SIZE.items():
        src = layers(name)
        for n in range(FRAMES[name]):
            lay = planes(name, src, n, height)
            for state, color in STATES.items():
                rgb, al = paint(lay, color)
                out = f"{name}_{state}_{n}"
                Image.fromarray((rgb * 255 + 0.5).astype(np.uint8), "RGB").save(os.path.join(OUT, out + ".png"))
                names.append((out, "yuv"))
                if n == 0:  # этот же кадр с прозрачностью летит с камерой поверх тела
                    a = al[..., None]
                    rgba = np.dstack([np.where(a > 0.004, np.clip(rgb / np.maximum(a, 0.004), 0, 1), 0), a])
                    im = Image.fromarray((rgba * 255 + 0.5).astype(np.uint8), "RGBA")
                    half = im.convert("RGBa").resize((im.width // 2, im.height // 2), Image.LANCZOS).convert("RGBA")
                    for i in range(FADES + 1):  # прозрачность заранее: так она одинакова на любых часах
                        out = f"{name}_{state}_fly{i}"
                        step = im if i == FADES else half.copy()
                        if i < FADES:
                            step.putalpha(half.getchannel("A").point(lambda v, i=i: round(v * (i + 1) / (FADES + 1))))
                        step.save(os.path.join(OUT, out + ".png"))
                        names.append((out, "png"))
    with open(os.path.join(OUT, "organs.xml"), "w", encoding="utf-8", newline="\n") as fh:
        fh.write("<drawables>\n" + "".join(f'    <bitmap id="{n}" filename="{n}.png" packingFormat="{p}" dithering="none" />\n' for n, p in names) + "</drawables>\n")
    body = "".join(f"""        if (name.equals("{part}") && tone.equals("{state}")) {{
            return [{", ".join(f"Rez.Drawables.{o}_{state}_{n}" for n in (*(f"fly{i}" for i in range(FADES + 1)), *range(FRAMES[o])))}];
        }}
""" for part, o in (("Нервы", "brain"), ("Сердце", "heart"), ("Дыхание", "lungs")) for state in STATES)
    with open(os.path.join(HERE, "..", "source", "Organs.mc"), "w", encoding="utf-8", newline="\n") as fh:
        fh.write(f"""using Toybox.Lang;

//! Создан tools/organs.py, руками не править. Кадры органа: {FADES + 1} для полёта (от прозрачного к полному), дальше движение.
module Organs {{
    function ids(name as Lang.String, tone as Lang.String) as Lang.Array {{
{body}        return [];
    }}
}}
""")


if __name__ == "__main__":
    main()
