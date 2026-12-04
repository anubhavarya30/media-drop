"""Comment inbox + replies through Instagram's official API (instagram_manage_comments).

sync  : writes inbox/<account>.json with recent comments on our latest posts that we have not answered yet
         (runs at most once every SYNC_MIN minutes per account).
reply : sends every replies/<anything>.json = {"account":"top1","comment_id":"...","message":"..."}
         then moves it to replies_done/ with the result. Max MAX_REPLIES_PER_RUN per run, spaced out.
"""
import datetime as dt, json, os, pathlib, random, sys, time
import requests

API = "v25.0"
ROOT = pathlib.Path(__file__).parent
HOST = "https://graph.facebook.com"
IG_IDS = {"top1": "17841480617597069", "baddie": "17841409513574808"}
SYNC_MIN = 55
MAX_REPLIES_PER_RUN = 6


def log(*a):
    print(*a, flush=True)


def tok(acct):
    return os.environ.get("IG_TOKEN_" + acct.upper())


def get(path, token, **p):
    p["access_token"] = token
    r = requests.get(f"{HOST}/{API}/{path}", params=p, timeout=60)
    r.raise_for_status()
    return r.json()


def sync():
    st_p = ROOT / "comments_state.json"
    st = json.loads(st_p.read_text()) if st_p.exists() else {}
    now = dt.datetime.now(dt.timezone.utc)
    for acct, ig in IG_IDS.items():
        token = tok(acct)
        if not token:
            continue
        last = st.get(acct)
        if last and (now - dt.datetime.fromisoformat(last)).total_seconds() < SYNC_MIN * 60:
            continue
        me = get(ig, token, fields="username")["username"]
        media = get(f"{ig}/media", token, fields="id,permalink,caption,timestamp,comments_count", limit=12).get("data", [])
        inbox = []
        for m in media:
            if not m.get("comments_count"):
                continue
            cs = get(f"{m['id']}/comments", token, fields="id,text,username,timestamp,like_count,replies{username,text}", limit=50).get("data", [])
            for c in cs:
                if c.get("username") == me:
                    continue
                answered = any(r.get("username") == me for r in (c.get("replies") or {}).get("data", []))
                if answered:
                    continue
                inbox.append({"comment_id": c["id"], "username": c.get("username"), "text": c.get("text"),
                              "timestamp": c.get("timestamp"), "post": m.get("permalink"),
                              "post_caption_start": (m.get("caption") or "")[:160]})
        d = ROOT / "inbox"
        d.mkdir(exist_ok=True)
        (d / f"{acct}.json").write_text(json.dumps({"synced_at": now.isoformat(), "account": "@" + me,
                                                     "unanswered": inbox}, indent=1, ensure_ascii=False))
        st[acct] = now.isoformat()
        log(f"@{me}: {len(inbox)} unanswered comments")
    st_p.write_text(json.dumps(st, indent=1))


def reply():
    q = sorted((ROOT / "replies").glob("*.json")) if (ROOT / "replies").exists() else []
    done = ROOT / "replies_done"
    sent = 0
    for f in q:
        if sent >= MAX_REPLIES_PER_RUN:
            break
        job = json.loads(f.read_text())
        token = tok(job["account"])
        res = {}
        try:
            r = requests.post(f"{HOST}/{API}/{job['comment_id']}/replies",
                              data={"message": job["message"], "access_token": token}, timeout=60)
            res = r.json()
            log("reply", job["comment_id"], r.status_code)
        except Exception as e:
            res = {"error": str(e)[:300]}
        done.mkdir(exist_ok=True)
        job["result"] = res
        job["sent_at"] = dt.datetime.now(dt.timezone.utc).isoformat()
        (done / f.name).write_text(json.dumps(job, indent=1, ensure_ascii=False))
        f.unlink()
        sent += 1
        if "error" in res:
            msg = json.dumps(res)[:300]
            log("reply error:", msg)
            if "spam" in msg.lower() or "block" in msg.lower() or "limit" in msg.lower():
                break  # stop on any warning sign
        time.sleep(random.randint(40, 90))


if __name__ == "__main__":
    for step in (sys.argv[1:] or ["reply", "sync"]):
        try:
            {"sync": sync, "reply": reply}[step]()
        except Exception as e:
            log(step, "failed:", str(e)[:300])
