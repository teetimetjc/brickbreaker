#!/usr/bin/env python3
"""
One-time Facebook connect (run by workflow "Facebook connect (one time)").

Input: META_USER_TOKEN, a short-lived USER token from the Graph API Explorer with pages_show_list,
pages_read_engagement and pages_manage_posts, saved by Trevor as a temporary GitHub secret (never in chat).
Steps: short-lived user token -> long-lived user token (60 days) -> Page token for the No Brick Left Behind Page
(Page tokens made from a long-lived user token don't expire) -> data/facebook_token.enc (encrypted).
Prints only the Page name/id and the token's expiry, never the token.
"""
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
import requests  # noqa: E402

from publishers import facebook  # noqa: E402

PAGE_NAME = os.environ.get("META_PAGE_NAME", "No Brick Left Behind")


def main():
    app_id, secret = os.environ["META_APP_ID"].strip(), os.environ["META_APP_SECRET"].strip()
    short = os.environ.get("META_USER_TOKEN", "").strip()
    if not short:
        sys.exit("META_USER_TOKEN secret is empty - add it first (see the workflow description)")
    long_tok = facebook._check(requests.get(f"{facebook.GRAPH}/oauth/access_token", timeout=30, params={
        "grant_type": "fb_exchange_token", "client_id": app_id, "client_secret": secret,
        "fb_exchange_token": short}), "token exchange")["access_token"]
    pages = facebook._check(requests.get(f"{facebook.GRAPH}/me/accounts", timeout=30, params={
        "fields": "id,name,access_token,tasks", "access_token": long_tok}), "page list").get("data", [])
    print("Pages this login manages:", ", ".join(p["name"] for p in pages) or "none")
    page = next((p for p in pages if p["name"].strip().lower() == PAGE_NAME.lower()), None)
    if page is None and len(pages) == 1:
        page = pages[0]
    if page is None:
        sys.exit(f"Page '{PAGE_NAME}' not found - when logging in, make sure that Page is ticked")
    dbg = facebook._check(requests.get(f"{facebook.GRAPH}/debug_token", timeout=30, params={
        "input_token": page["access_token"], "access_token": f"{app_id}|{secret}"}), "token check").get("data", {})
    scopes = set(dbg.get("scopes", []))
    need = {"pages_show_list", "pages_read_engagement", "pages_manage_posts"}
    if need - scopes:
        sys.exit(f"Token is missing permissions: {', '.join(sorted(need - scopes))} - add them in the Explorer")
    print("read_insights (Reel stats):", "YES" if "read_insights" in scopes else "MISSING - add it in the Explorer")
    facebook.save_token({"page_id": page["id"], "page_name": page["name"], "page_token": page["access_token"]})
    exp = dbg.get("expires_at", 0)
    print(f"Connected Page '{page['name']}' ({page['id']}); token expires: {'never' if not exp else exp}")
    print(f"Page tasks: {', '.join(page.get('tasks', []))}")


if __name__ == "__main__":
    main()
