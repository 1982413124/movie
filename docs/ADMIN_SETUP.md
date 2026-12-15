# 管理システムの起動と運用

## 起動

[初回準備](../README.md)を済ませ、Windows の `movie` 直下で `npm run dev` を実行します。管理者は [管理ログイン](http://127.0.0.1:3000/admin/login) を直接開いてください。一般画面に管理者へのリンクはありません。

初回とマイグレーション定義の変更時にローカルDBへ自動適用します。起動後、別の PowerShell で `npm run manage -- check-db` を実行すると、スキーマの適用状況と画像参照を確認できます。明示的な再適用には `npm run manage -- migrate` を使います。

既存行を残して管理者用カラム・テーブルを追加し、従来の商品12件・券種4件のうち不足分だけを一度取り込みます。既存の価格は上書きしません。既存movie-001の空の画像パスには従来使用していた画像を引き継ぎます。上映日・公開日・あらすじは推測して補完しません。

## 開発用ログイン

`npm run dev` で[共通の管理者と一般会員](../README.md#開発用ログイン)を自動作成します。共通アカウントを使う場合、以下のパスワード設定は不要です。

## 個別の管理者を作成する場合

- メール: admin@halcinema.example
- 表示名: HAL CINEMA管理者

指定されたアカウントを準備します。パスワードは次のスクリプトでローカル入力してください。起動中のローカルDBを確認してからパスワード入力へ進みます。入力中の文字は表示されません。

```powershell
.\scripts\Set-AdminPassword.ps1
```

12文字以上を2回入力します。パスワードはハッシュで保存し、以前の管理者セッションは失効します。作成・再設定の共通コマンドは次のとおりです。

```powershell
npm run manage -- admin --email 'admin@halcinema.example' --name 'HAL CINEMA管理者'
```

prepare-adminコマンドは、未作成の場合だけアカウントを準備します。ランダムな不明パスワードのハッシュで初期化し、元の値は保存・表示しません。既存アカウントのパスワードは変更しません。

## 定期処理

`npm run dev` が `operations-worker` と送信停止中の `mail-worker` を起動します。

- 起動時と処理終了の1時間後に会員ランクと特典を再計算します。単発で実行する場合は `npm run manage -- refresh-memberships` を使います。
- TMDbを設定すると、[定期同期](MOVIE_DETAILS.md)が有効になります。対象は管理者が取り込んだ作品のうち、自動同期が有効で期限を迎えたものだけです。

## TMDb

映画検索と取込には [API Read Access Token](https://developer.themoviedb.org/docs/authentication-application) を使います。Windows の PowerShell で次を実行し、入力待ちになったらトークン本体だけを貼り付けます。先頭の `Bearer ` や API Key は不要です。

```powershell
$s = Read-Host 'TMDb API Read Access Token' -AsSecureString
try {
    [Environment]::SetEnvironmentVariable('TMDB_READ_TOKEN', [System.Net.NetworkCredential]::new('', $s).Password, 'User')
} finally {
    $s.Dispose()
    Remove-Variable s
}
```

入力内容は表示されません。保存先はWindowsのユーザー環境変数で、同一ユーザーのプロセスから読み取れます。リポジトリのファイル、フロントエンドの設定、チャット、ログに値を記載しないでください。

1. 起動中なら Ctrl+C で停止し、`movie` 直下で `npm run dev` を実行します。起動元に `TMDB_READ_TOKEN` がある場合はそちらを優先します。変更前の値が残っている場合は `Remove-Item Env:TMDB_READ_TOKEN -ErrorAction SilentlyContinue` でそのシェルの設定だけを外してから起動します。
2. 「作品ライブラリ」→「TMDbで検索」で作品名を検索します。プレビューでは未登録のままです。「非公開で取り込む」で保存し、同じ作品には「取込済み · 編集」が表示されます。
3. 上映期間と不足している必須項目を入力し、「一般サイトに公開する」を選んで保存します。利用者画面の作品一覧で確認します。上映回を組むまで予約はできません。
4. 障害時は「作品ライブラリ」のエラーと同期状態を確認します。認証エラーなら設定を確認して再起動し、利用上限や一時障害なら時間をおきます。手動の再取得ではプレビューの上書き対象を必ず確認してください。

トークン設定後は日本公開中の作品を[自動で追加](MOVIE_DETAILS.md)します。非公開にするときは作品編集で公開のチェックだけを外して保存します。上映期間が未定でも変更できます。

起動スクリプトはこの値を Flask と同期処理にだけ渡します。起動中に `npm run manage -- sync-tmdb` で期限を迎えた作品の同期を実行できます。実データが更新されるため、接続確認だけなら検索で十分です。連携を外す場合はユーザー環境変数を削除し、起動元の古い値も外して再起動します。未設定でも手動登録・通常の予約は利用できます。

## 作品と上映回

1. 作品ライブラリから映画を追加し、作品情報と上映期間を保存します。初期設定では上映回も同時に作成します。
2. 画像はCtrl+V、ドラッグ、ファイル選択に対応します。JPEG / PNG / WebP、5MB・20MP以下です。
3. 自動割り当ては1日3回が初期値です。登録画面で1〜6回に変更できます。手動で決めたい場合は、自動割り当てのチェックを外して保存し、上映スケジュールで作品・スクリーン・日時を指定します。
4. 一般画面の作品詳細から、この上映回の座席を予約できます。

上映開始日と終了日はどちらも上映中に含み、日本時間で判定します。未設定の既存作品は期間未設定と表示します。予約履歴がある作品・上映回は削除できません。今後の上映回がある作品の上映時間の変更は、回の終了時刻との不整合を防ぐため拒否します。同時編集は更新日時で検出します。

自動割り当ては、日本時間の今日から上映終了日まで（開始日が未来なら開始日から）、最大366日分が対象です。10:00〜23:00に上映が収まり、前後の上映との間隔が20分以上空くスクリーンを選びます。当日は現在時刻の30分後以降に開始し、3回設定では10:00・14:00・18:00を優先します。空き状況に合わせて時間やスクリーンを調整します。終了時刻は作品の上映時間から計算します。

空きが足りない場合も、映画と作成できた上映回は保存し、不足する回数を表示します。登録済みの映画には、上映スケジュール画面の「自動で割り当てる」を使えます。既存の上映回・予約を残し、各日の設定回数に足りない分だけを追加するため、同じ設定で繰り返しても二重登録しません。作品の上映期間を延ばした場合もこのボタンで追加します。

映画の新規登録と上映回・座席の準備は同じDBトランザクションで保存します。DBエラー時はまとめて取り消します。自動・手動の登録はスクリーンのロックと20分の間隔チェックを共有し、同時操作による重複を防ぎます。上映回の編集も登録と同じ条件で検査します。料金と座席の設定には最新のDB移行が必要です。

## 画像とバックアップ

作品・フード・バナーの画像は最大辺2400pxに縮小し、向きと形式を揃えてメタデータを除去します。UUID名のWebPをローカルDBと同じ保存領域の `uploads` に置き、`/api/cinema/media/...` で配信します。[バックアップと復旧](../README.md)ではDBと画像を一組で扱います。

作品・フード・掲載内容のどこからも参照されず、保存から24時間を過ぎた画像だけを次のコマンドで削除できます。

```powershell
npm run manage -- prune-uploads
```

## API

ブラウザからは同一オリジンの /api/cinema を経由します。Flask側のパスは以下です。

| メソッド / パス | 内容 |
| --- | --- |
| POST /api/admin/login, /logout | ログイン・ログアウト |
| GET /api/admin/session | セッションとADMIN権限の検証 |
| GET /api/admin/movies | 管理者の映画一覧 |
| GET /api/admin/movies/:id | 映画の詳細と上映回 |
| POST /api/admin/movies | 映画と上映回の登録（auto_scheduleは省略時true、daily_showingsは省略時3） |
| POST /api/admin/movies/:id/auto-schedule | 設定回数に足りない上映回の追加（daily_showings: 1〜6） |
| PUT /api/admin/movies/:id | 更新日時付きの更新 |
| DELETE /api/admin/movies/:id | 更新日時付きの削除 |
| POST /api/admin/uploads | 画像検証・保存 |
| GET /api/admin/operations | スクリーン・上映回・直近100予約 |
| POST /api/admin/showings、PUT /api/admin/showings/:id | 上映回の登録・編集、個別価格 |
| POST /api/admin/screens | 劇場・名前・プリセットから座席付きで新規登録 |
| GET /api/admin/alerts | ダッシュボードの問題3種類の件数 |
| GET /api/admin/tmdb/search、GET /api/admin/tmdb/:id | 検索とプレビュー |
| POST /api/admin/tmdb/:id/import、POST /api/admin/movies/:id/sync | 明示取込、確認した内容で再同期 |
| GET /api/admin/catalog-images、PUT /api/admin/foods/:id/image | 画像管理一覧、商品画像の保存・解除 |
| POST /api/admin/banners、PUT・DELETE /api/admin/banners/:id | 広告バナーの登録・更新・削除 |
| GET /api/catalog-images | 一般向けの有効商品画像と掲載中のバナー |
| GET・POST /api/admin/coupons、PUT /api/admin/coupons/:id | 一覧・作成・利用条件や有効状態の編集 |
| POST /api/admin/reservations/search、GET /api/admin/reservations/:id | 予約検索と詳細 |
| GET /api/admin/members、GET /api/admin/members/:id | 会員の検索、ランク・特典・予約の確認 |
| POST /api/admin/members/:id/benefits/:benefit_id/use | 当月有効な特典の利用 |
| GET /api/member/benefits | ログイン中の本人のランクと特典履歴 |
| POST /api/reservations/quote | 購入前の再計算、クーポン条件の確認 |
| DELETE /api/admin/showings/:id | 予約のない上映回の削除 |
| GET /api/movies, /api/movies/:id | 一般画面の作品情報 |
| GET /api/screenings/:id | 実座席・予約状況・DBの券種 |
| GET /api/media/:filename | 保存した画像 |

既存の予約APIはパスを維持し、DBで確認した作品・座席・券種・価格だけを購入します。クライアントの情報から映画や上映回を自動生成する旧処理を廃止しました。購入応答にはDBの注文番号・購入時の作品名・金額を追加しています。

## 公開時の設定と制約

- この起動構成はローカル開発用です。公開時はHTTPS、適切なアプリサーバー、DBと画像の永続ストレージ・バックアップを用意してください。
- ADMIN_COOKIE_SECURE=true、ADMIN_ORIGINSには公開サイトの正確なオリジンを設定します。API_INTERNAL_URLはサーバーから接続できるFlaskのアドレスです。プロキシはブラウザのHostを保持します。
- 管理者セッションは8時間、HttpOnly / SameSite=Strict。更新時にはOriginとCSRFを検証します。ADMIN権限はリクエストごとにDBで確認します。
- 会員ログインもDBのセッションで確認します。決済サービスは未接続で、購入・返金はテスト用の支払い記録だけを更新します。実課金・実返金は行いません。予約メールは[設定とワーカー](BOOKING_BENEFITS.md)を有効にすると実送信されます。
- YouTubeの埋め込み可否は動画側の設定とネットワークに依存します。画像の自動権利確認は行いません。
- スクリーン登録は座席配置を選ぶ方式です。予約は条件検索し100件ずつ表示します。日付をまたぐ上映には未対応です。

## 検証コマンド

frontendで npm run lint、npx tsc --noEmit、node --test lib/*.test.mjs、npm run build を実行します。バックエンドは python -m unittest test_reservation_api と、独立したテストDBで python -m unittest discover -s tests を実行します。test_auto_schedule.pyで自動割り当て・同時登録・失敗時のロールバック・予約への反映を確認します。

管理APIの実DBテストはADMIN_TEST_DATABASE_URLの指定が必須です。データベース名が _test で終わらない接続先は拒否します。tests/init_test_db.pyは空の専用DBを準備し、tests/seed_browser.pyは50作品の画面検証用データを作成します。テストには実運用DBを使わないでください。

## 会員の予約キャンセル

利用者画面のマイページの予約詳細から、上映開始の1時間前までキャンセルできます。ちょうど1時間前は受付対象です。期限と判定に使う上映日時は日本時間で、サーバーがDBの上映回から確認します。上映日時が不明、期限切れ、期限失効した予約は受け付けません。

- `POST /api/login`、`POST /api/register`で会員セッションを発行し、`GET /api/member/session`で確認します。有効期限は8時間です。`POST /api/member/logout`でDBから失効させます。管理者用Cookieとは別です。
- ブラウザーは同一オリジンの`/api/cinema`経由で通信します。CookieはHttpOnly / SameSite=Strict、更新時はOriginとCSRFトークンを検証します。公開時のSecure属性は`ADMIN_COOKIE_SECURE=true`に従います。
- `GET /api/reservations`はログイン中のユーザーIDに紐づく履歴だけを返します。送信されたメールアドレスを本人確認には使いません。新しい会員予約の所有者もサーバーのセッションから決めます。
- `PATCH /api/reservations/:id/cancel`は注文行をロックし、所有者・ステータス・期限を確認します。DBの予約本体は既存の`orders`です。`order_status='cancelled'`、取消日時、`reservation_seats.released_at`、支払い済み記録の`payment_status='refunded'`を同じトランザクションで保存します。
- 再送・同時送信でも処理は重複しません。座席IDや購入時の金額・フード明細は履歴として残し、取消済み注文のフード受取案内は表示しません。
- 現在の`refund_mode`は`simulation`です。実決済を接続するときは、事業者の返金API・冪等キー・失敗や処理中からの再実行を別途実装してください。支払い記録を変えるだけで実際に返金されたことにはできません。

反映時はプロジェクトルートで`npm run manage -- migrate`を実行します。この移行には会員セッション・試行回数のテーブルと[最新の管理機能の定義](テーブル定義書.md)が含まれます。既存の映画・上映回・予約・支払いは変更しません。以前のブラウザー内ログイン情報は認証に使えないため、更新後に一度ログインし直してください。

`test_member_cancellation.py`で所有者確認・1時間前の境界・同時取消・座席再予約・失敗時のロールバック・セッション失効を検証します。フロントエンドは`reservationCancellation.test.mjs`で日時とAPI応答を検証します。
