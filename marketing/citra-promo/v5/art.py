"""The film uses a 1920 x 1080 design space. All geometry is sampled at frame time."""

from functools import lru_cache
from io import BytesIO
from math import cos, pi, sin, tau
from pathlib import Path

import skia as sk
from fontTools.ttLib import TTFont

HERE = Path(__file__).resolve().parent
PROMO = HERE.parent
BRAND = PROMO / "public/brand"
OUT = PROMO / "out/v5"
NAVY, WHITE, BLUE, MINT, GOLD, CORAL = (
    0xFF092341,
    0xFFFFFDF7,
    0xFF1163D8,
    0xFF79F1D1,
    0xFFFFCD70,
    0xFFFF8676,
)
GREEN, RED = 0xFF007562, 0xFFC43534
R = sk.Rect.MakeXYWH
SAMPLE = sk.SamplingOptions(sk.FilterMode.kLinear)


def ramp(t, start=0.0, duration=1.0):
    return min(1.0, max(0.0, (t - start) / duration))


def smooth(t, start=0.0, duration=1.0):
    a = ramp(t, start, duration)
    return a * a * a * (10 + a * (6 * a - 15))


def arrive(t, start=0.0, duration=0.85):
    return 1 - (1 - ramp(t, start, duration)) ** 4


def paint(color, alpha=1, stroke=0):
    p = sk.Paint(Color=color, AntiAlias=True)
    p.setAlphaf(ramp(alpha))
    if stroke:
        p.setStyle(sk.Paint.kStroke_Style)
        p.setStrokeWidth(stroke)
        p.setStrokeCap(sk.Paint.kRound_Cap)
        p.setStrokeJoin(sk.Paint.kRound_Join)
    return p


def gradient(x, y, x2, y2, colors):
    return sk.Paint(Shader=sk.GradientShader.MakeLinear([(x, y), (x2, y2)], colors), AntiAlias=True)


def box(c, x, y, w, h, r, color=WHITE, alpha=1, stroke=0):
    c.drawRoundRect(R(x, y, w, h), r, r, paint(color, alpha, stroke))


def dot(c, x, y, r, color, alpha=1):
    if r > 0:
        c.drawCircle(x, y, r, paint(color, alpha))


def line(c, x, y, x2, y2, color, width=2, alpha=1):
    c.drawLine(x, y, x2, y2, paint(color, alpha, width))


def ink(c, points, color, width=3, alpha=1, end=1, start=0):
    """Stroke a length-parametrized cubic, returning the travelling nib."""
    path = sk.Path().moveTo(*points[:2]).cubicTo(*points[2:])
    if end >= 1 and start == 0:
        c.drawPath(path, paint(color, alpha, width))
        return points[-2:]
    measure = sk.PathMeasure(path, False)
    length = measure.getLength()
    arc = sk.Path()
    measure.getSegment(start * length, end * length, arc, True)
    c.drawPath(arc, paint(color, alpha, width))
    return measure.getPosTan(end * length)[0]


def spark(c, x, y, size, color=WHITE, alpha=1):
    p = sk.Path().moveTo(x - size, y)
    for dx, dy in [(0, -1), (1, 0), (0, 1), (-1, 0)]:
        p.quadTo(x, y, x + size * dx, y + size * dy)
    c.drawPath(p, paint(color, alpha))


@lru_cache(None)
def face(kind):
    if kind in ("serif", "light"):
        file = (
            PROMO
            / "public/fonts"
            / ("Sentient-Regular.woff2" if kind == "serif" else "Sentient-Light.woff2")
        )
    else:
        file = PROMO.parents[1] / "poster_citra/assets/fonts" / f"Inter-{kind}.woff2"
    font = TTFont(file)
    font.flavor = None
    stream = BytesIO()
    font.save(stream)
    return sk.Typeface.MakeFromData(sk.Data.MakeWithCopy(stream.getvalue()))


@lru_cache(320)
def lettering(s, size, kind, color, tracking):
    # Cache oversampled lines so slow camera moves never snap glyphs to pixels.
    scale = 2
    f = sk.Font(face(kind), size * scale)
    f.setSubpixel(True)
    f.setLinearMetrics(True)
    f.setHinting(sk.FontHinting.kNone)
    glyphs = f.textToGlyphs(s)
    pos = [(p.x() + i * tracking * size * scale, 0) for i, p in enumerate(f.getPos(glyphs))]
    w = f.measureText(s) / scale + max(len(s) - 1, 0) * tracking * size
    pad = int(size * 0.24 + 2)
    surface = sk.Surface(int((w + pad * 2) * scale), int(size * 1.75 * scale))
    c = surface.getCanvas()
    c.clear(0)
    c.drawTextBlob(
        sk.TextBlob.MakeFromPosText(s, pos, f), pad * scale, size * 1.23 * scale, paint(color)
    )
    return surface.makeImageSnapshot(), w, pad


def text(c, s, x, y, size=90, color=NAVY, kind="serif", align="left", a=1, tracking=-0.033):
    if a <= 0:
        return
    im, w, pad = lettering(s, size, kind, color, tracking)
    x -= w * {"left": 0, "center": 0.5, "right": 1}[align]
    blit(c, im, x - pad, y - size * 1.23, im.width() / 2, a)
    return w


def title(c, s, x, y, size, t, delay=0, color=NAVY, align="left"):
    a = arrive(t, delay, 0.85)
    if a > 0:
        c.save()
        c.clipRect(R(0, y - 1.1 * size, 1920, 1.38 * size))
        text(c, s, x, y + (1 - a) * size * 1.32, size, color, "serif", align, a)
        c.restore()


@lru_cache(None)
def asset(name):
    img = sk.Image.open(str(name))
    return img.makeRasterImage()


def blit(c, img, x, y, w, a=1):
    if a <= 0 or w <= 0:
        return
    c.drawImageRect(img, R(x, y, w, w * img.height() / img.width()), SAMPLE, paint(WHITE, a))


@lru_cache(40)
def shadow_image(w, h, r):
    # Blur a small mask once per paper size.
    surface = sk.Surface(int((w + 360) * 0.5), int((h + 360) * 0.5))
    c = surface.getCanvas()
    c.clear(0)
    c.scale(0.5, 0.5)
    for sigma, dy, alpha in [(49, 43, 0.27), (9, 8, 0.13)]:
        p = paint(0xFF001531, alpha)
        p.setMaskFilter(sk.MaskFilter.MakeBlur(sk.kNormal_BlurStyle, sigma))
        c.drawRoundRect(R(180, 180 + dy, w, h), r, r, p)
    return surface.makeImageSnapshot()


def shadow(c, x, y, w, h, r=26, a=1):
    blit(c, shadow_image(int(w), int(h), int(r)), x - 180, y - 180, int(w) + 360, a)


def panel(c, name, x, y, width, angle=0, scale=1, alpha=1):
    """Centre an actual CITRA screenshot crop, with a narrow paper mat."""
    im = asset(HERE / "captures" / f"{name}.png")
    h = width * im.height() / im.width()
    c.save()
    c.translate(x, y)
    c.rotate(angle)
    c.scale(scale, scale)
    left, top = -width / 2, -h / 2
    shadow(c, left - 14, top - 14, width + 28, h + 28, 34, alpha)
    box(c, left - 14, top - 14, width + 28, h + 28, 34, 0xFFFFFFFF, alpha)
    c.clipRRect(sk.RRect.MakeRectXY(R(left, top, width, h), 23, 23), True)
    blit(c, im, left, top, width, alpha)
    c.restore()


def wordmark(c, x, y, size, light=False, a=1):
    if light:
        box(c, x, y - size * 0.82, size * 0.91, size * 0.91, size * 0.2, WHITE, a)
    blit(c, asset(BRAND / "citra-logo.png"), x + size * 0.095, y - size * 0.72, size * 0.72, a)
    text(c, "CITRA", x + size * 1.04, y, size, WHITE if light else NAVY, a=a, tracking=-0.045)


@lru_cache(8)
def backdrop(which):
    surface = sk.Surface(2560, 1440)
    c = surface.getCanvas()
    c.scale(4 / 3, 4 / 3)
    if which == "blue":
        c.drawPaint(gradient(300, 950, 1600, 0, [0xFF041733, 0xFF0C3769, 0xFF097F94]))
        blit(c, asset(BRAND / "sticky-1-bg.png"), 0, -165, 1920, 0.085)
        c.drawPaint(gradient(0, 540, 1920, 540, [0x82001438, 0x10002050]))
    else:
        bg = {"cover": "usecase-2", "light": "feature-1", "sky": "sticky-1", "sea": "feature-3"}[
            which
        ]
        blit(c, asset(BRAND / f"{bg}-bg.png"), 0, -130, 1920)
        if which == "cover":
            c.drawPaint(gradient(0, 280, 1850, 570, [0xFF061E43, 0xE307345F, 0x00024464]))
        elif which == "light":
            c.drawPaint(gradient(0, 100, 1800, 1050, [0xFFFFFCF4, 0xD3F5FAF8, 0x66D2EEF3]))
        elif which == "sky":
            c.drawPaint(gradient(600, 70, 830, 1080, [0xF9FEFBF2, 0x4AECFEFD, 0x0913385A]))
        else:
            c.drawPaint(gradient(0, 150, 1920, 500, [0xF4FFFDF6, 0xBAFFFEF9, 0x1285BAEF]))
    return surface.makeImageSnapshot()


def stage(c, which):
    blit(c, backdrop(which), 0, 0, 1920)


def trail(c, t, y, amplitude=140, color=MINT, alpha=1, period=6):
    u = t * tau / period
    for i in range(17):
        f = i / 16
        k = amplitude * (0.45 + 0.55 * f)
        points = (
            -50,
            y + f * 175,
            500,
            y - k * (2 + sin(u)),
            1270,
            y + k * (2.7 + cos(u)),
            1970,
            y - k * 1.2,
        )
        ink(c, points, color, 1.6, alpha * (0.12 + 0.24 * f))
        if i % 4 == 0:
            a = (t / period + i * 0.233) % 1
            x, y1 = ink(c, points, color, 2, alpha * 0.85, a, max(0, a - 0.045))
            dot(c, x, y1, 4, color, alpha)
            if i % 8 == 0:
                spark(c, x, y1, 14, color, alpha)


def click(c, x, y, t, scale=1):
    u = ramp(t, 0, 0.52)
    if 0 < u < 1:
        c.drawCircle(x, y, 12 + 75 * arrive(u), paint(BLUE, (1 - u) ** 2, 7))
    s = scale * (1 - 0.24 * sin(pi * ramp(t, -0.12, 0.26)))
    c.save()
    c.translate(x, y)
    c.scale(s, s)
    p = (
        sk.Path()
        .moveTo(0, 0)
        .lineTo(12, 67)
        .lineTo(26, 48)
        .lineTo(44, 77)
        .lineTo(57, 69)
        .lineTo(39, 40)
        .lineTo(64, 36)
        .close()
    )
    c.drawPath(p, paint(WHITE, 1, 9))
    c.drawPath(p, paint(NAVY))
    c.restore()


def tick(c, x, y, r, a, color=WHITE):
    a = ramp(a)
    p = sk.Path().moveTo(x - r * 0.41, y)
    p.lineTo(x - r * 0.1, y + r * 0.30).lineTo(x + r * 0.44, y - r * 0.31)
    tr = sk.PathMeasure(p, False)
    out = sk.Path()
    tr.getSegment(0, a * tr.getLength(), out, True)
    c.drawPath(out, paint(color, 1, r * 0.16))


def underline(c, x, y, w, t, color=MINT):
    a = smooth(t, 0, 0.55)
    if a:
        xx, yy = ink(
            c, (x, y, x + 0.11 * w, y - 26, x + 0.7 * w, y - 33, x + w, y - 10), color, 8, 1, a
        )
        if a < 1:
            spark(c, xx, yy, 17, color)
        ink(
            c,
            (x + 0.65 * w, y - 4, x + 0.75 * w, y - 12, x + 0.90 * w, y - 1, x + w + 7, y + 2),
            color,
            3,
            1,
            ramp(t, 0.38, 0.28),
        )
