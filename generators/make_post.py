"""Editorial carousel generator.
usage: python3 make_post.py spec.json outdir
spec: {"type":"editorial","hook":..,"hook_accent":..,"accent":"sky","slides":[{label,title,accent_word,sub,
        window:{name,eyebrow,heading,lines},chips}],"cta":..}
writes slide_01.png (cover) .. slide_NN.png (cta) and story.png (1080x1920)."""
import json, os, sys
from PIL import ImageDraw
from common import *

W, H = 1080, 1350


def cover(spec, accent, w=W, h=H):
    img = background(w, h)
    d = ImageDraw.Draw(img)
    fh = sans(24)
    d.text((w / 2 - text_w(d, HANDLE, fh) / 2, 70), HANDLE, font=fh, fill=GREY)
    hook, acc = spec["hook"], spec.get("hook_accent", "")
    fb = fit_font(d, hook, "black", 96, w - 160, 3)
    fi = fit_font(d, acc, "serif_i", 130, w - 120, 2) if acc else None
    hl = wrap(d, hook, fb, w - 160)
    al = wrap(d, acc, fi, w - 120) if acc else []
    lh_b, lh_i = int(fb.size * 1.12), int(fi.size * 1.05) if fi else 0
    total = len(hl) * lh_b + len(al) * lh_i
    y = h / 2 - total / 2 - 20
    for ln in hl:
        d.text((w / 2 - text_w(d, ln, fb) / 2, y), ln, font=fb, fill=WHITE)
        y += lh_b
    for ln in al:
        d.text((w / 2 - text_w(d, ln, fi) / 2, y - 6), ln, font=fi, fill=accent)
        y += lh_i
    tracked(d, (w / 2, h - 110), "Swipe to discover  →", sans(22, 500), GREY, spacing=5, anchor_center=True)
    return img


def content(s, i, n, accent):
    img = background(W, H)
    d = ImageDraw.Draw(img)
    x0 = 70
    num = f"{i:02d}"
    fnum = sans(24, 500)
    d.text((x0, 82), num, font=fnum, fill=accent)
    d.line([x0 + 44, 97, x0 + 124, 97], fill=(110, 106, 100), width=2)
    tracked(d, (x0 + 140, 84), s.get("label", ""), sans(21, 500), GREY, spacing=6)
    y = title_with_accent(d, x0, 130, s.get("title", ""), s.get("accent_word", ""), accent, W - 2 * x0)
    fs = sans(31)
    for ln in wrap(d, s.get("sub", ""), fs, W - 2 * x0):
        d.text((x0, y + 6), ln, font=fs, fill=(205, 201, 195))
        y += 42
    y += 30
    wdw = s.get("window")
    if wdw:
        y, _ = window(img, x0, y, W - 2 * x0, wdw.get("name", ""), wdw.get("eyebrow", ""),
                      wdw.get("heading", ""), wdw.get("lines", []), accent)
        y += 28
    chips(img, x0, y, s.get("chips", []), accent)
    # progress + swipe
    seg, gap = 34, 10
    for k in range(n):
        xx = x0 + k * (seg + gap)
        d.line([xx, H - 80, xx + seg, H - 80], fill=accent if k == i else (80, 77, 74), width=3)
    sw = "Swipe  →"
    d.text((W - x0 - text_w(d, sw, sans(24)), H - 96), sw, font=sans(24), fill=GREY)
    return img


def cta(spec, accent):
    img = background(W, H)
    d = ImageDraw.Draw(img)
    x0 = 80
    fb = fit_font(d, spec.get("cta", "Save this for later."), "black", 76, W - 2 * x0, 3)
    y = 440
    for ln in wrap(d, spec.get("cta", "Save this for later."), fb, W - 2 * x0):
        d.text((x0, y), ln, font=fb, fill=WHITE)
        y += int(fb.size * 1.15)
    fi = font("serif_i", 44)
    for ln in wrap(d, "No 'comment for the link'. It's all in the caption.", fi, W - 2 * x0):
        d.text((x0, y + 20), ln, font=fi, fill=accent)
        y += 54
    d.text((x0, H - 120), HANDLE, font=sans(26), fill=GREY)
    return img


def main(spec_path, out):
    spec = json.load(open(spec_path))
    accent = ACCENTS.get(spec.get("accent", "sky"), ACCENTS["sky"])
    os.makedirs(out, exist_ok=True)
    slides = spec["slides"]
    n = len(slides) + 2
    imgs = [cover(spec, accent)] + [content(s, i + 1, n, accent) for i, s in enumerate(slides)] + [cta(spec, accent)]
    for k, im in enumerate(imgs, 1):
        im.save(os.path.join(out, f"slide_{k:02d}.png"))
    cover(spec, accent, 1080, 1920).save(os.path.join(out, "story.png"))
    print(out, len(imgs), "slides")


if __name__ == "__main__":
    main(sys.argv[1], sys.argv[2])
