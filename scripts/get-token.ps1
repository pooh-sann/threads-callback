# Threads の認可コード(code)を長期アクセストークン(60日)に交換するスクリプト
# 使い方: PowerShell で  powershell -ExecutionPolicy Bypass -File .\scripts\get-token.ps1
# アプリシークレットとトークンはどこにも保存しません。画面に出たトークンを GitHub Secrets に貼ってください。

$RedirectUri = "https://pooh-sann.github.io/threads-callback/threads-callback.html"

$AppId  = Read-Host "Threads アプリID"
$Secure = Read-Host "Threads アプリシークレット" -AsSecureString
$Secret = [Runtime.InteropServices.Marshal]::PtrToStringAuto(
            [Runtime.InteropServices.Marshal]::SecureStringToBSTR($Secure))
$Code   = (Read-Host "コールバックページでコピーした code").Trim()
$Code   = $Code -replace '#_$', ''

try {
    $short = Invoke-RestMethod -Method Post -Uri "https://graph.threads.com/oauth/access_token" -Body @{
        client_id     = $AppId
        client_secret = $Secret
        code          = $Code
        grant_type    = "authorization_code"
        redirect_uri  = $RedirectUri
    }

    $long = Invoke-RestMethod -Method Get -Uri "https://graph.threads.com/access_token" -Body @{
        grant_type    = "th_exchange_token"
        client_secret = $Secret
        access_token  = $short.access_token
    }
} catch {
    Write-Host "失敗しました: $($_.ErrorDetails.Message)" -ForegroundColor Red
    Write-Host "code は1時間・1回限り有効です。もう一度認可ページを開いて code を取り直してください。"
    exit 1
}

$days = [math]::Round($long.expires_in / 86400)
Write-Host ""
Write-Host "成功しました。" -ForegroundColor Green
Write-Host "THREADS_USER_ID      = $($short.user_id)"
Write-Host "THREADS_ACCESS_TOKEN = $($long.access_token)"
Write-Host "(有効期限: 約 $days 日)"
Write-Host ""
Write-Host "この2つを GitHub の Settings > Secrets and variables > Actions に登録してください。"
