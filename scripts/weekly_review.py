#!/usr/bin/env python3
"""Threads 週次ふり返りレポート（ステップ4）

週に1回、Threads Insights API から投稿ごとの表示数・反応と、リンクごとのクリック数を取り、
反応の良い投稿の傾向と、月50人の有料登録ペースに届いているかをまとめます。

出力:
  reports/weekly/YYYY-MM-DD.md   人が読むレポート
  data/next-hints.json           次の投稿案づくり（ステップ2・3）に渡すヒント
  data/metrics/posts-YYYY-MM-DD.csv  その週に取った投稿ごとの数値（あとで比べる用）

環境変数:
  THREADS_USER_ID, THREADS_ACCESS_TOKEN  （GitHub Secrets）

使い方:
  python scripts/weekly_review.py            # API から取得
  python scripts/weekly_review.py --demo     # 架空データで動作確認（API不要）

標準ライブラリだけで動きます。
"""
from __future__ import annotations

import argparse
import csv
import json
import os
import random
import re
import sys
import urllib.error
import urllib.parse
import urllib.request
from collections import defaultdict
from datetime import date, datetime, timedelta, timezone
from pathlib import Path

API = "https://graph.threads.net/v1.0"
JST = timezone(timedelta(hours=9))
ROOT = Path(__file__).resolve().parent.parent
MEDIA_METRICS = ["views", "likes", "replies", "reposts", "quotes", "shares"]
MONTHLY_GOAL = 50  # 有料登録の目標（人/月）
URL_RE = re.compile(r"https?://[^\s）)」』】>\"']+")


# ---------------------------------------------------------------- API

class ThreadsClient:
    def __init__(self, user_id: str, token: str):
        self.user_id = user_id
        self.token = token

    def _get(self, path: str, params: dict) -> dict:
        params = {**params, "access_token": self.token}
        url = f"{API}/{path}?{urllib.parse.urlencode(params)}"
        try:
            with urllib.request.urlopen(url, timeout=30) as r:
                return json.load(r)
        except urllib.error.HTTPError as e:
            body = e.read().decode("utf-8", "replace")
            body = body.replace(self.token, "***")
            raise RuntimeError(f"Threads API {path}: HTTP {e.code} {body}") from None

    def posts(self, since: datetime, until: datetime) -> list[dict]:
        out, params = [], {
            "fields": "id,text,timestamp,permalink,media_type,is_quote_post",
            "since": int(since.timestamp()),
            "until": int(until.timestamp()),
            "limit": 100,
        }
        path = f"{self.user_id}/threads"
        while True:
            res = self._get(path, params)
            out += res.get("data", [])
            after = res.get("paging", {}).get("cursors", {}).get("after")
            if not after or not res.get("paging", {}).get("next"):
                return out
            params["after"] = after

    def media_insights(self, media_id: str) -> dict:
        try:
            res = self._get(f"{media_id}/insights", {"metric": ",".join(MEDIA_METRICS)})
        except RuntimeError as e:  # shares などが未対応のときは外して再試行
            print(f"warn: {e}; retrying without shares", file=sys.stderr)
            res = self._get(f"{media_id}/insights", {"metric": ",".join(MEDIA_METRICS[:-1])})
        vals = {m: 0 for m in MEDIA_METRICS}
        for item in res.get("data", []):
            v = item.get("values") or [{}]
            vals[item["name"]] = int(v[0].get("value", 0) or 0)
        return vals

    def user_insights(self, since: datetime, until: datetime) -> dict:
        span = {"since": int(since.timestamp()), "until": int(until.timestamp())}
        res = self._get(f"{self.user_id}/threads_insights",
                        {"metric": "views,clicks", **span})
        out = {"profile_views": 0, "clicks": {}}
        for item in res.get("data", []):
            if item["name"] == "views":
                out["profile_views"] = sum(int(v.get("value", 0)) for v in item.get("values", []))
            elif item["name"] == "clicks":
                for lv in item.get("link_total_values", []):
                    out["clicks"][lv["link_url"]] = out["clicks"].get(lv["link_url"], 0) + int(lv["value"])
        fc = self._get(f"{self.user_id}/threads_insights", {"metric": "followers_count"})
        for item in fc.get("data", []):
            if item["name"] == "followers_count":
                out["followers"] = int(item.get("total_value", {}).get("value", 0))
        return out


# ---------------------------------------------------------------- data helpers

def norm_url(u: str) -> str:
    """クリック集計とのつき合わせ用に URL をそろえる（末尾/・fragment を無視）。"""
    p = urllib.parse.urlsplit(u.strip())
    q = urllib.parse.urlencode(sorted(urllib.parse.parse_qsl(p.query)))
    return urllib.parse.urlunsplit((p.scheme.lower(), p.netloc.lower(), p.path.rstrip("/"), q, ""))


def read_csv(path: Path) -> list[dict]:
    if not path.exists():
        return []
    with path.open(encoding="utf-8-sig", newline="") as f:
        return [r for r in csv.DictReader(f) if any((v or "").strip() for v in r.values())]


def load_json(path: Path, default):
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except (FileNotFoundError, json.JSONDecodeError):
        return default


def load_meta() -> dict:
    """ステップ3の投稿記録から「計測の印」を読む。
    posts/posted.json : id, media_id, reply_media_id, permalink, posted_at, utm_content
    posts/stock.json  : 各投稿の theme（＝投稿の型）
    返り値は media_id と utm_content の両方から引ける辞書。"""
    stock = {p["id"]: p for p in load_json(ROOT / "posts" / "stock.json", {}).get("posts", [])}
    meta = {}
    for r in load_json(ROOT / "posts" / "posted.json", []):
        s = stock.get(r.get("id"), {})
        m = {"post_id": r.get("id"), "media_id": str(r.get("media_id") or ""),
             "reply_media_id": str(r.get("reply_media_id") or ""),
             "tag": r.get("utm_content") or r.get("id"), "type": s.get("theme", ""),
             "theme": s.get("theme", "")}
        for key in (m["media_id"], m["tag"]):
            if key:
                meta[key] = m
    return meta


def load_signups() -> list[tuple[date, int]]:
    """data/signups.csv : 列 date(YYYY-MM-DD), paid_new。手入力か、サービス側から書き出し。"""
    rows = []
    for r in read_csv(ROOT / "data" / "signups.csv"):
        try:
            rows.append((date.fromisoformat(r["date"].strip()), int(r.get("paid_new") or 0)))
        except (KeyError, ValueError):
            continue
    return rows


def utm_content(url: str) -> str | None:
    return dict(urllib.parse.parse_qsl(urllib.parse.urlsplit(url).query)).get("utm_content")


def attribute_clicks(posts: list[dict], clicks: dict, meta: dict) -> float:
    """ユーザー単位のリンククリックを投稿に割り当てる。
    1) リンクの utm_content → 投稿記録(posted.json) → media_id（返信にリンクを置く場合もこれで分かる）
    2) だめなら、そのリンクを本文に含む投稿（使い回しリンクは均等割り）"""
    by_media = {p["id"]: p for p in posts}
    owners = defaultdict(list)
    for p in posts:
        for u in URL_RE.findall(p.get("text") or ""):
            owners[norm_url(u)].append(p)
    for p in posts:
        p["clicks"] = 0.0
    unmatched = 0
    for url, n in clicks.items():
        m = meta.get(utm_content(url) or "")
        if m and m["media_id"] in by_media:
            by_media[m["media_id"]]["clicks"] += n
            continue
        own = owners.get(norm_url(url))
        if not own:
            unmatched += n
            continue
        for p in own:
            p["clicks"] += n / len(own)
    return unmatched


def tag_of(post: dict) -> str | None:
    for u in URL_RE.findall(post.get("text") or ""):
        if utm_content(u):
            return utm_content(u)
    return None


def enrich(posts: list[dict], meta: dict) -> None:
    for p in posts:
        ts = datetime.strptime(p["timestamp"], "%Y-%m-%dT%H:%M:%S%z").astimezone(JST)
        text = p.get("text") or ""
        m = meta.get(p["id"]) or meta.get(tag_of(p) or "") or {}
        p["jst"] = ts
        p["type"] = (m.get("type") or "").strip() or "未設定"
        p["theme"] = (m.get("theme") or "").strip()
        p["post_key"] = m.get("post_id") or ""
        p["slot"] = ("朝(5-10時)" if 5 <= ts.hour < 11 else "昼(11-16時)" if ts.hour < 17
                     else "夜(17-22時)" if ts.hour < 23 else "深夜")
        body = URL_RE.sub("", text)
        n = len(body.strip())
        p["length"] = "短い(〜100字)" if n <= 100 else "中(〜250字)" if n <= 250 else "長い(251字〜)"
        p["has_link"] = bool(URL_RE.search(text))
        p["question"] = "あり" if ("？" in body or "?" in body) else "なし"
        p["headline"] = body.strip().splitlines()[0].strip()[:40] if body.strip() else "(本文なし)"
        react = sum(p[k] for k in ("likes", "replies", "reposts", "quotes", "shares"))
        p["reactions"] = react
        p["eng_rate"] = react / p["views"] if p["views"] else 0.0
        p["ctr"] = p["clicks"] / p["views"] if p["views"] else 0.0
        # 並べ替え用スコア：集客が目的なのでクリックを重く見る
        p["score"] = p["views"] * 0.01 + react + p["clicks"] * 5


# ---------------------------------------------------------------- report

def pct(x: float) -> str:
    return f"{x * 100:.1f}%"


def group_table(posts: list[dict], key: str, label: str) -> tuple[str, list[dict]]:
    g = defaultdict(list)
    for p in posts:
        g[p[key]].append(p)
    rows = []
    for k, ps in g.items():
        v = sum(p["views"] for p in ps)
        rows.append({"key": str(k), "n": len(ps), "views": v / len(ps),
                     "eng": sum(p["reactions"] for p in ps) / v if v else 0,
                     "ctr": sum(p["clicks"] for p in ps) / v if v else 0})
    rows.sort(key=lambda r: (r["ctr"], r["eng"]), reverse=True)
    lines = [f"| {label} | 投稿数 | 平均表示 | 反応率 | クリック率 |", "|---|---:|---:|---:|---:|"]
    lines += [f"| {r['key']} | {r['n']} | {r['views']:.0f} | {pct(r['eng'])} | {pct(r['ctr'])} |" for r in rows]
    return "\n".join(lines), rows


def signup_pace(signups: list[tuple[date, int]], today: date) -> dict:
    def total(days: int) -> int:
        start = today - timedelta(days=days)
        return sum(n for d, n in signups if start <= d < today)
    month_start = today.replace(day=1)
    mtd = sum(n for d, n in signups if month_start <= d <= today)
    days_in_month = ((month_start + timedelta(days=32)).replace(day=1) - month_start).days
    return {
        "has_data": bool(signups),
        "last7": total(7),
        "last30": total(30),
        "mtd": mtd,
        "mtd_projection": round(mtd / max(today.day, 1) * days_in_month),
        "weekly_target": round(MONTHLY_GOAL * 7 / 30, 1),
    }


def hints(posts: list[dict], by: dict) -> dict:
    def best(rows, min_n=2):
        ok = [r for r in rows if r["n"] >= min_n] or rows
        return ok[0]["key"] if ok else None

    def worst(rows, min_n=2):
        ok = [r for r in rows if r["n"] >= min_n]
        return ok[-1]["key"] if len(ok) >= 2 else None

    top = sorted(posts, key=lambda p: p["score"], reverse=True)[:3]
    return {
        "best_type": best(by["type"]),
        "weak_type": worst(by["type"]),
        "best_slot": best(by["slot"]),
        "best_length": best(by["length"]),
        "question_helps": (lambda r: r.get("あり", 0) > r.get("なし", 0))(
            {x["key"]: x["eng"] for x in by["question"]}),
        "top_posts": [{"id": p["id"], "stock_id": p.get("post_key"), "headline": p["headline"], "type": p["type"],
                       "permalink": p.get("permalink")} for p in top],
    }


def build_report(posts: list[dict], user: dict, unmatched: float, signups: list, today: date,
                 week_start: date) -> tuple[str, dict]:
    week = [p for p in posts if p["jst"].date() >= week_start]
    tv = sum(p["views"] for p in week)
    tr = sum(p["reactions"] for p in week)
    tc = sum(p["clicks"] for p in week)
    week_clicks = sum(user["clicks"].values())
    pace = signup_pace(signups, today)

    L = [f"# Threads 週次ふり返り {week_start:%Y-%m-%d}〜{today - timedelta(days=1):%m-%d}", ""]
    L += ["## 今週のまとめ", "",
          f"- 投稿数: {len(week)}本",
          f"- 表示数: {tv:,}（1投稿平均 {tv / len(week):,.0f}）" if week else "- 表示数: 0",
          f"- 反応（いいね・返信・再投稿・引用・シェア）: {tr:,}（反応率 {pct(tr / tv) if tv else '-'}）",
          f"- リンククリック（直近7日）: {week_clicks:,}",
          f"- 今週の投稿についたクリック（投稿日以降の累計）: {tc:,.0f}",
          f"- プロフィール表示: {user.get('profile_views', 0):,}",
          f"- フォロワー: {user.get('followers', '-')}", ""]

    L += ["## 有料登録のペース（目標 月50人）", ""]
    if pace["has_data"]:
        ok = "届いています" if pace["last30"] >= MONTHLY_GOAL else "届いていません"
        L += [f"- 直近7日: {pace['last7']}人（週の目安 {pace['weekly_target']}人）",
              f"- 直近30日: {pace['last30']}人 → 月50人に{ok}",
              f"- 今月: {pace['mtd']}人（このままなら月末 {pace['mtd_projection']}人）"]
        if week_clicks:
            L.append(f"- 直近7日のクリック→有料登録: {pct(pace['last7'] / week_clicks)}")
    else:
        L.append("- `data/signups.csv` にまだ数字がありません（日付と有料登録数を入れると判定します）")
    L.append("")

    L += ["## 反応が良かった投稿（直近28日・クリック重視）", "",
          "| 順位 | 投稿日 | 型 | 冒頭 | 表示 | 反応率 | クリック |", "|---:|---|---|---|---:|---:|---:|"]
    ranked = sorted(posts, key=lambda p: p["score"], reverse=True)
    for i, p in enumerate(ranked[:5], 1):
        head = p["headline"].replace("|", "｜")
        link = f"[{head}]({p['permalink']})" if p.get("permalink") else head
        L.append(f"| {i} | {p['jst']:%m/%d %H時} | {p['type']} | {link} | {p['views']:,} | "
                 f"{pct(p['eng_rate'])} | {p['clicks']:.0f} |")
    if len(ranked) > 5:
        L += ["", "伸びなかった投稿:", ""]
        for p in ranked[-3:]:
            L.append(f"- {p['jst']:%m/%d} {p['type']}「{p['headline']}」 表示 {p['views']:,} / クリック {p['clicks']:.0f}")
    L.append("")

    by = {}
    L += ["## 傾向", ""]
    for key, label in (("type", "投稿の型"), ("slot", "時間帯"), ("length", "長さ"),
                       ("question", "問いかけあり")):
        table, by[key] = group_table(posts, key, label)
        L += [f"### {label}", "", table, ""]

    h = hints(posts, by)
    L += ["## 次の投稿案への反映", ""]
    if h["best_type"] and h["best_type"] != "未設定":
        L.append(f"- 「{h['best_type']}」の型を増やす")
    if h["weak_type"] and h["weak_type"] not in ("未設定", h["best_type"]):
        L.append(f"- 「{h['weak_type']}」の型は減らすか、書き方を変えて試す")
    if h["best_slot"]:
        L.append(f"- 投稿時間は {h['best_slot']} を中心にする")
    if h["best_length"]:
        L.append(f"- 長さは {h['best_length']} が反応しやすい")
    if len(by["question"]) == 2:
        L.append("- 問いかけを入れる" if h["question_helps"] else "- 問いかけは反応を増やしていない")
    if h["top_posts"]:
        L.append(f"- 一番反応が良かった「{h['top_posts'][0]['headline']}」の切り口で、言い回し違いを2本作る")
    if unmatched:
        L.append(f"- 投稿に割り当てできないクリックが {unmatched:.0f} 件あります（UTMなしのリンク、または28日より前の投稿）")
    L += ["", f"_サンプル数が少ないうちは傾向がぶれやすいです（集計対象 {len(posts)}本）。_", ""]
    h["pace"] = pace
    h["generated_at"] = today.isoformat()
    return "\n".join(L), h


# ---------------------------------------------------------------- demo data

def demo_posts(now: datetime) -> tuple[list[dict], dict]:
    rnd = random.Random(42)
    types = ["今日のお天気", "あるある共感", "手帳の使い方", "運気の豆知識"]
    posts, clicks = [], {}
    for i in range(24):
        ts = now - timedelta(days=rnd.uniform(0.5, 27), hours=rnd.choice([0, 5, 11]))
        t = types[i % 4]
        url = f"https://example.com/welcome?utm_source=threads&utm_content=demo{i:02d}"
        q = "？" if i % 3 == 0 else ""
        text = f"{t}の投稿サンプル{i}{q}\n" + "本文" * rnd.randint(10, 150) + f"\n{url}"
        base = {"今日のお天気": 900, "あるある共感": 1400, "手帳の使い方": 600, "運気の豆知識": 800}[t]
        views = int(base * rnd.uniform(0.5, 1.6))
        posts.append({"id": f"demo{i:02d}", "text": text, "timestamp": ts.strftime("%Y-%m-%dT%H:%M:%S%z"),
                      "permalink": "", "views": views, "likes": int(views * rnd.uniform(0.01, 0.05)),
                      "replies": rnd.randint(0, 6), "reposts": rnd.randint(0, 3), "quotes": 0, "shares": rnd.randint(0, 2)})
        clicks[url] = int(views * rnd.uniform(0.002, 0.02) * (2 if t == "今日のお天気" else 1))
    user = {"profile_views": 1234, "clicks": clicks, "followers": 321}
    meta = {f"demo{i:02d}": {"media_id": f"demo{i:02d}", "reply_media_id": "", "tag": f"demo{i:02d}",
                             "type": types[i % 4], "theme": types[i % 4]} for i in range(24)}
    return posts, user, meta


# ---------------------------------------------------------------- main

def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--demo", action="store_true", help="架空データで動かす（APIを呼ばない）")
    ap.add_argument("--lookback", type=int, default=28, help="傾向を見る日数（既定28日）")
    ap.add_argument("--out", default=None, help="レポートの出力先（既定 reports/weekly/日付.md）")
    args = ap.parse_args()

    now = datetime.now(JST)
    today = now.date()
    week_start = today - timedelta(days=7)
    since = datetime.combine(today - timedelta(days=args.lookback), datetime.min.time(), JST)
    week_since = datetime.combine(week_start, datetime.min.time(), JST)

    if args.demo:
        posts, user, meta = demo_posts(now)
    else:
        uid, tok = os.environ.get("THREADS_USER_ID"), os.environ.get("THREADS_ACCESS_TOKEN")
        if not uid or not tok:
            print("THREADS_USER_ID / THREADS_ACCESS_TOKEN が未設定のためスキップします", file=sys.stderr)
            return 0
        client = ThreadsClient(uid, tok)
        meta = load_meta()
        replies = {m["reply_media_id"] for m in meta.values() if m["reply_media_id"]}
        posts = [p for p in client.posts(since, now)
                 if p.get("media_type") != "REPOST_FACADE" and p["id"] not in replies]
        for p in posts:
            p.update(client.media_insights(p["id"]))
        # クリックはリンク単位の合計しか取れないため、28日分を取り投稿に割り当てる
        user = client.user_insights(since, now)
        week_user = client.user_insights(week_since, now)
        user["profile_views"] = week_user["profile_views"]
        user["week_clicks"] = week_user["clicks"]

    if not posts:
        print("対象期間に投稿がありません。レポートは作りません。")
        return 0

    unmatched = attribute_clicks(posts, user["clicks"], meta)
    enrich(posts, meta)
    report_user = {**user, "clicks": user.get("week_clicks", user["clicks"])}
    signups = load_signups()
    if args.demo and not signups:
        signups = [(today - timedelta(days=d), d % 3) for d in range(1, 31)]
    md, h = build_report(posts, report_user, unmatched, signups, today, week_start)

    out = Path(args.out) if args.out else ROOT / "reports" / "weekly" / f"{today:%Y-%m-%d}{'-demo' if args.demo else ''}.md"
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(md, encoding="utf-8")
    print(f"wrote {out}")
    if not args.demo:
        (ROOT / "data" / "next-hints.json").write_text(json.dumps(h, ensure_ascii=False, indent=2), encoding="utf-8")
        snap = ROOT / "data" / "metrics" / f"posts-{today:%Y-%m-%d}.csv"
        snap.parent.mkdir(parents=True, exist_ok=True)
        cols = ["id", "jst", "type", "theme", "headline", "views", "likes", "replies", "reposts",
                "quotes", "shares", "clicks", "eng_rate", "ctr", "permalink"]
        with snap.open("w", encoding="utf-8", newline="") as f:
            w = csv.DictWriter(f, fieldnames=cols, extrasaction="ignore")
            w.writeheader()
            for p in posts:
                w.writerow({**p, "jst": p["jst"].isoformat(timespec="minutes"),
                            "clicks": round(p["clicks"], 1), "eng_rate": round(p["eng_rate"], 4),
                            "ctr": round(p["ctr"], 4)})
    return 0


if __name__ == "__main__":
    sys.exit(main())
