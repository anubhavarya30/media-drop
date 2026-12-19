"""Shared drawing helpers for @thetop1percent.ai posts and reels (Pillow only)."""
import os
from PIL import Image, ImageDraw, ImageFont

HERE = os.path.dirname(os.path.abspath(__file__))
F = os.path.join(HERE, "fonts")
HANDLE = "@thetop1percent.ai"

ACCENTS = {
    "coral": (255, 112, 92), "sky": (122, 167, 255), "amber": (240, 166, 58),
    "mint": (94, 214, 160), "lilac": (172, 140, 255),
}
WHITE = (245, 242, 236)
GREY = (170, 166, 160)
CREAM = (245, 240, 230)
INK = (28, 26, 24)
INK2 = (90, 86, 80)


def font(kind, size):
    path = {
        "black": "ArchivoBlack-Regular.ttf",
        "serif_i": "InstrumentSerif-Italic.ttf",
        "serif": "DMSerifDisplay-Regular.ttf",
        "sans": "SpaceGrotesk.ttf",
    }[kind]
    f = ImageFont.truetype(os.path.join(F, path), size)
    if kind == "sans":
        try:
            f.set_variation_by_axes([400])
        except Exception:
            pass
    return f


def sans(size, weight=400):
    f = ImageFont.truetype(os.path.join(F, "SpaceGrotesk.ttf"), size)
    try:
        f.set_variation_by_axes([weight])
    except Exception:
        pass
    return f


def background(w, h):
    """Near-black with soft vertical stripes (curtain look)."""
    import numpy as np
    x = np.arange(w)
    stripe = 10 + 6 * (0.5 + 0.5 * np.sin(x / w * 2 * np.pi * 9))
    col = np.clip(stripe, 0, 255).astype("uint8")
    arr = np.zeros((h, w, 3), dtype="uint8")
    arr[:, :, 0] = col + 4
    arr[:, :, 1] = col + 2
    arr[:, :, 2] = col
    # vignette top/bottom
    y = np.linspace(-1, 1, h)[:, None]
    v = (1 - 0.35 * y ** 2)
    arr = (arr * v[:, :, None]).astype("uint8")
    return Image.fromarray(arr, "RGB")


def text_w(draw, s, f):
    b = draw.textbbox((0, 0), s, font=f)
    return b[2] - b[0]


def wrap(draw, text, f, maxw):
    words = text.split()
    lines, cur = [], ""
    for wd in words:
        t = (cur + " " + wd).strip()
        if text_w(draw, t, f) <= maxw or not cur:
            cur = t
        else:
            lines.append(cur)
            cur = wd
    if cur:
        lines.append(cur)
    return lines


def fit_font(draw, text, kind, start, maxw, max_lines, min_size=28):
    size = start
    while size > min_size:
        f = font(kind, size)
        if len(wrap(draw, text, f, maxw)) <= max_lines and all(
            text_w(draw, ln, f) <= maxw for ln in wrap(draw, text, f, maxw)
        ):
            return f
        size -= 4
    return font(kind, min_size)


def tracked(draw, xy, s, f, fill, spacing=6, anchor_center=False):
    s = s.upper()
    widths = [text_w(draw, ch, f) for ch in s]
    total = sum(widths) + spacing * (len(s) - 1)
    x, y = xy
    if anchor_center:
        x = x - total / 2
    for ch, cw in zip(s, widths):
        draw.text((x, y), ch, font=f, fill=fill)
        x += cw + spacing
    return total


def title_with_accent(draw, x, y, title, accent_word, accent, maxw, size=84, center=False):
    """Bold sans title followed by an italic serif accent word; wraps as needed. Returns bottom y."""
    fb = font("black", size)
    fi = font("serif_i", int(size * 1.12))
    # tokens with style
    toks = [(w, "b") for w in title.split()] + [(w, "i") for w in (accent_word or "").split()]
    # shrink until fits in <=2 lines
    while True:
        lines, cur, curw = [], [], 0
        for w, st in toks:
            f = fb if st == "b" else fi
            ww = text_w(draw, w, f)
            sp = text_w(draw, " ", fb)
            add = ww if not cur else sp + ww
            if cur and curw + add > maxw:
                lines.append(cur)
                cur, curw = [(w, st, ww)], ww
            else:
                cur.append((w, st, ww))
                curw += add
        if cur:
            lines.append(cur)
        if len(lines) <= 2 or size <= 48:
            break
        size -= 6
        fb = font("black", size)
        fi = font("serif_i", int(size * 1.12))
    lh = int(size * 1.15)
    sp = text_w(draw, " ", fb)
    for ln in lines:
        lw = sum(t[2] for t in ln) + sp * (len(ln) - 1)
        xx = x - lw / 2 if center else x
        for w, st, ww in ln:
            if st == "b":
                draw.text((xx, y), w, font=fb, fill=WHITE)
            else:
                draw.text((xx, y - int(size * 0.08)), w, font=fi, fill=accent)
            xx += ww + sp
        y += lh
    return y


def window(img, x, y, w, name, eyebrow, heading, lines, accent, reveal=None, head_size=44, line_size=27):
    """Cream app window with a dark title bar. reveal = number of chars of body lines to show (typing)."""
    d = ImageDraw.Draw(img)
    bar = 46
    fh = font("serif", head_size)
    fl = sans(line_size)
    fe = sans(19, 500)
    pad = 38
    inner = w - 2 * pad
    head_lines = wrap(d, heading, fh, inner)
    body = []
    for ln in lines:
        body += wrap(d, ln, fl, inner) or [""]
    h = bar + pad + (30 if eyebrow else 0) + len(head_lines) * int(head_size * 1.18) + 22 + len(body) * int(line_size * 1.55) + pad
    d.rounded_rectangle([x, y, x + w, y + h], radius=14, fill=CREAM)
    d.rounded_rectangle([x, y, x + w, y + bar + 14], radius=14, fill=(26, 25, 24))
    d.rectangle([x, y + bar, x + w, y + bar + 14], fill=CREAM)
    for i, c in enumerate([(255, 95, 86), (255, 189, 46), (130, 128, 125)]):
        d.ellipse([x + 22 + i * 22, y + 17, x + 34 + i * 22, y + 29], fill=c)
    fn = sans(19)
    label = f"{name} · preview"
    d.text((x + w / 2 - text_w(d, label, fn) / 2, y + 12), label, font=fn, fill=(170, 166, 160))
    cy = y + bar + pad
    if eyebrow:
        tracked(d, (x + pad, cy), eyebrow, fe, INK2, spacing=5)
        cy += 30
    for hl in head_lines:
        d.text((x + pad, cy), hl, font=fh, fill=INK)
        cy += int(head_size * 1.18)
    # underline under heading
    uw = min(inner, max(text_w(d, hl, fh) for hl in head_lines))
    d.line([x + pad, cy + 2, x + pad + uw * 0.55, cy + 2], fill=accent, width=3)
    cy += 22
    shown = 10 ** 9 if reveal is None else reveal
    for bl in body:
        if shown <= 0:
            break
        t = bl[:shown]
        d.text((x + pad, cy), t, font=fl, fill=INK2)
        shown -= len(bl)
        cy += int(line_size * 1.55)
    return y + h, sum(len(b) for b in body)


def chips(img, x, y, items, accent):
    d = ImageDraw.Draw(img)
    f = sans(22)
    for it in items or []:
        tw = text_w(d, it, f)
        w = tw + 52
        d.rounded_rectangle([x, y, x + w, y + 44], radius=22, outline=(90, 86, 82), width=2, fill=(22, 21, 20))
        d.ellipse([x + 16, y + 19, x + 23, y + 26], fill=accent)
        d.text((x + 32, y + 9), it, font=f, fill=(220, 216, 210))
        x += w + 12
