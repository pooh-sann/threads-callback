# 週次ふり返り（ステップ4）

毎週月曜 9:00（日本時間）に GitHub Actions が動き、Threads の数字を集めてレポートを作ります。
手動で回すときは Actions →「Threads 週次ふり返り」→「Run workflow」。

## 取るデータ

| 何を | どこから | 単位 |
|---|---|---|
| 投稿一覧（本文・投稿日時・URL） | `GET /{user-id}/threads` | 直近28日 |
| 表示・いいね・返信・再投稿・引用・シェア | `GET /{media-id}/insights` | 投稿ごと（累計） |
| リンククリック | `GET /{user-id}/threads_insights?metric=clicks` | **リンクURLごと**の合計 |
| プロフィール表示・フォロワー数 | `GET /{user-id}/threads_insights` | アカウント |
| 有料登録数 | `data/signups.csv`（手入力 or サービスから書き出し） | 日ごと |

必要な権限：`threads_basic`, `threads_manage_insights`（ステップ1で付与済みの想定）。
Secrets：`THREADS_USER_ID`, `THREADS_ACCESS_TOKEN`。未設定なら何もせず終わります。

## 投稿ごとのクリックの見分け方

Threads はクリックを**投稿ごとではなくリンクURLごと**にしか返しません。そこでステップ3の自動投稿が付ける印を使います。

- 自動投稿のリンクには `utm_content=<投稿id>` が付く（`scripts/threads_post.py`）
- 投稿すると `posts/posted.json` に `id`, `media_id`, `reply_media_id`, `utm_content` が記録される
- 投稿の型は `posts/stock.json` の各投稿の `theme`

週次ふり返りは「クリックされたリンクの `utm_content` → `posted.json` → `media_id`」で投稿にクリックを割り当てます。リンクを返信に置く形（`link_mode: reply`）でも親の投稿に付きます。
手動投稿など印の無い投稿も集計されますが、型は「未設定」になり、クリックは本文にそのURLがあるときだけ割り当てます。

## 有料登録数の入れ方

`data/signups.csv` に日ごとの新規有料登録数を追記します（GitHub上で編集してコミットするだけ）。

```csv
date,paid_new
2026-12-20,2
```

サービス側（決済）から自動で書き出せるようになったら、そちらに置きかえます。

## 出力

- `reports/weekly/YYYY-MM-DD.md`：レポート本体（Actions の実行結果画面にも表示）
  - 今週のまとめ／有料登録ペース（直近7日・30日・今月の着地見込み、週の目安 11.7人）
  - 反応が良かった投稿 上位5本と伸びなかった3本（クリックを重視した並び）
  - 傾向：型・時間帯・長さ・問いかけの有無ごとの反応率とクリック率
  - 次の投稿案への反映（増やす型、時間帯、長さなど）
- `data/next-hints.json`：上の「次の投稿案への反映」を機械で読める形にしたもの。ステップ2・3で次の投稿案を作るときに読む
- `data/metrics/posts-YYYY-MM-DD.csv`：その週の投稿ごとの数値（週をまたいで比べる用）

見本：[reports/weekly/sample-demo.md](../reports/weekly/sample-demo.md)（架空データ）

## 指標の定義

- 反応率 =（いいね＋返信＋再投稿＋引用＋シェア）÷ 表示
- クリック率 = クリック ÷ 表示
- 並び順のスコア = 表示×0.01 ＋ 反応 ＋ クリック×5（集客が目的なのでクリックを重く）
- クリック→有料登録 = 直近7日の有料登録 ÷ 直近7日のクリック

## 動作確認

```
python scripts/weekly_review.py --demo
```

API を呼ばずに架空データでレポートを作ります。
