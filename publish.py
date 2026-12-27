"""Publish queued Instagram posts through Instagram's official Graph API (free).

Queue format: queue/<id>/post.json + media files next to it.
post.json = {
  "account": "top1",                 # token secret = IG_TOKEN_<ACCOUNT upper>, e.g. IG_TOKEN_TOP1
  "ig_user_id": "17841480617597069", # optional, used if the token can't tell us
  "type": "REEL" | "CAROUSEL" | "IMAGE" | "STORY",
  "files": ["reel.mp4"] or ["01.png", "02.png", ...],   # in order
  "cover": "cover.png",              # optional, REEL only
  "caption": "...",                  # not used for STORY
  "publish_after": "2026-12-03T19:13:00-06:00",  # optional; post at or after this time
  "story_after": true                # optional; also share the cover / first image to Stories
}
After a post goes live: done/<id>/result.json gets the permalink and the media files are removed.
Failures are written to queue/<id>/error.txt and retried automatically with backoff (5/10/20/30/45 min, up to 6 tries;
from try 3 images are re-encoded smaller). Hosts are verified before Instagram sees them; the last-resort host is this
public repo on raw.githubusercontent.com. After 6 failures a GitHub issue is opened (GitHub emails the owner).
"""
import datetime as dt, json, os, pathlib, sys, time
import requests

API = "v25.0"
ROOT = pathlib.Path(__file__).parent
SECRETS = {k: v for k, v in os.environ.items() if k.startswith("IG_TOKEN_") and v}
# Accounts (Graph API v25.0, graph.facebook.com):
#   top1   -> @thetop1percent.ai  17841480617597069  (Meta app "Content Scheduler")      secret IG_TOKEN_TOP1
# Optional post.json "ai_label": true/false sets Instagram's AI info label (is_ai_generated).
# Default: on for every reel (our reels use an AI voice). Media rules: JPEG images (auto-converted), MP4 H.264/AAC,
# carousels 2-10 items cropped to the first item's shape, 50 posts per 24 h (we stop at 45).
MIN_GAP_MIN = 8  # never two posts on one account closer than this


def log(*a):
    print(*a, flush=True)


def token_for(account):
    t = SECRETS.get("IG_TOKEN_" + account.upper()) or os.environ.get("IG_TOKEN_" + account.upper())
    if not t:
        raise RuntimeError(f"secret IG_TOKEN_{account.upper()} is missing")
    return t


def resolve(token, ig_hint):
    """Find which Graph host this token works on, and the IG user id."""
    r = requests.get(f"https://graph.instagram.com/{API}/me", params={"fields": "user_id,username", "access_token": token}, timeout=30)
    if r.ok and r.json().get("user_id"):
        j = r.json(); return "https://graph.instagram.com", str(j["user_id"]), j.get("username")
    if ig_hint:
        r = requests.get(f"https://graph.facebook.com/{API}/{ig_hint}", params={"fields": "username", "access_token": token}, timeout=30)
        if r.ok:
            return "https://graph.facebook.com", ig_hint, r.json().get("username")
        log("graph.facebook.com check:", r.status_code, r.text[:300])
    raise RuntimeError("token not accepted by graph.instagram.com or graph.facebook.com")


def _litterbox(path):
    with open(path, "rb") as f:
        r = requests.post("https://litterbox.catbox.moe/resources/internals/api.php",
                          data={"reqtype": "fileupload", "time": "1h"}, files={"fileToUpload": f}, timeout=180)
    if r.ok and r.text.startswith("https://"):
        return r.text.strip()
    raise RuntimeError(f"litterbox {r.status_code} {r.text[:100]}")


def _tmpfiles(path):
    with open(path, "rb") as f:
        r = requests.post("https://tmpfiles.org/api/v1/upload", files={"file": f}, timeout=180)
    u = r.json()["data"]["url"]
    return u.replace("tmpfiles.org/", "tmpfiles.org/dl/", 1).replace("http://", "https://")


def _catbox(path):
    with open(path, "rb") as f:
        r = requests.post("https://catbox.moe/user/api.php", data={"reqtype": "fileupload"}, files={"fileToUpload": f}, timeout=180)
    if r.ok and r.text.startswith("https://"):
        return r.text.strip()
    raise RuntimeError(f"catbox {r.status_code} {r.text[:100]}")


def _freeimage(path):
    with open(path, "rb") as f:
        r = requests.post("https://freeimage.host/api/1/upload", data={"key": "6d207e02198a847aa98d0a2a901485a5", "format": "json"},
                          files={"source": f}, timeout=180)
    return r.json()["image"]["url"]


def _uguu(path):
    with open(path, "rb") as f:
        r = requests.post("https://uguu.se/upload", files={"files[]": f}, timeout=180)
    return r.json()["files"][0]["url"]


def _github_raw(path):
    """Last resort: this repo is public, so commit the file and serve it from raw.githubusercontent.com."""
    if not os.environ.get("GITHUB_ACTIONS"):
        raise RuntimeError("github raw host only inside Actions")
    import subprocess
    sh = lambda c: subprocess.run(c, shell=True, cwd=ROOT, capture_output=True, text=True)
    rel = pathlib.Path(path).resolve().relative_to(ROOT.resolve())
    sh('git config user.name publisher && git config user.email publisher@users.noreply.github.com')
    sh(f'git add -f "{rel}" && git commit -qm "media for upload"')
    for _ in range(3):
        sh("git pull --rebase -q")
        if sh("git push -q").returncode == 0:
            break
        time.sleep(5)
    sha = sh("git rev-parse HEAD").stdout.strip()
    repo = os.environ.get("GITHUB_REPOSITORY", "anubhavarya30/media-drop")
    return f"https://raw.githubusercontent.com/{repo}/{sha}/{rel.as_posix()}"


HOSTS = [_github_raw, _tmpfiles, _catbox, _litterbox, _freeimage, _uguu]  # Dec 20: raw first; the free hosts hang or fail and runs got killed mid-upload
if os.environ.get("FORCE_HOST"):  # testing: e.g. FORCE_HOST=_github_raw
    HOSTS = [h for h in HOSTS if h.__name__ == os.environ["FORCE_HOST"]]
MAGIC = {".jpg": b"\xff\xd8\xff", ".jpeg": b"\xff\xd8\xff", ".mp4": None, ".mov": None}


def verify_url(u, path):
    """Fetch the URL the way Instagram's crawler would; reject hosts that serve HTML, redirects to pages or the wrong bytes."""
    want = MAGIC.get(pathlib.Path(path).suffix.lower())
    r = requests.get(u, headers={"User-Agent": "facebookexternalhit/1.1"}, timeout=60, stream=True)
    head = next(r.iter_content(4096), b"")
    r.close()
    ctype = r.headers.get("content-type", "")
    if r.status_code != 200:
        raise RuntimeError(f"url check {r.status_code}")
    if "html" in ctype or "text/" in ctype:
        raise RuntimeError(f"url serves {ctype}, not media")
    if want and not head.startswith(want):
        raise RuntimeError(f"url bytes are not JPEG ({ctype})")
    return u


def public_urls(path):
    """Yield verified public URLs for a file, one host at a time (Instagram rejects some hosts)."""
    for h in HOSTS:
        try:
            yield verify_url(h(path), path)
        except Exception as e:
            log("host failed:", h.__name__, str(e)[:150])


def temp_url(path):
    for u in public_urls(path):
        return u
    raise RuntimeError("temp hosting failed on every host")


JPEG_PASS = 0  # raised by auto-recovery to re-encode smaller/safer


def set_jpeg_pass(n):
    global JPEG_PASS
    JPEG_PASS = n


def as_jpeg(path):
    """Instagram's API only takes JPEG. Always re-encode: baseline, sRGB, no metadata, <= 1440 px wide, < 8 MB."""
    path = pathlib.Path(path)
    from PIL import Image
    out = path.with_name(path.stem + "_ig.jpg")
    im = Image.open(path).convert("RGB")
    maxw = 1440 if JPEG_PASS == 0 else 1080
    if im.width > maxw:
        im = im.resize((maxw, round(im.height * maxw / im.width)), Image.LANCZOS)
    q = 92 if JPEG_PASS == 0 else 85
    while True:
        im.save(out, "JPEG", quality=q, optimize=True, progressive=False)
        if out.stat().st_size < 7_500_000 or q <= 60:
            return out
        q -= 8


def g_post(host, path, token, **params):
    params["access_token"] = token
    r = requests.post(f"{host}/{API}/{path}", data=params, timeout=120)
    if not r.ok:
        raise RuntimeError(f"POST {path} -> {r.status_code} {r.text[:500]}")
    return r.json()


def g_get(host, path, token, **params):
    params["access_token"] = token
    r = requests.get(f"{host}/{API}/{path}", params=params, timeout=60)
    if not r.ok:
        raise RuntimeError(f"GET {path} -> {r.status_code} {r.text[:500]}")
    return r.json()


def wait_ready(host, cid, token, minutes=10):
    for _ in range(minutes * 6):
        s = g_get(host, cid, token, fields="status_code,status")
        code = s.get("status_code")
        if code == "FINISHED":
            return
        if code in ("ERROR", "EXPIRED"):
            raise RuntimeError(f"container {cid} {code}: {s.get('status')}")
        time.sleep(10)
    raise RuntimeError(f"container {cid} not ready after {minutes} min")


def image_container(host, ig, token, path, minutes=3, **extra):
    """Create an image container, trying each public host until Instagram accepts one."""
    path = as_jpeg(path)
    errs = []
    for url in public_urls(path):
        try:
            cid = g_post(host, f"{ig}/media", token, image_url=url, **extra)["id"]
            wait_ready(host, cid, token, minutes)
            return cid
        except Exception as e:
            errs.append(str(e)[:200]); log("image attempt failed:", str(e)[:200])
    raise RuntimeError("image failed on every host: " + " | ".join(errs))


def video_container(host, ig, token, path, minutes=10, **extra):
    """Resumable upload straight to Instagram first; public-URL hosts as fallback."""
    errs = []
    try:
        c = g_post(host, f"{ig}/media", token, upload_type="resumable", **extra)
        size = os.path.getsize(path)
        with open(path, "rb") as f:
            r = requests.post(c.get("uri") or f"https://rupload.facebook.com/ig-api-upload/{API}/{c['id']}",
                              headers={"Authorization": f"OAuth {token}", "offset": "0", "file_size": str(size)},
                              data=f, timeout=600)
        if not r.ok:
            raise RuntimeError(f"resumable upload {r.status_code} {r.text[:300]}")
        wait_ready(host, c["id"], token, minutes)
        return c["id"]
    except Exception as e:
        errs.append(str(e)[:200]); log("resumable route failed:", str(e)[:200])
    for url in public_urls(path):
        try:
            cid = g_post(host, f"{ig}/media", token, video_url=url, **extra)["id"]
            wait_ready(host, cid, token, minutes)
            return cid
        except Exception as e:
            errs.append(str(e)[:200]); log("video_url attempt failed:", str(e)[:200])
    raise RuntimeError("video failed on every route: " + " | ".join(errs))


def wants_ai_label(post):
    """Instagram's AI info label (is_ai_generated=true). Default: on for reels (AI voice), off otherwise."""
    if "ai_label" in post:
        return bool(post["ai_label"])
    return post.get("type") == "REEL"


def with_ai_fallback(fn, ai, extra):
    """Try with the AI label; if Instagram rejects that parameter, post without it rather than miss the slot."""
    global AI_LABEL_USED
    if ai:
        try:
            r = fn(dict(extra, is_ai_generated="true"))
            AI_LABEL_USED = True
            return r
        except Exception as e:
            log("AI label rejected or failed, retrying without it:", str(e)[:200])
    AI_LABEL_USED = False
    return fn(extra)


AI_LABEL_USED = None


def quota_ok(host, ig, token):
    try:
        d = g_get(host, f"{ig}/content_publishing_limit", token, fields="quota_usage,config").get("data", [{}])[0]
        used = d.get("quota_usage", 0)
        log("publishing quota used in last 24h:", used)
        return used < 45
    except Exception as e:
        log("quota check skipped:", str(e)[:150])
        return True


def publish(item, post):
    token = token_for(post["account"])
    host, ig, username = resolve(token, post.get("ig_user_id"))
    log(f"account @{username} ({ig}) via {host}")
    kind = post["type"].upper()
    files = [item / f for f in post["files"]]
    cap = post.get("caption", "")
    ai = wants_ai_label(post)
    if not quota_ok(host, ig, token):
        raise RuntimeError("daily publishing quota nearly used (45 of 50); will retry next run")
    # Double-post guard: if a run was killed after media_publish but before saving result.json,
    # the same caption is already live. Record that post instead of publishing it again.
    mid = None
    if kind != "STORY" and cap:
        try:
            recent = g_get(host, f"{ig}/media", token, fields="id,caption,permalink,timestamp", limit=6).get("data", [])
            for m in recent:
                if (m.get("caption") or "").strip() == cap.strip():
                    mid = m["id"]
                    log("ALREADY LIVE (earlier run was cut off):", mid, m.get("permalink"))
                    break
        except Exception as e:
            log("duplicate check skipped:", str(e)[:150])
    if mid:
        cid = None
    elif kind == "REEL":
        extra = {"media_type": "REELS", "caption": cap, "share_to_feed": "true"}
        cid = None
        make = lambda e: video_container(host, ig, token, files[0], **e)
        if post.get("cover"):
            try:
                extra2 = dict(extra, cover_url=temp_url(as_jpeg(item / post["cover"])))
                cid = with_ai_fallback(make, ai, extra2)
            except Exception as e:
                log("with cover failed, retrying without cover:", str(e)[:200])
        if not cid:
            cid = with_ai_fallback(make, ai, extra)
    elif kind == "IMAGE":
        cid = with_ai_fallback(lambda e: image_container(host, ig, token, files[0], **e), ai, {"caption": cap})
    elif kind == "CAROUSEL":
        kids = []
        for f in files:
            if f.suffix.lower() in (".mp4", ".mov"):
                k = video_container(host, ig, token, f, media_type="VIDEO", is_carousel_item="true")
            else:
                k = image_container(host, ig, token, f, is_carousel_item="true")
            kids.append(k)
        cid = with_ai_fallback(lambda e: g_post(host, f"{ig}/media", token, **e)["id"], ai,
                               {"media_type": "CAROUSEL", "children": ",".join(kids), "caption": cap})
        wait_ready(host, cid, token, 3)
    elif kind == "STORY":
        f = files[0]
        if f.suffix.lower() in (".mp4", ".mov"):
            cid = video_container(host, ig, token, f, media_type="STORIES")
        else:
            cid = image_container(host, ig, token, f, media_type="STORIES")
    else:
        raise RuntimeError("unknown type " + kind)
    if not mid:
        mid = g_post(host, f"{ig}/media_publish", token, creation_id=cid)["id"]
    link = g_get(host, mid, token, fields="permalink").get("permalink", "")
    log("PUBLISHED", kind, mid, link)
    result = {"media_id": mid, "permalink": link, "published_at": dt.datetime.now(dt.timezone.utc).isoformat()}
    if post.get("story_after") and kind != "STORY":
        try:
            src = item / (post.get("story_file") or post.get("cover") or post["files"][0])
            if src.suffix.lower() in (".mp4", ".mov"):
                sid = video_container(host, ig, token, src, media_type="STORIES")
            else:
                sid = image_container(host, ig, token, src, media_type="STORIES")
            result["story_id"] = g_post(host, f"{ig}/media_publish", token, creation_id=sid)["id"]
        except Exception as e:
            result["story_error"] = str(e)[:300]
    return result


def save_progress(name):
    """Commit + push right after each post so other runs and tasks see it at once (only inside Actions)."""
    if not os.environ.get("GITHUB_ACTIONS"):
        return
    import subprocess
    sh = lambda c: subprocess.run(c, shell=True, cwd=ROOT, capture_output=True, text=True)
    sh('git config user.name publisher && git config user.email publisher@users.noreply.github.com')
    sh(f'git add -A && git commit -qm "posted {name}"')
    for _ in range(3):
        sh("git pull --rebase -q")
        if sh("git push -q").returncode == 0:
            return
        time.sleep(5)


def next_wait():
    """Seconds until the next queued post can go out, if that is within WAIT_MAX_MIN; else None."""
    now = dt.datetime.now(dt.timezone.utc)
    state_p = ROOT / "state.json"
    state = json.loads(state_p.read_text()) if state_p.exists() else {}
    best = None
    for item in (ROOT / "queue").glob("*/post.json"):
        if (item.parent / "tries").exists() and int((item.parent / "tries").read_text()) >= MAX_TRIES:
            continue
        post = json.loads(item.read_text())
        t = dt.datetime.fromisoformat(post["publish_after"]) if post.get("publish_after") else now
        ra = item.parent / "retry_after"
        if ra.exists():
            t = max(t, dt.datetime.fromisoformat(ra.read_text().strip()))
        last = state.get(post["account"])
        if last:
            t = max(t, dt.datetime.fromisoformat(last) + dt.timedelta(minutes=MIN_GAP_MIN))
        w = (t - now).total_seconds()
        best = w if best is None else min(best, w)
    if best is not None and best <= WAIT_MAX_MIN * 60:
        return max(best, 0) + 5
    return None


WAIT_MAX_MIN = 55
MAX_TRIES = 6
BACKOFF_MIN = [5, 10, 20, 30, 45]


def alert(title, body):
    """Open (or comment on) a GitHub issue so a person hears about it; GitHub emails the repo owner."""
    log("ALERT", title)
    if not os.environ.get("GITHUB_ACTIONS"):
        return
    import subprocess
    repo = os.environ.get("GITHUB_REPOSITORY", "anubhavarya30/media-drop")
    try:
        r = subprocess.run(["gh", "api", f"repos/{repo}/issues?state=open&per_page=100"], cwd=ROOT, capture_output=True, text=True)
        found = next((i["number"] for i in json.loads(r.stdout or "[]") if i.get("title") == title), None)
        if found:
            subprocess.run(["gh", "api", f"repos/{repo}/issues/{found}/comments", "-f", f"body={body}"], cwd=ROOT, capture_output=True)
        else:
            subprocess.run(["gh", "api", f"repos/{repo}/issues", "-f", f"title={title}", "-f", f"body={body}"], cwd=ROOT, capture_output=True)
    except Exception as e:
        log("alert failed:", e)


def main():
    end = time.time() + 62 * 60
    while True:
        main_once()
        w = next_wait()
        if w is None or time.time() + w > end:
            break
        log(f"next post due in {int(w)} s, waiting")
        time.sleep(w)


SLOTS = {"a_midnight": (0, 0), "b_morning": (7, 37), "c_afternoon": (13, 23), "d_evening": (19, 13)}
GRACE_MIN = 40


def watchdog():
    """If a slot's time passed GRACE_MIN ago and nothing was posted or queued for it, fill it from backup/ and alert."""
    from zoneinfo import ZoneInfo
    tz = ZoneInfo("America/Chicago")
    now = dt.datetime.now(tz)
    done = {p.name for p in (ROOT / "done").iterdir()} if (ROOT / "done").exists() else set()
    queued = {p.name for p in (ROOT / "queue").iterdir() if (p / "post.json").exists()} if (ROOT / "queue").exists() else set()
    for day in (now.date() - dt.timedelta(days=1), now.date()):
        for slot, (h, m) in SLOTS.items():
            due = dt.datetime(day.year, day.month, day.day, h, m, tzinfo=tz)
            late = (now - due).total_seconds() / 60
            if not (GRACE_MIN <= late <= 6 * 60):
                continue
            key = day.strftime("%Y%m%d") + slot
            if key in done or key in queued:
                continue
            backups = sorted(p for p in (ROOT / "backup").iterdir() if (p / "post.json").exists()) if (ROOT / "backup").exists() else []
            # a reel slot prefers a backup reel, a carousel slot a backup carousel
            want = "REEL" if slot in ("a_midnight", "d_evening") else "CAROUSEL"
            pick = next((b for b in backups if json.loads((b / "post.json").read_text()).get("type", "").upper() == want), None) \
                or (backups[0] if backups else None)
            if pick is None:
                alert(f"Missed slot {key}", f"Nothing was queued for {key} (due {due.isoformat()}) and the backup pool is empty.")
                continue
            dest = ROOT / "queue" / key
            pick.rename(dest)
            post = json.loads((dest / "post.json").read_text())
            post["publish_after"] = dt.datetime.now(dt.timezone.utc).isoformat()
            (dest / "post.json").write_text(json.dumps(post, indent=1))
            log(f"WATCHDOG: {key} was empty, filled from backup {pick.name}")
            alert(f"Slot {key} filled from backup", f"Nothing was queued for {key}, so the publisher posted backup `{pick.name}`. "
                  f"{len(backups) - 1} backups left.")
            queued.add(key)


def sync_repo():
    """Inside Actions: always work from the newest main, so a run never re-posts something another run already posted."""
    if not os.environ.get("GITHUB_ACTIONS"):
        return
    import subprocess
    subprocess.run("git stash -q; git pull --rebase -q origin main; git stash pop -q", shell=True, cwd=ROOT)


def slot_key(name):
    """20261204b_afternoon -> ('20261204', 'afternoon'); None for names without that shape."""
    import re
    m = re.match(r"^(\d{8})[a-z]?_(morning|afternoon|evening|midnight)", name)
    return (m.group(1), m.group(2)) if m else None


def already_done(name):
    if (ROOT / "done" / name / "result.json").exists():
        return True
    k = slot_key(name)  # one post per slot per day, whoever queued it
    if k:
        for d in (ROOT / "done").glob(f"{k[0]}*_{k[1]}*"):
            if (d / "result.json").exists() and slot_key(d.name) == k:
                log(name, "slot already posted as", d.name)
                return True
    return False


def main_once():
    sync_repo()
    try:
        watchdog()
    except Exception as e:
        log("watchdog error:", e)
    now = dt.datetime.now(dt.timezone.utc)
    state_p = ROOT / "state.json"
    state = json.loads(state_p.read_text()) if state_p.exists() else {}
    items = sorted(p for p in (ROOT / "queue").iterdir() if (p / "post.json").exists()) if (ROOT / "queue").exists() else []
    done_any = False
    for item in items:
        post = json.loads((item / "post.json").read_text())
        acct = post["account"]
        when = post.get("publish_after")
        if when and dt.datetime.fromisoformat(when) > now:
            continue
        last = state.get(acct)
        if last and (now - dt.datetime.fromisoformat(last)).total_seconds() < MIN_GAP_MIN * 60:
            log(f"{item.name}: waiting, last {acct} post was under {MIN_GAP_MIN} min ago")
            continue
        tries = int((item / "tries").read_text()) if (item / "tries").exists() else 0
        if tries >= MAX_TRIES:
            continue
        ra = item / "retry_after"
        if ra.exists() and dt.datetime.fromisoformat(ra.read_text().strip()) > now:
            continue
        set_jpeg_pass(1 if tries >= 2 else 0)
        sync_repo()
        if already_done(item.name) or not (item / "post.json").exists():
            log(item.name, "already posted by another run, skipping")
            continue
        log("==>", item.name)
        try:
            res = publish(item, post)
        except Exception as e:
            log("FAILED", item.name, e)
            tries += 1
            (item / "tries").write_text(str(tries))
            with open(item / "error.txt", "a") as ef:
                ef.write(f"{now.isoformat()} try {tries}: {e}\n")
            if tries < MAX_TRIES:
                back = BACKOFF_MIN[min(tries - 1, len(BACKOFF_MIN) - 1)]
                (item / "retry_after").write_text((now + dt.timedelta(minutes=back)).isoformat())
                log(f"auto-retry {item.name} in {back} min (try {tries + 1} of {MAX_TRIES})")
            else:
                (item / "retry_after").unlink(missing_ok=True)
                alert(f"Post {item.name} failed {MAX_TRIES} times", (item / "error.txt").read_text()[-3000:])
            done_any = True
            continue
        if tries:
            res["recovered_after_tries"] = tries
        dest = ROOT / "done" / item.name
        dest.mkdir(parents=True, exist_ok=True)
        (dest / "post.json").write_text(json.dumps(post, indent=1))
        (dest / "result.json").write_text(json.dumps(res, indent=1))
        for f in item.iterdir():
            f.unlink()
        item.rmdir()
        state[acct] = dt.datetime.now(dt.timezone.utc).isoformat()
        state_p.write_text(json.dumps(state, indent=1))
        save_progress(item.name)
        done_any = True
        now = dt.datetime.now(dt.timezone.utc)
    if not done_any:
        log("nothing due")


if __name__ == "__main__":
    if len(sys.argv) > 1 and sys.argv[1] == "probe":
        from PIL import Image
        pj = ROOT / "test" / "probe.jpg"
        pj.parent.mkdir(exist_ok=True)
        Image.new("RGB", (1080, 1350), (20, 20, 20)).save(pj, "JPEG")
        for h in HOSTS:
            try:
                u = h(str(pj))
                r = requests.get(u, headers={"User-Agent": "facebookexternalhit/1.1"}, timeout=60)
                line = f"{h.__name__} {u} {r.status_code} {r.headers.get('content-type')} {len(r.content)}"
            except Exception as e:
                line = f"{h.__name__} ERR {str(e)[:200]}"
            log("PROBE", line)
            with open(ROOT / "probe.txt", "a") as pf:
                pf.write(line + "\n")
    elif len(sys.argv) > 1 and sys.argv[1] == "dryrun":
        # Full test without publishing: containers are built and processed, then left unpublished (they expire in 24 h).
        lines = []
        def note(x):
            log("DRYRUN", x); lines.append(x)
        try:
            token = token_for("top1")
            host, ig, u = resolve(token, "17841480617597069")
            note(f"token ok -> @{u} via {host}, API {API}")
            note(f"quota ok: {quota_ok(host, ig, token)}")
            t = ROOT / "test"
            rid = with_ai_fallback(lambda e: video_container(host, ig, token, t / "dry.mp4", **e), True,
                                   {"media_type": "REELS", "caption": "dry run", "share_to_feed": "true"})
            st = g_get(host, rid, token, fields="status_code")
            note(f"reel container: {st.get('status_code')}, AI label accepted: {AI_LABEL_USED} (not published)")
            iid = image_container(host, ig, token, t / "dry.png", is_carousel_item="true")
            note(f"carousel image container: ready {bool(iid)} (not published)")
            sid = image_container(host, ig, token, t / "dry.png", media_type="STORIES")
            note(f"story image container: ready {bool(sid)} (not published)")
        except Exception as e:
            note("FAILED: " + str(e)[:400])
        (ROOT / "dryrun.txt").write_text("\n".join(lines) + "\n")
    elif len(sys.argv) > 1 and sys.argv[1] == "check":
        for k in SECRETS:
            if k.startswith("IG_TOKEN_"):
                try:
                    h, ig, u = resolve(SECRETS[k], "17841480617597069" if k == "IG_TOKEN_TOP1" else None)
                    log(k, "OK ->", "@" + str(u), ig, h)
                except Exception as e:
                    log(k, "FAILED:", e)
    else:
        main()
