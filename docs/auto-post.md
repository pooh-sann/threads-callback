# Threads 自動投稿（ステップ3）

`posts/stock.json`（投稿ストック）から、GitHub Actions が **1日3回（日本時間 7:30 / 12:15 / 21:00）** 未投稿の1件を Threads に投稿します。投稿した記録は `posts/posted.json` に自動で残ります。

## 必要なもの

ステップ1（[setup-threads.md](setup-threads.md)）で Secrets に `THREADS_USER_ID` と `THREADS_ACCESS_TOKEN` を登録すれば動き出します。未登録のあいだは投稿せず、内容の表示だけします。

## 投稿ストックの形式（posts/stock.json）

```json
{
  "campaign": "launch_2026w52",
  "default_link": "https://otenki-techo-preview.nukuterasu.workers.dev/welcome",
  "default_link_mode": "reply",
  "default_reply_text": "生年月日だけで、あなたの7日間のお天気が見られます（登録なし）👇\n{link}",
  "posts": [
    { "id": "d01-am", "theme": "共感", "text": "本文（リンク込みで500文字まで）" },
    { "id": "d01-pm", "theme": "体験", "text": "…", "link_mode": "body", "not_before": "2026-12-22 12:00" }
  ]
}
```

| 項目 | 必須 | 意味 |
|---|---|---|
| `id` | ○ | 投稿ごとに一意。`d01-am` のように「何日目-時間帯」がおすすめ。計測の `utm_content` になります |
| `text` | ○ | 本文。改行は `\n`。500文字まで |
| `theme` |  | 投稿の型（共感／体験／豆知識など）。ふり返り用のメモ |
| `link` |  | この投稿だけ別のリンクにしたいとき。`null` 以外を書くと `default_link` より優先 |
| `link_mode` |  | `reply`（リンクは自分の返信に付ける・既定）／`body`（本文の `{link}` の位置か末尾）／`none`（リンクなし） |
| `reply_text` |  | `reply` のときの返信文。`{link}` の位置にURLが入ります |
| `not_before` |  | この日時（日本時間）より前は投稿しない。例 `2026-12-22 07:00` |
| `skip` |  | `true` で投稿しない（見本や保留用） |
| `campaign` |  | 投稿ごとに `utm_campaign` を変えたいとき |

並び順のとおりに、上から未投稿のものを1件ずつ出します。14日×3回＝42件で2週間分です。

## 計測（どの投稿から人が来たか）

リンクには自動で次の印が付きます。

```
?utm_source=threads&utm_medium=social&utm_campaign=<campaign>&utm_content=<投稿id>
```

サイト側でアクセス解析（例：Cloudflare Web Analytics や GA4）を入れておくと、`utm_content` ごとに訪問数が見られます。登録まで追うには、登録時に URL の `utm_content` を保存しておくと確実です（ステップ4で使います）。

## 手で動かす・確認する

- GitHub の「Actions」→「Threads 自動投稿」→「Run workflow」。`dry_run` にチェックが入っていると投稿せず、次に出る内容だけ表示します。チェックを外すとその場で1件投稿します。
- ストックを変更すると「投稿ストックの形式チェック」が自動で走り、文字数オーバーや id の重複を知らせます。
- 手元でも確認できます：`python scripts/threads_post.py --check`

## トークンの自動延長

長期トークンは60日で切れます。「Threads トークン延長」が毎週月曜に延長して Secrets を上書きします。そのために Secrets をもう1つ登録してください。

1. https://github.com/settings/personal-access-tokens/new を開く
2. Repository access で `threads-callback` だけを選ぶ
3. Permissions → Repository permissions → **Secrets** を「Read and write」にする
4. 作成したトークンを、このリポジトリの Secrets に `GH_SECRETS_TOKEN` という名前で登録

このトークンにも期限があります（最長1年）。期限が近づくと GitHub からメールが届くので作り直してください。

## 止めたいとき

「Actions」→「Threads 自動投稿」→ 右上「…」→「Disable workflow」。
