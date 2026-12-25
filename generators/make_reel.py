"""Reel generator (1080x1920, 30fps) with Kokoro TTS voiceover (VOICE.txt, default af_heart).
usage: python3 make_reel.py spec.json out.mp4   -> also writes <out>_cover.png (as reel_cover.png in out dir)
spec themes:
  night:     {"theme":"night","hook":..,"points":[str,..],"cta":..,"badge":"MIDNIGHT TIP #027","bpm":84,"seed":27}
  editorial: {"theme":"editorial","accent":"coral","hook":..,"points":[{num,label,title,accent_word,sub,
              window:{name,heading,lines},say}],"cta":..,"cover_text":..}
Model files: ~/.cache/kokoro/kokoro-v1.0.onnx + voices-v1.0.bin (see generators/README.md)."""
import json, os, subprocess, sys, tempfile
import numpy as np
import soundfile as sf
from PIL import ImageDraw
from common import *

W, H, FPS, SR = 1080, 1920, 30, 24000
HERE = os.path.dirname(os.path.abspath(__file__))
KDIR = os.path.expanduser("~/.cache/kokoro")


def voice_name():
    p = os.path.join(HERE, "VOICE.txt")
    return open(p).read().strip() if os.path.exists(p) else "af_heart"


_K = None


def tts(text):
    global _K
    from kokoro_onnx import Kokoro
    if _K is None:
        _K = Kokoro(os.path.join(KDIR, "kokoro-v1.0.onnx"), os.path.join(KDIR, "voices-v1.0.bin"))
    a, sr = _K.create(text, voice=voice_name(), speed=1.0, lang="en-us")
    assert sr == SR
    return a.astype("float32")


def pad_music(seconds, bpm=90, seed=1):
    """Very soft evolving pad so the voice sits on top."""
    rng = np.random.default_rng(seed)
    t = np.arange(int(seconds * SR)) / SR
    roots = [220.0, 196.0, 174.61, 196.0]
    bar = 4 * 60.0 / bpm * 2
    out = np.zeros_like(t)
    for k, r in enumerate(roots * 100):
        s0 = k * bar
        if s0 > seconds:
            break
        m = (t >= s0) & (t < s0 + bar + 1.0)
        tt = t[m] - s0
        env = np.minimum(1, tt / 1.2) * np.minimum(1, np.maximum(0, (bar + 1.0 - tt) / 1.2))
        for mult in (1, 1.25, 1.5, 2):
            out[m] += env * np.sin(2 * np.pi * r * mult * tt + rng.uniform(0, 6)) * 0.25
    out = np.convolve(out, np.ones(200) / 200, mode="same")
    return (out / (np.abs(out).max() + 1e-9) * 0.06).astype("float32")


# ---------- scene drawing ----------

def badge(d, text, accent, y=150):
    f = sans(26, 600)
    tw = text_w(d, text.upper(), f) + 3 * len(text) + 90
    x = W / 2 - tw / 2
    d.rounded_rectangle([x, y, x + tw, y + 56], radius=28, outline=accent, width=2)
    tracked(d, (W / 2, y + 14), text, f, accent, spacing=3, anchor_center=True)


def hook_scene(spec, accent):
    img = background(W, H)
    d = ImageDraw.Draw(img)
    if spec.get("badge"):
        badge(d, spec["badge"], accent)
    else:
        fh = sans(28)
        d.text((W / 2 - text_w(d, HANDLE, fh) / 2, 160), HANDLE, font=fh, fill=GREY)
    words = spec["hook"].split()
    cut = max(1, len(words) - 2)
    main_, acc = " ".join(words[:cut]), " ".join(words[cut:])
    fb = fit_font(d, main_, "black", 100, W - 160, 4)
    fi = fit_font(d, acc, "serif_i", 130, W - 140, 2)
    hl, al = wrap(d, main_, fb, W - 160), wrap(d, acc, fi, W - 140)
    total = len(hl) * fb.size * 1.12 + len(al) * fi.size * 1.05
    y = H / 2 - total / 2 - 40
    for ln in hl:
        d.text((W / 2 - text_w(d, ln, fb) / 2, y), ln, font=fb, fill=WHITE)
        y += fb.size * 1.12
    for ln in al:
        d.text((W / 2 - text_w(d, ln, fi) / 2, y - 6), ln, font=fi, fill=accent)
        y += fi.size * 1.05
    return img


def night_point(spec, i, n, text, accent):
    img = background(W, H)
    d = ImageDraw.Draw(img)
    if spec.get("badge"):
        badge(d, spec["badge"], accent)
    f = fit_font(d, text, "black", 78, W - 180, 7, 40)
    lines = wrap(d, text, f, W - 180)
    lh = f.size * 1.22
    y = H / 2 - len(lines) * lh / 2
    tracked(d, (W / 2, y - 110), f"{i:02d} / {n:02d}", sans(26, 500), accent, spacing=6, anchor_center=True)
    for ln in lines:
        d.text((W / 2 - text_w(d, ln, f) / 2, y), ln, font=f, fill=WHITE)
        y += lh
    return img


def editorial_point(p, accent, reveal=None):
    img = background(W, H)
    d = ImageDraw.Draw(img)
    x0 = 80
    y = 330
    d.text((x0, y), p.get("num", ""), font=sans(30, 500), fill=accent)
    d.line([x0 + 54, y + 19, x0 + 150, y + 19], fill=(110, 106, 100), width=2)
    tracked(d, (x0 + 170, y + 2), p.get("label", ""), sans(25, 500), GREY, spacing=6)
    y = title_with_accent(d, x0, y + 60, p.get("title", ""), p.get("accent_word", ""), accent, W - 2 * x0, size=92)
    fs = sans(36)
    for ln in wrap(d, p.get("sub", ""), fs, W - 2 * x0):
        d.text((x0, y + 8), ln, font=fs, fill=(205, 201, 195))
        y += 50
    y += 50
    wd = p.get("window")
    total = 0
    if wd:
        _, total = window(img, x0, y, W - 2 * x0, wd.get("name", ""), "", wd.get("heading", ""),
                          wd.get("lines", []), accent, reveal=reveal, head_size=50, line_size=32)
    return img, total


def cta_scene(spec, accent):
    img = background(W, H)
    d = ImageDraw.Draw(img)
    x0 = 90
    t = spec.get("cta", "Follow for more")
    fb = fit_font(d, t, "black", 84, W - 2 * x0, 4)
    lines = wrap(d, t, fb, W - 2 * x0)
    y = H / 2 - len(lines) * fb.size * 1.15 / 2 - 60
    for ln in lines:
        d.text((x0, y), ln, font=fb, fill=WHITE)
        y += fb.size * 1.15
    fi = font("serif_i", 52)
    d.text((x0, y + 30), "Everything is in the caption.", font=fi, fill=accent)
    d.text((x0, H - 260), HANDLE, font=sans(32), fill=GREY)
    return img


# ---------- build ----------

def build(spec_path, out):
    spec = json.load(open(spec_path))
    accent = ACCENTS.get(spec.get("accent", "sky" if spec.get("theme") == "night" else "coral"), ACCENTS["sky"])
    theme = spec.get("theme", "night")
    tmp = tempfile.mkdtemp()
    segments = []  # (list of (png, seconds)), audio
    audio = []

    def add(frames, speech):
        a = tts(speech) if speech else np.zeros(int(SR * 1.0), "float32")
        dur = len(a) / SR + 0.55
        audio.append(np.concatenate([a, np.zeros(int(0.55 * SR), "float32")]))
        # distribute duration: frames given as list of (img, weight)
        tot = sum(wt for _, wt in frames)
        for img, wt in frames:
            p = os.path.join(tmp, f"f{len(segments):04d}.png")
            img.save(p)
            segments.append((p, dur * wt / tot))

    hook = hook_scene(spec, accent)
    add([(hook, 1)], spec["hook"])
    pts = spec["points"]
    for i, p in enumerate(pts, 1):
        if theme == "editorial" and isinstance(p, dict):
            _, total = editorial_point(p, accent, reveal=0)
            steps = 8
            frames = [(editorial_point(p, accent, reveal=int(total * k / steps))[0], 0.06) for k in range(steps)]
            frames.append((editorial_point(p, accent, reveal=None)[0], 1.0))
            add(frames, p.get("say") or f"{p.get('title','')} {p.get('accent_word','')}. {p.get('sub','')}")
        else:
            text = p if isinstance(p, str) else p.get("title", "")
            add([(night_point(spec, i, len(pts), text, accent), 1)], text)
    add([(cta_scene(spec, accent), 1)], spec.get("cta", ""))

    voice = np.concatenate(audio)
    music = pad_music(len(voice) / SR + 0.5, spec.get("bpm", 90), spec.get("seed", 1))[: len(voice)]
    mix = np.clip(voice * 0.95 + music, -1, 1)
    wav = os.path.join(tmp, "a.wav")
    sf.write(wav, mix, SR)
    lst = os.path.join(tmp, "list.txt")
    with open(lst, "w") as f:
        for p, dsec in segments:
            f.write(f"file '{p}'\nduration {dsec:.3f}\n")
        f.write(f"file '{segments[-1][0]}'\n")
    tmpout = out + ".tmp.mp4"
    subprocess.run(["ffmpeg", "-v", "error", "-y", "-f", "concat", "-safe", "0", "-i", lst, "-i", wav,
                    "-vf", f"fps={FPS},format=yuv420p", "-c:v", "libx264", "-preset", "veryfast", "-crf", "20",
                    "-c:a", "aac", "-b:a", "160k", "-shortest", "-movflags", "+faststart", tmpout], check=True)
    os.replace(tmpout, out)
    cov = os.path.join(os.path.dirname(os.path.abspath(out)), "reel_cover.png")
    hook.save(cov)
    print(out, f"{len(voice)/SR:.1f} s", os.path.getsize(out), "bytes cover:", cov)


if __name__ == "__main__":
    build(sys.argv[1], sys.argv[2])
