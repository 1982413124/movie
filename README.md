# HAL CINEMA

## Windows で開発する

準備済みの PC では `movie` 直下で次のコマンドを実行します。

```powershell
npm run dev
```

`HAL CINEMA ready` と表示されたら使えます。対話端末から起動すると、既定のブラウザーで白基調の[利用者トップ](http://127.0.0.1:3000/)が開きます。「映画とフードを、まとめて予約。」と検索欄が目印です。管理者は[管理ログイン](http://127.0.0.1:3000/admin/login)を直接開きます。終了は Ctrl+C です。Windows でバッチ終了の確認が出たら Y を入力し、停止表示を待ちます。

- API は [DB疎通確認](http://127.0.0.1:5000/health/db) で確認できます。PostgreSQL は `127.0.0.1:55432`、DB名は `movie`、タイムゾーンは日本時間です。
- 起動順は PostgreSQL、スキーマと画像の確認、Flask と Next.js、会員特典・メールの各ワーカーです。Next.js 経由で作品一覧を取得してから準備完了を表示します。保存した画面とAPIの変更は開発サーバーが反映します。
- Docker、WSL、Neon、手動のサービス起動は不要です。ルートの `.env` と `.env.shared` を読み込まず、外部DBや送信設定を引き継ぎません。TMDb は任意です。実メールと実課金は行いません。
- 上映中の作品がない場合は[作品検索](http://127.0.0.1:3000/search)の「すべて」で過去作も確認できます。予約には未来の上映回が必要です。運用データにサンプル上映は追加しません。

## 初回だけ行う準備

Windows x64、Node.js と npm、Python 3.12 以降を使います。確認環境は Node.js 24、Python 3.12、PostgreSQL 16.16 です。新しい作業コピーでは PowerShell で以下を実行してください。依存の導入と Next.js のフォント取得にはネット接続が必要です。

```powershell
npm ci --include=optional
npm --prefix frontend ci
python -m venv backend\.venv
.\backend\.venv\Scripts\python.exe -m pip install -r backend\requirements.txt
```

**既存データを引き継ぐときは初回起動より先に復元します。** 保存先が存在しない場合に限り、初回の `npm run dev` が新しいDBを作成します。空DBには初期の商品と券種などが入ります。マイグレーション定義が変わると次の起動時に再適用します。

### 開発用ログイン

`npm run dev` で各PCのローカルDBに次のアカウントを自動作成します。追加設定は不要です。

| ログイン画面 | メールアドレス | パスワード |
| --- | --- | --- |
| [管理者](http://127.0.0.1:3000/admin/login) | `team-admin@halcinema.example` | `CinemaAdmin123` |
| [一般会員](http://127.0.0.1:3000/login) | `team-user@halcinema.example` | `CinemaUser123` |

同じメールのアカウントは変更しません。権限やパスワードが異なる場合は起動時に警告します。映画や予約は各PCに保存されます。上記は公開のテスト用パスワードなので、外部公開や実データの利用は避けてください。

## 保存場所と設定

既定の保存先は `%LOCALAPPDATA%\HAL-Cinema\local` です。Windows の同一ユーザーでは作業コピー間で共通です。フォルダ全体を非公開で管理し、Git、クラウド共有、チャットに置かないでください。

| 名前 | 用途 |
| --- | --- |
| `pgdata` / `password` | PostgreSQL 16 のデータとランダム生成した認証情報。再初期化や手動削除をしないでください |
| `uploads` | 作品・フード・バナーのWebP原本。URLは `/api/cinema/media/{filename}` |
| `postgres.log` / `schema.sha256` | DB起動ログと適用済み定義のハッシュ |
| `HAL_LOCAL_HOME` | 隔離起動・復旧用の絶対パス。通常は未設定 |
| `HAL_OPEN_BROWSER=0` | 対話端末でもブラウザーの自動起動を省略 |
| `TMDB_READ_TOKEN` | [TMDbの認証設定](docs/ADMIN_SETUP.md#tmdb)。API Read Access Token をサーバーで使用。未設定でも手動登録・予約は可能 |

起動中、別の PowerShell で `npm run manage -- check-db` を実行すると移行履歴と画像参照を確認できます。アプリから外部の `DATABASE_URL` には接続できません。テストは専用のローカル `_test` DB のみを使います。

## バックアップと復旧

1. Ctrl+C で終了してから `npm run backup` を実行します。保存先と同じ親の `backups\日時` に停止中のDB、パスワード、画像をまとめ、全ファイルの SHA-256 を照合します。作業コピーのバックアップは別途保管します。
2. 復旧先には存在しないフォルダを使います。同じ Windows ユーザー、同じ PostgreSQL 16 のバイナリで、信頼できる自分のバックアップだけを復元します。次の例では既定の保存先を変更せずに確認できます。

```powershell
$env:HAL_LOCAL_HOME = "$env:LOCALAPPDATA\HAL-Cinema\recovery"
npm run restore -- "$env:LOCALAPPDATA\HAL-Cinema\backups\YYYYMMDD-HHMMSS"
npm run dev
```

3. 起動後に作品数、ポスター、購入履歴、支払額を確認します。元へ戻す場合は Ctrl+C で終了し、同じ端末で `Remove-Item Env:HAL_LOCAL_HOME` を実行してから通常起動します。復旧先を使い続ける場合はこの変数で保存先を明示します。既存DBへの上書き復元はできません。
4. 切替後に更新があれば先に現在のDBと画像もバックアップし、両方の注文・決済・取消・ポイント・画像の差分を確認します。競合を片方で上書きしないでください。[旧環境と切り戻しの注意点](docs/TEAM_SHARED_ENVIRONMENT.md)も参照してください。

## 起動できないとき

- 二重起動やポート競合では、先に起動した端末を確認してください。起動処理は他のサービスを停止しません。
- `pg_ctl.exe` がない場合はルートの依存と Windows x64 のオプションパッケージを確認してください。仮想環境がない場合は初回準備を実施します。
- 既存のデータ、起動中の印、欠けた画像が見つかって停止した場合は、保存先とログを確認してください。異常終了後に `postmaster.pid` が残っても削除や再初期化をせず、同じデータディレクトリのサーバーを確認します。復旧は別フォルダで行います。

[管理手順](docs/ADMIN_SETUP.md) ・ [予約と会員特典](docs/BOOKING_BENEFITS.md) ・ [作品情報](docs/MOVIE_DETAILS.md) ・ [移行検証](docs/LOCAL_DEVELOPMENT.md)
