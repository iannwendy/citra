"""Follow the two citations that need review in a 47-reference demo thesis."""

from math import cos, sin, tau

from art import (
    BLUE,
    BRAND,
    CORAL,
    GOLD,
    GREEN,
    HERE,
    MINT,
    NAVY,
    RED,
    WHITE,
    R,
    arrive,
    asset,
    blit,
    box,
    click,
    dot,
    gradient,
    ink,
    line,
    paint,
    panel,
    ramp,
    shadow,
    sk,
    smooth,
    spark,
    stage,
    text,
    tick,
    title,
    trail,
    underline,
    wordmark,
)


def sheet(c, x, y, angle, scale=1, style="paper", scan=0):
    c.save()
    c.translate(x, y)
    c.rotate(angle)
    c.scale(scale, scale)
    x, y = -280, -356
    shadow(c, x, y, 560, 712, 14)
    c.drawRoundRect(R(x, y, 560, 712), 14, 14, gradient(x, y, 240, 342, [0xFFFFFFFF, 0xFFF1F7FD]))
    if style == "paper":
        text(c, "References", x + 52, y + 102, 57)
        line(c, x + 52, y + 139, 228, y + 139, NAVY, 2, 0.3)
        for i, (n, who) in enumerate(
            [
                ("1", "Hattie & Timperley"),
                ("7", "Devlin et al."),
                ("23", "Smith & Nguyen"),
                ("24", "Vu et al."),
            ]
        ):
            base = y + 201 + i * 124
            color = [GREEN, 0xFFAF6000, RED, GREEN][i]
            text(c, f"[{n}]", x + 50, base, 30, color, "SemiBold")
            text(c, who, x + 129, base, 34)
            for j, w in enumerate([355, 239 + 25 * (i % 3)]):
                box(c, x + 129, base + 20 + j * 22, w, 7, 4, NAVY, 0.14)
        a = y + 148 + scan * 492
        c.drawRect(R(-264, a - 88, 528, 88), gradient(0, a - 88, 0, a, [0x0015CDDC, 0x4400CDEE]))
        line(c, -264, a, 264, a, BLUE, 3, 0.85)
        dot(c, -264, a, 6, BLUE)
        dot(c, 264, a, 6, BLUE)
    elif style == "cover":
        blit(c, asset(BRAND / "citra-logo.png"), -128, -222, 256)
        for i, w in enumerate([346, 390, 254]):
            box(c, -w / 2, 105 + i * 34, w, 12, 6, NAVY, 0.13)
        dot(c, 212, -294, 29, GREEN)
        tick(c, 212, -294, 30, 1)
    elif style == "report":
        text(c, "[23]", 0, 0, 162, NAVY, align="center")
        for i, w in enumerate([353, 258, 300]):
            box(c, -w / 2, 80 + i * 48, w, 14, 7, NAVY, 0.13)
    else:
        for i in range(15):
            box(c, -228, -291 + 40 * i, 380 + 60 * sin(i + 2), 10, 5, NAVY, 0.11)
    c.restore()


def cover(c, t, teaser=False):
    phase = t * tau / 4
    stage(c, "cover")
    trail(c, t, 801, 118, MINT, 0.87, 4)
    lift = 1 if teaser else arrive(t, -0.30, 1.53)
    for i, kind in enumerate(["back", "back", "cover" if teaser else "paper"]):
        f = 1 if teaser else arrive(t, -0.14 + i * 0.075, 1.22)
        sheet(
            c,
            1368 + 72 * i + (1 - f) * (310 - 90 * i),
            530 + 32 * sin(phase + i * 0.58) + (1 - f) * 460,
            (-14 + i * 13.2) * lift + 3 * sin(phase + i * 0.45) - 18 * (1 - f),
            0.96 + 0.034 * cos(phase + i),
            kind,
            0.5 - 0.47 * cos(phase * 2),
        )
    for i, (x, y, sz) in enumerate(
        [(1120, 190, 29), (1720, 860, 22), (1840, 320, 39), (1180, 764, 17)]
    ):
        spark(c, x, y + 14 * sin(phase + i), sz * (1 + 0.32 * cos(phase + i)), WHITE, 0.92)
    if teaser:
        wordmark(c, 152, 504, 186, True)
    else:
        wordmark(c, 140, 245, 78, True)
        title(c, "Can you trust", 140, 497, 137, t, -0.25, WHITE)
        title(c, "every citation?", 140, 641, 137, t, 0.06, WHITE)
        underline(c, 542, 692, 435, t - 1.11)


def upload(c, t):
    stage(c, "sky")
    a = smooth(t, 1.76, 0.53)
    b = smooth(t, 3.36, 1.21)
    title(
        c,
        "Drop in your draft.",
        960,
        213 - 335 * smooth(t, 1.42, 0.5),
        108,
        t,
        -0.28,
        align="center",
    )
    title(c, "Start the check.", 960, 154, 93, t, 1.95, align="center")
    c.save()
    c.translate(960, 540 + 45 * a + 58 * (1 - arrive(t, 0, 0.66)))
    z = 1 + 0.009 * t + 0.066 * b
    c.scale(z, z)
    if a < 1:
        panel(c, "drop", 0, -11, 1350, scale=1 - 0.11 * a)
    if a > 0:
        panel(c, "ready", 0, -10, 1360, scale=0.90 + 0.10 * a, alpha=a)
    k = smooth(t, 0.50, 1.42)
    x, y = (
        1040 - 1020 * k + 512 * smooth(t, 2.68, 1.35),
        210 - 237 * k - 164 * sin(k * 3.14159) + 233 * smooth(t, 2.68, 1.35),
    )
    if a < 1 and t > 0.48:
        sheet(c, x - 42, y - 35, 15 - 23 * k, 0.23 * (1 - a), "back")
        if a < 0.88:
            box(c, x - 96, y - 50, 98, 49, 6, RED, 1 - a)
            text(c, "PDF", x - 47, y - 15, 30, WHITE, "Bold", "center", 1 - a)
    if t > 0.52:
        click(c, x, y, t - 4.5, 0.82)
    c.restore()


def link(c, t):
    stage(c, "light")
    title(c, "From citation to source", 960, 201, 103, t, -0.29, align="center")
    for side in range(2):
        c.save()
        k = arrive(t, side * 0.18, 0.89)
        c.translate(
            464 + 992 * side + (2 * side - 1) * (1 - k) * 900, 552 + 8 * sin(t * 1.1 + side)
        )
        c.rotate((side * 2 - 1) * (1 - k) * 12)
        shadow(c, -324, -270, 648, 540)
        box(c, -324, -270, 648, 540, 26)
        text(c, ["In the text", "References"][side], -266, -168, 60)
        line(c, -266, -132, 265, -132, NAVY, 2, 0.18)
        for i, (n, who) in enumerate(
            [("1", "Hattie & Timperley"), ("7", "Devlin et al."), ("23", "Smith & Nguyen")]
        ):
            yy = -41 + 111 * i
            if side:
                text(c, who, -127, yy, 41)
                box(c, -126, yy + 20, 310 - i * 33, 8, 4, NAVY, 0.15)
            else:
                for j in range(2):
                    box(c, -264, yy - 38 + 30 * j, 320 + 47 * cos(i * 4 + j), 12, 6, NAVY, 0.15)
            x = [193, -212][side]
            alpha = arrive(t, 1 + i * 0.84 + side * 0.56, 0.53)
            box(c, x - 60, yy - 48, 120, 73, 16, BLUE, 0.08 + 0.92 * alpha)
            text(c, f"[{n}]", x, yy + 5, 40, WHITE if alpha > 0.51 else NAVY, "SemiBold", "center")
        c.restore()
    for i in range(3):
        y = 498 + i * 111
        a = smooth(t, 0.97 + i * 0.84, 0.80)
        path = (
            729,
            y + 8 * sin(t * 1.1),
            917,
            y - 170 + 42 * i,
            958,
            y + 109,
            1170,
            y + 8 * sin(t * 1.1 + 1),
        )
        ink(c, path, BLUE, 2, 0.15)
        if a:
            x, y1 = ink(c, path, BLUE, 5, 1, a)
            dot(c, x, y1, 10, BLUE)
            if a < 1:
                spark(c, x, y1, 33, BLUE)
            else:
                dot(c, 729, path[1], 8, BLUE)
                p = ((t - i * 0.19) % 1.6) / 1.6
                x, y1 = ink(c, path, 0xFF3DBAD8, 6, 1, p, max(0, p - 0.125))
                dot(c, x, y1, 7, 0xFF24CDC2)
    text(c, "47 citations linked", 960, 907, 41, GREEN, "SemiBold", "center", arrive(t, 3.48, 0.6))


def libraries(c, t):
    stage(c, "blue")
    trail(c, t, 940, 102, MINT, 0.55)
    # Fan the trace out through the same databases named in the app.
    for i, name in enumerate(
        ["Crossref", "OpenAlex", "Semantic Scholar", "PubMed", "arXiv", "DBLP"]
    ):
        y = 200 + 131 * i
        a = arrive(t, 0.14 + i * 0.18, 1.47)
        path = (738, 525, 1000, 500 + 170 * sin(t * 0.95 + i * 0.4), 922, y, 1226, y)
        ink(c, path, MINT, 2.6, 0.4, a)
        for j in range(2):
            u = min(a, ((t * 0.65 - i * 0.07 + j * 0.5) % 1))
            if not a:
                continue
            xx, yy = ink(c, path, MINT, 5, 1, u, max(0, u - 0.085))
            dot(c, xx, yy, 7, MINT)
        f = arrive(t, 0.84 + i * 0.18, 0.71)
        dot(c, 1226, y, 11 * f, MINT)
        text(c, name, 1284 + 88 * (1 - f), y + 18, 54, WHITE, "SemiBold", a=f)
    c.save()
    c.translate(738, 525)
    for i in range(4):
        u = (t * 0.45 + i * 0.25) % 1
        c.drawCircle(0, 0, 86 + u * 107, paint(MINT, (1 - u) ** 2, 2.8))
    dot(c, 0, 0, 87, WHITE)
    blit(c, asset(BRAND / "citra-logo.png"), -61, -61, 122)
    c.restore()
    title(c, "15+", 133, 529, 249, t, -0.22, WHITE)
    title(c, "academic", 147, 638, 83, t, 0.24, WHITE)
    title(c, "libraries", 147, 727, 83, t, 0.37, WHITE)


def report(c, t):
    stage(c, "blue")
    trail(c, t + 6, 940, 102, MINT, 0.55)
    a = smooth(t, 2.56, 0.7)
    for i in range(47):
        row, col = divmod(i, 8)
        x, y = 187 + 101 * col, 245 + 104 * row
        d = arrive(t, -0.15 + i * 0.014, 0.52)
        bad = i in (6, 22)
        b = arrive(t, 0.77 + i * 0.030, 0.45)
        x += (1 - d) * 555
        y += (1 - d) * (510 - y)
        r = 36 * d
        if not r:
            continue
        color = (GOLD if i == 6 else CORAL) if bad else MINT
        if bad:
            r *= 1 + 0.19 * sin(a * 3.14159)
            c.drawCircle(x, y, r + 14 * a, paint(color, a, 2))
        dot(c, x, y, r, WHITE, 0.15)
        dot(c, x, y, r, color, b)
        if bad or b < 0.45:
            text(c, str(i + 1), x, y + 11, 30, NAVY if b > 0.45 else WHITE, "SemiBold", "center", d)
        else:
            tick(c, x, y, r, b, NAVY)
    title(c, "47 references", 1085, 397, 103, t, -0.18, WHITE)
    line(c, 1090, 455, 1090 + 650 * arrive(t, 0.22), 455, WHITE, 2, 0.29)
    title(c, "45 verified", 1085, 601, 100, t, 1.04, MINT)
    title(c, "2 to review", 1085, 735, 100, t, 2.46, GOLD)


def issues(c, t):
    stage(c, "sea")
    title(c, "Where to", 136, 452, 124, t, -0.19)
    title(c, "start?", 136, 592, 124, t, -0.01)
    underline(c, 135, 652, 292, t - 0.55, BLUE)
    k = arrive(t, -0.14, 1.05)
    panel(c, "issues", 1321 + (1 - k) * 750, 513, 996, 6 * (1 - k), 0.94 + t * 0.016)
    u = smooth(t, 1.05, 1.40)
    click(c, 1970 - 574 * u, 600 + 145 * u - 186 * sin(u * 3.14159), t - 2.55)


def compare(c, t):
    stage(c, "light")
    text(c, "[7]   Devlin et al.", 960, 182, 62, BLUE, "SemiBold", "center", arrive(t, 2.72, 0.63))
    k = smooth(t, 2.04, 0.92)
    if k < 1:
        panel(c, "devlin", 960, 510 - 1050 * k, 1130, scale=0.99 + 0.021 * t)
    if k:
        c.save()
        c.translate(0, 1020 * (1 - k))
        for i, (year, label) in enumerate([("2021", "In the draft"), ("2019", "Published")]):
            x = 530 + i * 852
            a = arrive(t, 2.19 + i * 0.87, 0.75)
            text(c, label, x, 394, 57, NAVY, "Regular", "center", a)
            text(c, year, x, 679 + 135 * (1 - a), 244, GREEN if i else NAVY, "serif", "center", a)
        u = smooth(t, 2.90, 0.49)
        ink(c, (246, 624, 433, 562, 703, 590, 807, 550), RED, 13, 1, u)
        v = arrive(t, 3.14, 0.6)
        line(c, 892, 597, 892 + 128 * v, 597, BLUE, 9, v)
        line(c, 1020, 597, 971, 548, BLUE, 9, v)
        line(c, 1020, 597, 971, 646, BLUE, 9, v)
        underline(c, 1120, 748, 518, t - 3.85, GREEN)
        text(
            c, "OpenAlex  ·  Crossref", 1382, 834, 40, GREEN, "SemiBold", "center", arrive(t, 3.60)
        )
        c.restore()


def fix(c, t):
    stage(c, "sky")
    k = smooth(t, 0.93, 1.15)
    title(c, "Copy the corrected citation.", 960, 220, 101, t, -0.25, align="center")
    if k < 1:
        panel(c, "fix", 960 - 650 * k, 560, 1700, scale=1 - 0.23 * k, alpha=1 - k)
    if k:
        panel(c, "fix-detail", 960 + 411 * (1 - k), 580, 1150, scale=0.68 + 0.32 * k, alpha=k)
    u = smooth(t, 1.8, 1.38)
    if t > 1.8:
        click(c, 1769 - 388 * u, 1150 - 788 * u, t - 3.30, 0.92)


def missing(c, t):
    stage(c, "blue")
    trail(c, t, 880, 100, MINT, 0.58)
    text(c, "[23]   Smith & Nguyen", 960, 245, 61, MINT, "SemiBold", "center")
    title(c, "Where is the original?", 960, 472, 128, t, -0.23, WHITE, "center")
    a = arrive(t, 0.42, 0.85)
    text(c, "10.9999/jecai.2024.0317", 960, 636 + 100 * (1 - a), 79, WHITE, "Regular", "center", a)
    b = smooth(t, 0.86, 1.06)
    y = 737
    line(c, 452, y, 1468, y, WHITE, 2, 0.3)
    line(c, 452, y, 452 + 507 * b, y, CORAL, 7, b)
    dot(c, 452, y, 13, CORAL, b)
    dot(c, 1468, y, 12, WHITE, 0.46)
    u = arrive(t, 1.67, 0.54)
    dot(c, 960, y, 44 * u, CORAL)
    for d in [-17, 17]:
        line(c, 960 - d * u, y - 17 * u, 960 + d * u, y + 17 * u, NAVY, 6, u)


def review(c, t):
    stage(c, "sea")
    title(c, "No matching", 106, 422, 98, t, -0.18)
    title(c, "record.", 106, 534, 98, t, 0.02)
    underline(c, 107, 590, 306, t - 0.6, RED)
    text(c, "Check the original.", 109, 704, 53, NAVY, "Regular", a=arrive(t, 2.24))
    u = smooth(t, 1.65, 1.03)
    panel(
        c,
        "smith",
        1291 + 89 * (1 - arrive(t, -0.13, 0.83)),
        471 - 28 * u,
        1050,
        scale=0.97 + t * 0.01,
    )
    if u:
        panel(c, "doi", 1256, 1120 - 417 * u, 1120, scale=0.94 + 0.06 * u, alpha=u)


def evidence(c, t):
    stage(c, "blue")
    trail(c, t, 935, 136, MINT, 0.8)
    title(c, "Follow the", 107, 380, 111, t, -0.2, WHITE)
    title(c, "evidence.", 107, 502, 111, t, 0.05, WHITE)
    underline(c, 110, 562, 442, t - 0.54)
    # The verification drawer scrolls from the linked reference to the last check.
    k = arrive(t, -0.12, 1.12)
    u = smooth(t, 1.15, 3.84)
    x = 772 + (1 - k) * 700
    y = 173 + 10 * sin(0.75 * t)
    w, h = 1040, 674
    shadow(c, x - 18, y - 18, w + 36, h + 36, 33)
    box(c, x - 18, y - 18, w + 36, h + 36, 33, 0xFFFFFFFF)
    c.save()
    c.clipRRect(sk.RRect.MakeRectXY(R(x, y, w, h), 21, 21), True)
    blit(c, asset(HERE / "captures/trace.png"), x, y - 370 * u, w)
    if u:
        c.drawRect(R(x, y, w, 58), gradient(x, y, x, y + 58, [0xFFFFFFFF, 0x00FFFFFF]))
    if u < 1:
        c.drawRect(
            R(x, y + h - 70, w, 70), gradient(x, y + h - 70, x, y + h, [0x00FFFFFF, 0xFFFFFFFF])
        )
    c.restore()
    box(c, x + w + 4, y, 6, h, 3, NAVY, 0.08)
    box(c, x + w + 4, y + 382 * u, 6, 292, 3, BLUE, 0.62)
    for i, desc in enumerate(["Source search", "Field comparison", "Manual review"]):
        f = arrive(t, 0.51 + i * 1.84, 0.68)
        y1 = 671 + i * 75
        if i:
            line(c, 123, y1 - 66, 123, y1 - 66 + 54 * f, MINT, 2, f)
        dot(c, 123, y1, 10 * f, MINT if i != 2 else GOLD)
        text(c, desc, 163 + 42 * (1 - f), y1 + 15, 44, WHITE, "Regular", a=f)


def exported_sheet(c, x, y, angle, k, label, color):
    c.save()
    c.translate(x, y)
    c.rotate(angle)
    c.scale(k, k)
    shadow(c, -247, -286, 494, 572, 18)
    box(c, -247, -286, 494, 572, 18, 0xFFFFFFFF)
    wordmark(c, -195, -190, 46)
    box(c, 74, -244, 136, 62, 9, color)
    text(c, label, 142, -202, 31, WHITE, "Bold", "center")
    line(c, -195, -145, 195, -145, NAVY, 2, 0.15)
    text(c, "Citation report", -197, -58, 56)
    for i, (n, s, tint) in enumerate(
        [("47", "References", NAVY), ("45", "Verified", GREEN), ("2", "To review", 0xFF9D5506)]
    ):
        base = 28 + i * 80
        dot(c, -180, base - 10, 9, tint)
        text(c, s, -150, base, 33, NAVY, "Regular")
        text(c, n, 193, base, 36, tint, "SemiBold", "right")
    c.restore()


def export(c, t):
    stage(c, "sky")
    title(c, "Export your report.", 960, 208, 108, t, -0.21, align="center")
    f = smooth(t, 2.29, 0.97)
    if f < 1:
        panel(c, "export", 960, 535 - 100 * f, 1284, scale=0.95 + 0.048 * t - 0.55 * f, alpha=1 - f)
        u = smooth(t, 0.18, 1.52)
        if t < 2.41:
            click(c, 2005 - 640 * u, 854 - 321 * u - 95 * sin(3.14159 * u), t - 1.79)
    for i, (label, color) in enumerate([("PDF", RED), ("Word", BLUE)]):
        a = arrive(t, 2.31 + i * 0.14, 1.12)
        if a:
            d = 2 * i - 1
            exported_sheet(
                c,
                960 + d * 333 * a,
                584 + (1 - a) * 610 + 18 * sin(t * 1.25 + i * 2),
                d * (4 + 2 * sin(t + i)) * a,
                a,
                label,
                color,
            )


def quick(c, t):
    stage(c, "light")
    title(c, "Checking just one source?", 960, 221, 104, t, -0.24, align="center")
    c.save()
    a = arrive(t, -0.05, 1.04)
    c.translate(960, 532 + (1 - a) * 641)
    c.scale(0.963 + 0.009 * t, 0.963 + 0.009 * t)
    shadow(c, -751, -228, 1502, 516, 35)
    box(c, -751, -228, 1502, 516, 35, 0xFFFFFFFF)
    text(c, "Quick Check", -683, -121, 58)
    box(c, -689, -68, 1378, 186, 18, 0xFFF6F8FB)
    box(c, -689, -68, 1378, 186, 18, BLUE, 0.43, 2)
    for i, row in enumerate(
        [
            "Hattie, J., & Timperley, H. (2007). The power of feedback.",
            "Review of Educational Research, 77(1), 81–112.",
        ]
    ):
        n = ramp(t, 0.94 + 1.72 * i, 1.63)
        sub = row[: round(len(row) * n)]
        width = text(c, sub, -633, 9 + 66 * i, 43, NAVY, "Regular") if sub else 0
        if 0.94 + 1.72 * i <= t < 2.66 + 1.72 * i or (
            i == 1 and 4.38 <= t < 5.74 and cos(11 * t) > 0
        ):
            line(c, -628 + width, -34 + 66 * i, -628 + width, 15 + 66 * i, BLUE, 3)
    blit(c, asset(HERE / "captures/check.png"), 266, 142, 437)
    u = smooth(t, 4.65, 1.68)
    if t > 4.63:
        click(c, 999 - 442 * u, 658 - 452 * u - 94 * sin(3.14159 * u), t - 6.44, 0.91)
    c.restore()
    if t > 6.56:
        v = smooth(t, 6.56, 1.1)
        line(c, 243, 875, 1677, 875, NAVY, 5, 0.12)
        line(c, 243, 875, 243 + 1434 * v, 875, GREEN, 6)
        spark(c, 243 + 1434 * v, 875, 15, MINT)


def verified(c, t):
    stage(c, "blue")
    trail(c, t, 900, 121, MINT, 0.83)
    a = arrive(t, -0.10, 1)
    c.save()
    c.translate(960, 241 + 52 * (1 - a))
    for i in range(3):
        p = (t * 0.5 + i / 3) % 1
        c.drawCircle(0, 0, 86 + p * 102, paint(MINT, (1 - p) ** 2 * 0.72, 2))
    dot(c, 0, 0, 88 * a, MINT)
    tick(c, 0, 0, 86, smooth(t, 0.28, 0.62), NAVY)
    c.restore()
    title(c, "The Power of Feedback", 960, 478, 102, t, 0.03, WHITE, "center")
    text(
        c,
        "John Hattie  &  Helen Timperley     ·     2007",
        960,
        565,
        46,
        WHITE,
        "Regular",
        "center",
        arrive(t, 0.54),
    )
    pop = smooth(t, 3.05, 0.74)
    if pop < 1:
        for i, label in enumerate(["Title", "Authors", "Year"]):
            x = 503 + i * 362
            k = arrive(t, 1.09 + i * 0.42, 0.55)
            dot(c, x, 729, 26 * k, MINT, 1 - pop)
            if k and not pop:
                tick(c, x, 729, 27, k, NAVY)
            text(c, label, x + 48, 746, 49, MINT, "SemiBold", a=k * (1 - pop))
    if pop:
        c.save()
        c.translate(960, 0)
        panel(
            c,
            "quick",
            0,
            1150 - 379 * pop,
            1510,
            scale=0.9 + 0.1 * pop + 0.005 * (t - 4),
            alpha=pop,
        )
        c.restore()


def classroom(c, t):
    stage(c, "light")
    title(c, "One source. Three papers.", 960, 215, 107, t, -0.32, align="center")
    b = smooth(t, 1.68, 0.89)
    for i in range(3):
        a = arrive(t, 0.05 + i * 0.19, 0.85)
        if a and b < 1:
            sheet(
                c,
                960 + (i - 1) * 428 * (1 - b),
                585 + 740 * (1 - a) + 29 * sin(i + t * 2) - 80 * b,
                (i - 1) * 8 * (1 - b),
                0.62 * a * (1 - b),
                "report",
            )
    if b:
        panel(
            c, "class", 960, 532 + 515 * (1 - b), 1430, scale=0.90 + 0.10 * b + t * 0.009, alpha=b
        )
    text(
        c,
        "Review shared references across your class.",
        960,
        900,
        47,
        NAVY,
        "Regular",
        "center",
        arrive(t, 2.5),
    )


def signoff(c, t):
    t = min(t, 4.75)
    stage(c, "cover")
    trail(c, t, 774, 116, MINT, 0.97)
    a = arrive(t, -0.17, 1.18)
    wordmark(c, 131, 382 + 105 * (1 - a), 161, True, a)
    title(c, "Check before you submit.", 145, 557, 75, t, 0.29, WHITE)
    text(c, "citra.io.vn", 146, 695, 59, MINT, "SemiBold", a=arrive(t, 1.19, 0.84))
    underline(c, 150, 750, 270, t - 1.68, MINT)
    u = smooth(t, 0, 4.75)
    for i in range(3):
        a = arrive(t, -0.1 + i * 0.11, 1.03)
        sheet(
            c,
            1344 + 71 * i + (1 - a) * 590,
            543 + 40 * cos(u * 4 + i * 0.72) + (1 - a) * 322,
            -12 + 12 * i + 3 * sin(u * 4 + i),
            0.90,
            "cover" if i == 2 else "back",
        )
    for i, (x, y) in enumerate([(1153, 197), (1739, 829), (1837, 264)]):
        spark(c, x, y, 28 + 12 * sin(u * 6 + i), WHITE)


# Music has one downbeat every two seconds. The last 1.25s hold on the URL.
SCENES = [
    (0, cover),
    (4, upload),
    (10, link),
    (16, libraries),
    (22, report),
    (27, issues),
    (30, compare),
    (36, fix),
    (40, missing),
    (44, review),
    (49, evidence),
    (56, classroom),
    (61, export),
    (68, quick),
    (76, verified),
    (84, signoff),
]
DURATION = 90
FPS = 120


def frame(c, t, loop=False):
    if loop:
        cover(c, t, True)
        return
    start, draw = next((s, d) for s, d in reversed(SCENES) if t >= s)
    draw(c, t - start)
    # Diagonal page edges pass through at changes of chapter.
    for edge in (4, 10, 16, 27, 30, 40, 44, 49, 56, 61, 68, 76, 84):
        if abs(t - edge) < 0.32:
            p = ramp(t, edge - 0.32, 0.64)
            for delta, color in [(375, MINT), (300, BLUE), (0, WHITE)]:
                x = -3220 + 6350 * p + delta
                c.save()
                c.translate(x, 0)
                c.skew(-0.23, 0)
                box(c, 0, 0, 2200, 1080, 0, color)
                c.restore()
