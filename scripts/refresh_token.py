#!/usr/bin/env python3
"""Threads の長期トークン（60日有効）を延長し、新しいトークンを標準出力に出す。

環境変数 THREADS_ACCESS_TOKEN を読む。出力はワークフロー内で直接
GitHub Secrets に書き戻すためのもので、ログには出さない。
"""
import json
import os
import sys
import urllib.error
import urllib.parse
import urllib.request

token = os.environ.get("THREADS_ACCESS_TOKEN")
if not token:
    sys.exit("THREADS_ACCESS_TOKEN がありません")
url = "https://graph.threads.net/refresh_access_token?" + urllib.parse.urlencode(
    {"grant_type": "th_refresh_token", "access_token": token}
)
try:
    with urllib.request.urlopen(url, timeout=60) as res:
        data = json.load(res)
except urllib.error.HTTPError as e:
    sys.exit(f"延長に失敗しました {e.code}: {e.read().decode(errors='replace').replace(token, '***')}")
days = int(data.get("expires_in", 0)) // 86400
print(f"延長OK（あと約{days}日有効）", file=sys.stderr)
sys.stdout.write(data["access_token"])
