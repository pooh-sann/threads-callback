# Threads 自動投稿の準備（ステップ1）

所要時間の目安：20〜30分。最後に「ユーザーID」と「長期アクセストークン」の2つが手に入れば完了です。

## 0. 事前に確認すること

- Threads のアカウントにログインできること（Instagram アカウントでログインする形です）
- Threads のプロフィールが **公開** になっていること（非公開だとトークンを延長できません）
- コールバックページが開けること：
  https://pooh-sann.github.io/threads-callback/threads-callback.html
  「Threads連携コードを受け取りました」と出ればOKです（「URLにcodeがありません」と出るのが正常です）。

## 1. Meta のアプリを作る

1. https://developers.facebook.com/apps を開き、Facebook アカウントでログインします（初回は開発者登録の画面が出ます）。
2. 「アプリを作成」を押します。
3. アプリ名は何でも構いません（例：`otenki-techo-poster`）。
4. ユースケースの選択で **「Threads APIにアクセス」(Access the Threads API)** を選びます。
5. ビジネスポートフォリオは「今はリンクしない」で進めて大丈夫です。
6. 作成を完了します。

## 2. 権限を追加する

1. 左のメニューの「ユースケース」→「Threads APIにアクセス」→「カスタマイズ」を開きます。
2. 次の権限の横にある「追加」を押します。
   - `threads_basic`（最初から入っています）
   - `threads_content_publish`（投稿に必要）
   - `threads_manage_insights`（表示数などの計測に必要）
   - `threads_read_replies` と `threads_manage_replies`（返信の確認・返信に使います。任意）

## 3. コールバックURLを登録する

同じ画面の「設定」で、次の3か所すべてに下のURLを入れて保存します。

```
https://pooh-sann.github.io/threads-callback/threads-callback.html
```

- コールバックURL（リダイレクトURI）
- アンインストールのコールバックURL
- 削除のコールバックURL

この画面に表示される **ThreadsアプリID** と **Threadsアプリシークレット** をメモしておきます（Facebook用のIDとは別物なので注意）。シークレットは人に見せないでください。

## 4. 自分をテスターに追加して承認する

1. 設定画面の「Threadsテスターを追加または削除」→「メンバーを追加」→「Threadsテスター」で、自分の Threads ユーザー名を追加します。
2. Threads アプリ（またはWeb版）で **設定 → アカウント → ウェブサイトのアクセス許可 → 招待** を開き、招待を承認します。

自分のアカウントに投稿するだけなら、アプリ審査は不要です（テスターはいつでも権限を許可できます）。

## 5. code を受け取る

次のURLの `ここにアプリID` を自分のThreadsアプリIDに書きかえて、ブラウザで開きます。

```
https://threads.com/oauth/authorize?client_id=ここにアプリID&redirect_uri=https://pooh-sann.github.io/threads-callback/threads-callback.html&scope=threads_basic,threads_content_publish,threads_manage_insights,threads_read_replies,threads_manage_replies&response_type=code
```

許可するとコールバックページに移動するので、「codeをコピー」を押します。**code は1時間・1回だけ有効**です。すぐ次に進んでください。

## 6. 長期トークンに交換する

このリポジトリをダウンロード（緑の「Code」→「Download ZIP」）して展開し、そのフォルダで PowerShell を開いて実行します。

```
powershell -ExecutionPolicy Bypass -File .\scripts\get-token.ps1
```

アプリID、シークレット、code を順に聞かれるので貼り付けます。成功すると `THREADS_USER_ID` と `THREADS_ACCESS_TOKEN` が表示されます。

## 7. GitHub に保存する

https://github.com/pooh-sann/threads-callback/settings/secrets/actions を開き、「New repository secret」で次を登録します。

| 名前 | 値 |
|---|---|
| `THREADS_USER_ID` | 表示されたユーザーID |
| `THREADS_ACCESS_TOKEN` | 表示されたトークン |
| `THREADS_APP_SECRET` | Threadsアプリシークレット（今は不要ですが後で使います） |

トークンやシークレットはチャットに貼らないでください。登録できたら「登録した」とだけ教えてもらえれば、次のステップに進みます。

## うまくいかないとき

- 「redirect_uri が一致しない」：手順3で登録したURLと完全に同じか（末尾に `/` が付いていないか）確認してください。
- 「code が無効」：code は1回しか使えません。手順5からやり直してください。
- 招待が見つからない：Threads の Web版（threads.com）の設定から探すと見つかりやすいです。

参考：[Threads API Get Started](https://developers.facebook.com/docs/threads/get-started)、[アクセストークン](https://developers.facebook.com/documentation/threads/get-started/get-access-tokens-and-permissions)、[長期トークン](https://developers.facebook.com/docs/threads/get-started/long-lived-tokens/)
