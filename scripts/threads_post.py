#!/usr/bin/env python3
"""投稿ストック (posts/stock.json) から未投稿の1件を選んで Threads に投稿する。

使い方:
  python scripts/threads_post.py --check     # ストックの形式チェックだけ（トークン不要）
  python scripts/threads_post.py --dry-run   # 次に投稿される1件を表示（投稿しない）
  python scripts/threads_post.py             # 投稿して posts/posted.json に記録

環境変数: THREADS_USER_ID, THREADS_ACCESS_TOKEN（GitHub Secrets から渡す）
外部ライブラリ不要（標準ライブラリのみ）。
"""
import argparse
import datetime as dt
import json
import os
import sys
import time
import urllib.error
import urllib.parse
import urllib.request
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
STOCK = ROOT / "posts" / "stock.json"
POSTED = ROOT / "posts" / "posted.json"
API = "https://graph.threads.net/v1.0"
JST = dt.timezone(dt.timedelta(hours=9))
MAX_CHARS = 500
LINK_MODES = {"body", "reply", "none"}
DEFAULT_UTM = {"utm_source": "threads", "utm_medium": "social"}


def now_jst():
    return dt.datetime.now(JST)


def load_json(path, default):
    if not path.exists():
        return default
    with path.open(encoding="utf-8") as f:
        return json.load(f)


def tagged_url(url, post, campaign):
    """リンクに UTM を付ける。utm_content=投稿ID なので、どの投稿から来たか分かる。"""
    parts = urllib.parse.urlsplit(url)
    query = dict(urllib.parse.parse_qsl(parts.query, keep_blank_values=True))
    query.update(DEFAULT_UTM)
    query["utm_campaign"] = post.get("campaign") or campaign
    query["utm_content"] = post["id"]
    return urllib.parse.urlunsplit(parts._replace(query=urllib.parse.urlencode(query)))


def render(post, stock):
    """(本文, 返信本文 or None) を返す。"""
    text = post["text"].strip()
    link = post.get("link")
    if link is None:
        link = stock.get("default_link")
    mode = post.get("link_mode") or stock.get("default_link_mode", "reply")
    if not link or mode == "none":
        return text.replace("{link}", "").strip(), None
    url = tagged_url(link, post, stock.get("campaign", "otenki"))
    if mode == "body":
        if "{link}" in text:
            return text.replace("{link}", url), None
        return f"{text}\n\n{url}", None
    reply = (post.get("reply_text") or stock.get("default_reply_text") or "{link}").strip()
    reply = reply.replace("{link}", url) if "{link}" in reply else f"{reply}\n{url}"
    return text.replace("{link}", "").strip(), reply


def parse_not_before(value):
    # "2026-12-22" または "2026-12-22 07:00"（日本時間）
    for fmt in ("%Y-%m-%d %H:%M", "%Y-%m-%dT%H:%M", "%Y-%m-%d"):
        try:
            return dt.datetime.strptime(value, fmt).replace(tzinfo=JST)
        except ValueError:
            pass
    raise ValueError(f"not_before の形式が不正です: {value!r}（例: 2026-12-22 07:00）")


def validate(stock):
    errors = []
    posts = stock.get("posts")
    if not isinstance(posts, list):
        return ["stock.json に posts の配列がありません"]
    seen = set()
    for i, p in enumerate(posts):
        where = f"posts[{i}]"
        pid = p.get("id")
        if not pid or not isinstance(pid, str):
            errors.append(f"{where}: id がありません")
            continue
        where = f"{where} (id={pid})"
        if pid in seen:
            errors.append(f"{where}: id が重複しています")
        seen.add(pid)
        if not str(p.get("text", "")).strip():
            errors.append(f"{where}: text が空です")
            continue
        mode = p.get("link_mode") or stock.get("default_link_mode", "reply")
        if mode not in LINK_MODES:
            errors.append(f"{where}: link_mode は body / reply / none のどれかにしてください")
            continue
        if p.get("not_before"):
            try:
                parse_not_before(p["not_before"])
            except ValueError as e:
                errors.append(f"{where}: {e}")
        body, reply = render(p, stock)
        if len(body) > MAX_CHARS:
            errors.append(f"{where}: 本文が {len(body)} 文字です（上限 {MAX_CHARS}、リンク込み）")
        if reply and len(reply) > MAX_CHARS:
            errors.append(f"{where}: 返信が {len(reply)} 文字です（上限 {MAX_CHARS}）")
    return errors


def save(posted):
    POSTED.write_text(json.dumps(posted, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")


def pick_next(stock, posted):
    done = {r["id"] for r in posted}
    now = now_jst()
    for p in stock["posts"]:
        if p["id"] in done or p.get("skip"):
            continue
        if p.get("not_before") and parse_not_before(p["not_before"]) > now:
            continue
        return p
    return None


def api(method, path, params, token):
    params = dict(params, access_token=token)
    data = urllib.parse.urlencode(params).encode()
    url = f"{API}/{path}"
    if method == "GET":
        req = urllib.request.Request(f"{url}?{data.decode()}")
    else:
        req = urllib.request.Request(url, data=data, method=method)
    try:
        with urllib.request.urlopen(req, timeout=60) as res:
            return json.load(res)
    except urllib.error.HTTPError as e:
        body = e.read().decode(errors="replace").replace(token, "***")
        raise SystemExit(f"Threads API エラー {e.code} ({path}): {body}") from None


def publish(user_id, token, text, reply_to=None):
    params = {"media_type": "TEXT", "text": text}
    if reply_to:
        params["reply_to_id"] = reply_to
    container = api("POST", f"{user_id}/threads", params, token)["id"]
    time.sleep(5)  # コンテナの準備待ち
    for attempt in range(3):
        try:
            return api("POST", f"{user_id}/threads_publish", {"creation_id": container}, token)["id"]
        except SystemExit:
            if attempt == 2:
                raise
            time.sleep(15)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--check", action="store_true", help="形式チェックのみ")
    ap.add_argument("--dry-run", action="store_true", help="投稿せず次の1件を表示")
    args = ap.parse_args()

    stock = load_json(STOCK, {"posts": []})
    errors = validate(stock)
    if errors:
        print("ストックに問題があります:")
        for e in errors:
            print(" -", e)
        sys.exit(1)
    posted = load_json(POSTED, [])
    remaining = sum(1 for p in stock["posts"] if p["id"] not in {r["id"] for r in posted} and not p.get("skip"))
    print(f"ストックOK: 全{len(stock['posts'])}件 / 未投稿 {remaining}件")
    if args.check:
        return

    post = pick_next(stock, posted)
    if not post:
        print("今投稿できるストックがありません（全部投稿済み、または not_before 前）。")
        if remaining == 0:
            print("::warning::投稿ストックが空です。posts/stock.json に追加してください。")
        return
    body, reply = render(post, stock)
    print(f"--- 投稿 {post['id']} ---\n{body}")
    if reply:
        print(f"--- 返信 ---\n{reply}")
    if remaining <= 6:
        print(f"::warning::未投稿のストックが残り{remaining}件です。")
    if args.dry_run:
        return

    user_id = os.environ.get("THREADS_USER_ID")
    token = os.environ.get("THREADS_ACCESS_TOKEN")
    if not user_id or not token:
        raise SystemExit("THREADS_USER_ID / THREADS_ACCESS_TOKEN が設定されていません（GitHub Secrets を確認）")

    media_id = publish(user_id, token, body)
    record = {
        "id": post["id"],
        "media_id": media_id,
        "reply_media_id": None,
        "permalink": None,
        "posted_at": now_jst().isoformat(timespec="seconds"),
        "utm_content": post["id"],
    }
    posted.append(record)
    save(posted)  # 返信で失敗しても同じ投稿を二重に出さないよう、先に記録する
    if reply:
        time.sleep(10)
        record["reply_media_id"] = publish(user_id, token, reply, reply_to=media_id)
    permalink = record["permalink"] = api("GET", media_id, {"fields": "permalink"}, token).get("permalink")
    save(posted)
    print(f"投稿しました: {permalink}")


if __name__ == "__main__":
    main()
