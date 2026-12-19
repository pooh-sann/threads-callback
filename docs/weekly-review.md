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

## ステップ3（自動投稿）にお願いしたい「計測の印」

Threads はクリックを**投稿ごとではなくリンクURLごと**にしか返しません。投稿ごとのクリックを知るため：

1. 投稿に載せるリンクは投稿ごとに別のURLにする
   例：`https://…/welcome?utm_source=threads&utm_medium=social&utm_content=20261220-am`
2. 投稿したら `data/post-meta.csv` に1行追加する

```csv
post_id,tag,type,theme
18034567890123456,20261220-am,今日のお天気,冬至
```

- `post_id`：投稿APIが返すID（`tag` だけでもOK）
- `tag`：リンクの `utm_content`
- `type`：ステップ2で決めた投稿の型の名前
- `theme`：任意

印が無い投稿も集計はされますが、型が「未設定」になり、クリックが割り当てられない場合があります。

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
