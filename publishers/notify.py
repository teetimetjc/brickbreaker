"""Pushover notification with the TikTok caption, sent right after a draft lands in the TikTok inbox
(drafts can't carry a caption), so Trevor can tap -> copy -> paste. Secrets PUSHOVER_TOKEN (app API token) and
PUSHOVER_USER (user key). Silently skipped when they're missing; never fails a post."""
import os


def configured():
    return bool(os.environ.get("PUSHOVER_TOKEN", "").strip() and os.environ.get("PUSHOVER_USER", "").strip())


def caption_ready(text, title="TikTok draft ready - caption"):
    if not configured() or not text:
        return False
    try:
        import requests
        r = requests.post("https://api.pushover.net/1/messages.json", timeout=20, data={
            "token": os.environ["PUSHOVER_TOKEN"].strip(), "user": os.environ["PUSHOVER_USER"].strip(),
            "title": title[:250], "message": text[:1024]})
        if r.status_code != 200:
            print(f"  pushover: HTTP {r.status_code} {r.text[:200]}")
        return r.status_code == 200
    except Exception as e:
        print(f"  pushover skipped: {e}")
        return False
