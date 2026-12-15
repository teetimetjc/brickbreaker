"""
Facebook publisher: posts each Short as a REEL on the "No Brick Left Behind" Facebook Page (Graph API video_reels:
start -> upload bytes to rupload.facebook.com -> finish with video_state=PUBLISHED). Posts as the Page, never as a
personal profile. A Development-mode Meta app may post to Pages its own admins manage without app review.

Secrets: META_APP_ID, META_APP_SECRET.
Token:   data/facebook_token.enc - the Page access token (made from a long-lived user token, so it does not
         expire), encrypted with a key derived from META_APP_SECRET. Created once by scripts/meta_connect.py.
"""
import base64
import hashlib
import json
import os
import time

HERE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
TOKEN_FILE = os.path.join(HERE, "data", "facebook_token.enc")
VERSION = os.environ.get("META_GRAPH_VERSION", "v27.0")
GRAPH = f"https://graph.facebook.com/{VERSION}"
KEYS = ("META_APP_ID", "META_APP_SECRET")


def paused():
    """config.json facebook.paused: true while the Meta app is unpublished (Development-mode Reels are hidden from
    everyone but the app's admins, so posting them is wasted)."""
    try:
        with open(os.path.join(HERE, "config.json")) as f:
            return bool(json.load(f).get("facebook", {}).get("paused"))
    except Exception:
        return False


def configured():
    if paused():
        return False
    return all(os.environ.get(k, "").strip() for k in KEYS) and os.path.exists(TOKEN_FILE)


def _fernet():
    from cryptography.fernet import Fernet
    secret = os.environ["META_APP_SECRET"].strip().encode()
    return Fernet(base64.urlsafe_b64encode(hashlib.sha256(b"nobrick-facebook:" + secret).digest()))


def save_token(tok):
    os.makedirs(os.path.dirname(TOKEN_FILE), exist_ok=True)
    with open(TOKEN_FILE, "wb") as f:
        f.write(_fernet().encrypt(json.dumps(tok).encode()))


def load_token():
    with open(TOKEN_FILE, "rb") as f:
        return json.loads(_fernet().decrypt(f.read()))


def _check(r, what):
    try:
        body = r.json()
    except ValueError:
        body = {"raw": r.text[:300]}
    if r.status_code >= 300 or "error" in body:
        err = body.get("error", body)
        msg = err.get("message", "") if isinstance(err, dict) else str(err)
        raise RuntimeError(f"Facebook {what} failed ({r.status_code}): {msg[:300]}")
    return body


def post(path, caption, settings):
    import requests
    tok = load_token()
    page, token = tok["page_id"], tok["page_token"]
    text = caption.get("text", "") if isinstance(caption, dict) else str(caption or "")
    start = _check(requests.post(f"{GRAPH}/{page}/video_reels", timeout=60,
                                 data={"upload_phase": "start", "access_token": token}), "reel start")
    vid, upload_url = start["video_id"], start["upload_url"]
    size = os.path.getsize(path)
    with open(path, "rb") as f:
        r = requests.post(upload_url, data=f, timeout=600, headers={
            "Authorization": f"OAuth {token}", "offset": "0", "file_size": str(size)})
    _check(r, "reel upload")
    _check(requests.post(f"{GRAPH}/{page}/video_reels", timeout=60, data={
        "upload_phase": "finish", "video_id": vid, "video_state": "PUBLISHED", "description": text,
        "access_token": token}), "reel finish")
    status = "processing"
    for _ in range(30):  # usually done in under a minute; the reel publishes on its own either way
        time.sleep(5)
        try:
            st = requests.get(f"{GRAPH}/{vid}", timeout=30,
                              params={"fields": "status", "access_token": token}).json().get("status", {})
        except Exception:
            continue
        status = st.get("video_status", status)
        if status in ("ready", "error") or (st.get("publishing_phase") or {}).get("status") == "complete":
            break
    if status == "error":
        raise RuntimeError(f"Facebook reel {vid} failed processing")
    return f"https://www.facebook.com/reel/{vid}"
