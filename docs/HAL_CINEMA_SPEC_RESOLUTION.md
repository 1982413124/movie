# HAL CINEMA 設計レビュー対応報告

2026年12月13日　HAL-CINEMA-SPEC-RESOLUTION

> これは共有DB廃止前の検証記録です。その後、利用者向け画面は白基調の main 版に統合し、座席選択は SeatSelectionClient.jsx に移しました。現行の起動・復旧には [README](../README.md)、12要求の再確認には[ローカル移行結果](LOCAL_DEVELOPMENT.md)を参照してください。後日の実接続結果は[TMDb検証](LOCAL_DEVELOPMENT.md#tmdb)に記載しています。

| 要求 | 個別項目 | 受入試験 | 不変条件 | 必須確認 | ブロック |
| --- | --- | --- | --- | --- | --- |
| 12 / 12 | 69 / 69 | 14 / 14 | 12 / 12 | 12 / 12 | 0 |

本リポジトリの実装とローカル受入試験を対象とする。TMDbの実接続、共有環境、本番反映は未確認。会員特典には[暫定ルール](BOOKING_BENEFITS.md)を含む。

[画面一覧・画面遷移図](画面一覧・画面遷移図.md) ・ [テーブル定義書](テーブル定義書.md) ・ [作品同期](MOVIE_DETAILS.md) ・ [管理者の運用手順](ADMIN_SETUP.md)

## 要求別の結果

| requirement_id | 要求 | requirement_status | obligation_coverage | 実装の主な箇所 | 確認記号 |
| --- | --- | --- | ---: | --- | --- |
| REQ-001 | 映画情報カラムの整合 | verified | 6/6 | MovieForm.tsx、movie_routes.py、tmdb.py | A・C・E・F・H |
| REQ-002 | 画像保存機構の統一 | verified | 5/5 | movie_image_storage.py、admin_operations.py、CatalogImages.tsx、FoodSelectionClient.jsx | B・E・F |
| REQ-003 | 上映間隔と自動割当 | verified | 5/5 | screening_service.py、schedule_routes.py、auto_schedule.py、Operations.tsx | D・E・F |
| REQ-004 | クーポン管理画面 | verified | 9/9 | Coupons.tsx、AdminShell.tsx、benefit_routes.py、booking_benefits.py、ConfirmClient.jsx | E・G・H |
| REQ-005 | 会員ランクと特典 | verified | 9/9 | membership.py、admin_operations.py、app.py、Members.tsx | E・F・I |
| REQ-006 | 券種マスタの管理方針 | verified | 5/5 | screening_service.py、schedule_routes.py、app.py、Operations.tsx、DatabaseSeatSelection.tsx | D・E・H |
| REQ-007 | 映画の手動登録 | verified | 5/5 | MovieLibrary.tsx、MovieForm.tsx、movie_routes.py | A・C・D・E |
| REQ-008 | TMDb同期範囲の明確化 | verified | 6/6 | tmdb.py、manage.py、TmdbPanel.tsx、両Compose定義 | C・E・F |
| REQ-009 | ダッシュボードの問題検出 | verified | 5/5 | admin_operations.py、DashboardAlerts.tsx、MovieLibrary.tsx、Operations.tsx、Reservations.tsx | C・E・J |
| REQ-010 | スクリーンと座席の一括生成 | verified | 6/6 | schedule_routes.py、screening_service.py、Operations.tsx、DatabaseSeatSelection.tsx | D・E・F・K |
| REQ-011 | ゲスト予約検索 | verified | 4/4 | admin_operations.py、Reservations.tsx | E・K・L |
| REQ-012 | ゲスト予約詳細 | verified | 4/4 | Reservations.tsx、Members.tsx、admin_operations.py | E・K・L |

## 根拠と再現手順

確認日は2026年12月13日。Windows の `movie` 作業コピー、ブランチ `kobashikawa` を使用した。既存設計の照合元は「画面一覧.xlsx」「画面遷移図.xlsx」「HAL_CINEMA_テーブル定義書_第3次開発_20261121.xlsx」と第2次の会員ランク処理。レビュー指摘は今回提示された12件を基準にした。

**テストの参照先**　以下のメソッドは省略のないテスト名で検索できる。特記のない新規DBテストは [test_admin_operations.py](../backend/tests/test_admin_operations.py) に収録。

| 記号 | 自動テスト・照合対象 |
| --- | --- |
| A | [test_admin_api.py](../backend/tests/test_admin_api.py) の `test_movie_credits_roundtrip_preserves_omitted_fields_and_allows_clearing`、`test_movie_official_url_is_validated_by_api_and_member_cannot_edit`、[作品詳細の移行](../backend/tests/test_movie_details_migration.py) |
| B | `test_image_reference_lifecycle_and_prune_both_modes`、[既存画像の移送・認証・整合](../backend/tests/test_shared_images.py) |
| C | `test_tmdb_manual_priority_errors_retry_and_deduplication`、`test_unknown_runtime_and_no_japanese_release_stay_unpublished`、`test_tmdb_transport_errors_and_authentication`、定期処理の2回起動 |
| D | `test_schedule_edit_clearance_price_checkout_and_history`、[自動割当と競合](../backend/tests/test_auto_schedule.py) の `test_rooms_and_exact_twenty_minute_gap`、`test_concurrent_manual_and_automatic_insertion_share_room_lock` ほか |
| E | ローカルのChrome操作とスクリーンショット確認。下記「画面操作」で再現できる |
| F | `test_preserve_checkout_and_rewards_across_migrations`、16表の比較、実DBの列、Flaskの登録経路と改訂資料を照合 |
| G | `test_coupon_conditions_toggle_and_history`、[クーポン・ポイント・返金の回帰テスト](../backend/tests/test_booking_benefits.py) |
| H | [作品入力](../frontend/lib/movie-domain.test.mjs)、[予約送信](../frontend/lib/reservationApi.test.mjs)、既存画面と座席・購入のNodeテスト |
| I | `test_monthly_grants_demotion_restoration_and_single_use`、`test_cancellation_revokes_monthly_qualification`、[取消失敗時の保全](../backend/tests/test_member_cancellation.py) の `test_failed_cancellation_preserves_monthly_benefit_and_history` |
| J | `test_real_alerts_exclude_drafts_normal_pending_and_resolved`、C の同期エラーと回復 |
| K | `test_layout_atomicity_and_real_guest_purchase`。3配置、失敗時の全取消、生成席の購入、会員・ゲスト混在の検索と詳細 |
| L | `test_admin_only_and_csrf`、既存の権限失効、所有者、CSRF、管理者以外の不許可を確認するテスト |

### 画面操作

Chrome のヘッドレスモードから Next.js の本番ビルド、同一オリジンのプロキシ、Flask、専用の PostgreSQL 17 に接続。テスト用会員・ゲスト、失敗通知、未来の上映回がない作品を登録し、外部TMDb応答だけを固定した。画像はリポジトリの静的画像をアップロードした。

1. 管理者でログインする。ADM-01 の3つの件数と遷移先を確認し、メール再試行の注文だけが表示されることを確認する。同期の再取得後に警告が1種類減ることも確認する。
2. ゲスト・会員のメールをそれぞれ検索する。ゲストの予約詳細内のリンクは0件。会員は詳細から会員画面、予約履歴から再度予約詳細へ進める。
3. ADM-17 で HAL500 を作成し、名称変更、無効化、有効化を行う。商品と広告の画像を登録し、一般のフード画面で表示を確認する。差し替え・削除後に公開APIから参照が消えることも確かめる。
4. 70席のスクリーンを作る。TMDbの検索・取込で下書きを開き、別に手動登録した作品の監督を再編集する。上映回を作り、料金を1,200円から1,250円に変えてから自動割当で2回にする。
5. 一般画面でその上映回の A-1 を選び、フードなし、連絡先ありのゲストとして HAL500 を適用する。確定後、管理者画面とDBで購入単価1,250円、割引500円、支払額とテスト決済額各750円、会員IDがNULLであることを照合する。
6. 3回・15,000円の会員を用意し、特典を1件利用して再読込する。利用できる特典は3件から2件になり、履歴は付与3件と利用1件。
7. 1366px で操作と目視を分けて確認。390px で映画・予約・スクリーン、768px でクーポンと上映、1920px でダッシュボードも確認した。対象画面の横方向のはみ出しと実行時のページ例外は0件。

### DB・ビルドの再現

テスト専用の空の PostgreSQL を用意し、`ADMIN_TEST_DATABASE_URL` と `DATABASE_URL` に同じ専用DBを指定する。名前の末尾は `_test`。テストは専用DB内の行を初期化するため、共有先や本番の接続情報は使わない。メールの実送信を無効にし、アップロード先も検証用に分ける。Windows では Python のタイムゾーンデータも用意する。

```powershell
Set-Location backend
python tests/init_test_db.py
python manage.py migrate
python manage.py migrate
python manage.py check-db
python -m unittest discover -s tests
python -m unittest test_reservation_api test_screening_availability
Set-Location ../frontend
npm run lint
node --test lib/*.test.mjs
npm run build
& .\node_modules\.bin\tsc.cmd --noEmit --incremental false
```

- PostgreSQL 16.16 と 17.12 で同じテスト群を各 **110件** 実行。別の予約API・空席テスト18件も通過。Nodeは85件。型検査、ESLint、Next.js本番ビルド、両Compose定義の `config --quiet`、補助検査 `ruff check --select E9,F backend` も通過。
- 旧構成からの更新と空DB初期化を確認。ブラウザー操作後のDBでも2回再適用し、会員・作品・座席・予約・決済・割引・特典等16表の行数と、整列した内容のSHA-256が前後で一致。席数不一致、入替違反、注文の小計差異、支払額差異、特典と履歴の不一致、会員コード桁数違い、特典の重複はいずれも0件。
- 途中でWindowsの固定テストパス、非対話パスワード入力、旧クーポン表を復元した際の追加列不足、Reactのフック規則で失敗した。専用一時ディレクトリ、標準入力の判定、割引側への列定義の配置、画面処理の修正後に再実行した。既存のGoogle Fonts取得に必要な接続を許可してビルドした。
- 目視で商品画像の濃い背景と未配布ファイルへのアクセスを確認。管理画像の重ね色を調整し、同梱ファイルの有無を調べてから表示するようにした。バナー一覧の取得時に既定表示と重なる点も修正し、再撮影した。
- 通常の `git diff --check` は既存のCRLF行のCRを末尾空白として報告する。元の改行形式を維持し、`git -c core.whitespace=cr-at-eol diff --check` と未追跡ファイルを含む作業前後の追加行検査を実施。CRを除いた新規の末尾空白は0件。

## 個別の検証記録

項番は依頼の各 obligations の順序に対応する。初期状態は pending。作業着手時に in_progress、実装と文書をそろえた後に implemented とし、下記の根拠を確認して verified とした。実装箇所とテストの記号は上表を参照。

### REQ-001　映画情報カラムの整合

| 項番 | 要求事項 | 状態 | 確認した内容 |
| ---: | --- | --- | --- |
| 1 | 既存カラムと実装を確認する | verified | DDL.txt と movie_details_migration.sql、既存の保存処理を照合。4列の二重追加を回避。 |
| 2 | ADM-04で表示および編集可能にする | verified | Chrome で4項目を手入力し、保存後に監督を変更して再取得。 |
| 3 | APIとDBの整合性を確保する | verified | A の紹介列往復、空欄・省略、URL・権限。H の文字数境界と危険なURLの拒否。 |
| 4 | テーブル定義書に反映する | verified | テーブル定義書 movies の4列とDBを照合。 |
| 5 | TMDb同期対象として適切に処理する | verified | C で監督・キャスト・公式サイトを取得し、配給に制作会社を流用しないことを確認。 |
| 6 | 手動編集内容を意図せず上書きしない | verified | C で通信中の編集を優先。停止後は取得自体を行わず、空欄に戻した値も維持。 |

### REQ-002　画像保存機構の統一

| 項番 | 要求事項 | 状態 | 確認した内容 |
| ---: | --- | --- | --- |
| 1 | 既存画像保存機構を調査する | verified | 既存の保存、読取、移送、整理処理と共有DBの定義を確認。既存メディアURLを維持。 |
| 2 | フード画像とバナー画像にも共通利用する | verified | 映画、商品、広告の3画面で同じアップロードAPIを使用。Bで同一画像も共有。 |
| 3 | 登録、取得、更新、削除を成立させる | verified | Chrome で商品画像の登録・解除と広告の登録・差替・削除。公開用APIに解除を反映。 |
| 4 | 既存の環境別保存方式との互換性を維持する | verified | BでローカルとDBの両方式についてWebP取得、参照中の保護、古い未参照画像の整理を確認。 |
| 5 | DB定義と実装の矛盾を解消する | verified | テーブル定義書に movies・foods・site_contents の参照と movie_images 本体を明記。Fで列を照合。 |

### REQ-003　上映間隔と自動割当

| 項番 | 要求事項 | 状態 | 確認した内容 |
| ---: | --- | --- | --- |
| 1 | 既存の20分インターバル仕様を維持する | verified | 共通定数20分を維持。Dで前の回から19分を拒否、20分を許可。 |
| 2 | 上映回の登録と編集に適用する | verified | 編集時は自分の回を除外。競合日時、旧版、予約済み・仮押さえ中の移動を拒否。 |
| 3 | 自動割当にも同じ制約を適用する | verified | 既存の自動割当テストで境界、同時登録、再実行時の重複防止を確認。 |
| 4 | ADM-05から自動割当機能を利用可能にする | verified | Chrome でADM-05から既存1回に不足分を追加。FのDB検査で入替違反0件。 |
| 5 | 設計ドキュメントに仕様を反映する | verified | 画面一覧とテーブル定義書に前後の入替、既存回の扱いを明記。 |

### REQ-004　クーポン管理画面

| 項番 | 要求事項 | 状態 | 確認した内容 |
| ---: | --- | --- | --- |
| 1 | ADM-17を新設する | verified | 本番ビルドに /admin/coupons を確認。Chromeでログイン後に表示。 |
| 2 | 共通サイドバーに追加する | verified | 共通サイドバーに追加し、管理画面と経路を照合。 |
| 3 | クーポン一覧を表示する | verified | 登録後のコード、名称、条件、有効状態をChromeで確認。 |
| 4 | クーポンを新規登録できる | verified | 固定額500円・最低額900円のコードを登録。 |
| 5 | クーポンを編集できる | verified | 名称を変更。Gで競合、改名後の購入時コード保持を検査。 |
| 6 | クーポンを有効化および無効化できる | verified | Chromeで無効化・再有効化。Gで無効時の購入拒否。 |
| 7 | 有効期限と利用条件を管理できる | verified | Gで期限切れ、開始前、会員限定、最低額と端数処理を検査。 |
| 8 | 既存のクーポン適用処理と連携する | verified | Chromeで1,250円から500円を引き、確定・決済・予約詳細の750円を照合。 |
| 9 | 画面一覧と画面遷移図に反映する | verified | 画面一覧17番と遷移図の共通サイドバーからの経路を照合。 |

### REQ-005　会員ランクと特典

| 項番 | 要求事項 | 状態 | 確認した内容 |
| ---: | --- | --- | --- |
| 1 | 既存資料から会員ランクの仕様を調査する | verified | DB設計補足67行と第2次の算定関数・画面・テストを照合。引換の未定義部分は暫定として分離。 |
| 2 | 会員ランクの算定処理を実装する | verified | Iで当月30,000円・6予約をプラチナと判定。複数席でも注文は1回。 |
| 3 | 昇格および降格の処理を実装する | verified | 取消相当でシルバー、条件回復でプラチナ、翌月にブロンズ。実際の取消処理も検査。 |
| 4 | 特典の付与および利用処理を実装する | verified | 同時再計算後も4種各1件。並行利用は200と409が1件ずつ。 |
| 5 | 月間特典の付与履歴を保持する | verified | 取消・復活で付与履歴は増えず、使用済みは保持。失効と利用の履歴を検査。 |
| 6 | ADM-15で現在のランクを確認可能にする | verified | Chromeでブロンズと、当月15,000円・3回のゴールドを表示。 |
| 7 | ADM-15で特典履歴を確認可能にする | verified | ADM-15で3件中1件を利用。履歴と再読込後の残り2件を確認。 |
| 8 | 必要なDB、API、マイグレーションを追加する | verified | FとIで会員・付与・履歴・参照・利用API、移行再実行と一意制約を検査。 |
| 9 | テーブル定義書に反映する | verified | テーブル定義書と BOOKING_BENEFITS.md に列・状態・算定根拠・暫定条件を記載。 |

### REQ-006　券種マスタの管理方針

| 項番 | 要求事項 | 状態 | 確認した内容 |
| ---: | --- | --- | --- |
| 1 | 基本券種を固定マスタとして扱う | verified | 固定マスタを参照。新しい券種編集画面を設けず、未知の券種を拒否。 |
| 2 | ADM-06で基本券種と既定価格を確認可能にする | verified | ChromeでADM-06の既定4券種と単価を確認。 |
| 3 | 上映回単位の個別価格を設定可能にする | verified | 一般を1,200円で登録し、1,250円へ編集。座席・見積・購入明細へ反映。 |
| 4 | 個別価格未設定時は既定価格を適用する | verified | Dで個別0円を採用、解除で既定1,800円に復帰。購入済みは1,250円のまま。 |
| 5 | 固定マスタ方針を設計書に明記する | verified | テーブル定義書に固定マスタ、優先順位、空欄・0円・省略の扱いを記載。 |

### REQ-007　映画の手動登録

| 項番 | 要求事項 | 状態 | 確認した内容 |
| ---: | --- | --- | --- |
| 1 | ADM-02から手動新規登録へ遷移可能にする | verified | ChromeでADM-02の「手動で新規登録」から新規フォームへ移動。 |
| 2 | ADM-04を新規登録と編集の兼用にする | verified | 新規と編集に同じフォームを使用。保存後の再編集と詳細の表示を確認。 |
| 3 | TMDbに存在しない作品を登録可能にする | verified | 外部IDのない試験作品を登録。Cで手動登録作品への同期呼出し0件。 |
| 4 | 手動登録作品も上映設定の対象にする | verified | 新規作品の手動上映、個別価格、自動補充と購入まで確認。 |
| 5 | 画面一覧と画面遷移図に反映する | verified | 画面一覧・遷移図でADM-02からADM-04、検索経由の両方を定義。 |

### REQ-008　TMDb同期範囲の明確化

下表は初版の検証記録。UI改訂第2版からは、管理者による取込に加えて日本公開中の作品を自動登録する。[最新の同期対象と手動編集の保護](MOVIE_DETAILS.md)を参照。

| 項番 | 要求事項 | 状態 | 確認した内容 |
| ---: | --- | --- | --- |
| 1 | 新規作品は管理者による検索と取込で登録する | verified | 検索・プレビュー後の明示操作で非公開登録。Cで同一IDの再取込を409で拒否。 |
| 2 | 登録済みTMDb作品を自動更新する | verified | ワーカーの起動処理を2回実行。試行期限を迎えた1作品だけ取得し、手動作は不変。 |
| 3 | 同期の対象、頻度、トリガーを定義する | verified | トークン設定時に起動時と処理終了1時間後、前回試行から24時間以上。時計待機と通信をテストで置換。 |
| 4 | 同期状態とエラーを管理可能にする | verified | 不正ID・タイムアウト・429・不正応答を検査。既存情報を保持し、再同期成功でエラーを解除。 |
| 5 | 手動編集と外部同期の優先順位を実装する | verified | 手動編集で停止。通信中の変更と確認後のプレビュー差し替えを拒否。配給と上映期間は保持。 |
| 6 | 同期仕様を設計書に反映する | verified | MOVIE_DETAILS.md に対象列、手動優先、エラー時の扱い、運用時の設定を記載。 |

### REQ-009　ダッシュボードの問題検出

| 項番 | 要求事項 | 状態 | 確認した内容 |
| ---: | --- | --- | --- |
| 1 | 各問題を実データから検出する | verified | 専用PostgreSQLに異常と正常の行を用意し、実際の集計SQLを実行。件数のモックは使用せず。 |
| 2 | ADM-01に表示する | verified | ADM-01に同期失敗、未来回なし、メール再試行の3項目を表示。 |
| 3 | 対象件数を確認可能にする | verified | 各1件の画面とAPIを照合。正常な初回待ち、下書き、解消済みは除外。 |
| 4 | 対応に必要な既存画面へ遷移可能にする | verified | Chromeで3リンクから該当作品、割当候補、再試行中の注文を表示。 |
| 5 | 解消済みの問題を現在の問題として表示しない | verified | 再取得成功後の表示は3項目から2項目へ。Jで非公開化と送信成功後の0件も検査。 |

### REQ-010　スクリーンと座席の一括生成

| 項番 | 要求事項 | 状態 | 確認した内容 |
| ---: | --- | --- | --- |
| 1 | スクリーン登録時に座席プリセットを選択可能にする | verified | ADM-07の劇場・配置を選んで作成。独立した席数指定や未定義配置は拒否。 |
| 2 | プリセットに基づき座席を一括生成する | verified | Kで70席、120席、200席を生成。最後の席はG-10、H-15、J-20。 |
| 3 | 座席情報からseat_countを算出する | verified | 登録時の実席数を集計し、期待席数との不一致を検出。Fで再集計の不一致0件。 |
| 4 | スクリーンと座席を整合した状態で保存する | verified | 生成途中の例外を注入。スクリーンが残らないことと重複名の拒否を確認。 |
| 5 | 生成した座席を予約機能で利用可能にする | verified | Kで生成席G-10を仮押さえして購入。Chromeでも生成席から決済へ進行。 |
| 6 | プリセット仕様を設計書に反映する | verified | 既存座席選択の規模に合わせ、配置・ラベル・保存単位をテーブル定義書に記載。 |

### REQ-011　ゲスト予約検索

| 項番 | 要求事項 | 状態 | 確認した内容 |
| ---: | --- | --- | --- |
| 1 | メールアドレスによる予約検索を追加する | verified | 管理者専用POSTでメールを検索。Chromeでゲストの対象行だけを表示。 |
| 2 | 会員予約とゲスト予約の両方を検索対象にする | verified | Kで同一メールのゲストと会員の2注文が両方返ることを確認。 |
| 3 | orders.user_idがNULLの予約を処理可能にする | verified | 会員が結び付かない注文にも連絡先を表示。検索で架空会員を作らない。 |
| 4 | 既存検索条件と組み合わせて利用可能にする | verified | 映画、上映日、状態、メールのAND検索と従来ID・公開IDでの再絞り込みを検査。 |

### REQ-012　ゲスト予約詳細

| 項番 | 要求事項 | 状態 | 確認した内容 |
| ---: | --- | --- | --- |
| 1 | 会員予約とゲスト予約を区別する | verified | 利用者区分を注文のuser_idで判定。メールの一致だけで会員扱いにしない。 |
| 2 | ゲスト予約の詳細情報を表示可能にする | verified | ゲストの連絡先、座席、購入価格、クーポン、支払いをChromeとAPIで照合。 |
| 3 | ゲスト予約時は会員詳細への遷移を無効化する | verified | ゲストの詳細パネル内で会員リンクが0本。APIの会員ID、公開IDもNULL。 |
| 4 | 会員予約時は既存の会員詳細遷移を維持する | verified | 会員の詳細リンクからADM-15へ遷移し、履歴から同じ注文の詳細を再表示。 |

## 不変条件と完了判定

| invariant_status | 判定 | 確認範囲 |
| --- | --- | --- |
| INV-001 | preserved | 既存の認証、作品、座席、購入、取消、ポイントとメールの回帰テストを含めて実行 |
| INV-002 | preserved | F。既存ID・履歴・画像を保持。移行再実行の前後を比較 |
| INV-003 | preserved | L。管理者以外は401、管理者の不正な更新は403。一般向けの作品応答に同期エラーを含めない |
| INV-004 | preserved | D・G・I。価格再計算、確定済み明細、並行操作、返金、失敗時のロールバック |
| INV-005 | preserved | E・F・H。ブラウザー、Next.jsプロキシ、Flask、DBを通る同じ注文金額を照合 |
| INV-006 | preserved | 既存のサイドバー、フォーム、ダイアログ、通知、配色を流用。Eで表示確認 |
| INV-007 | preserved | 画面番号17件、サイドバーの実経路、管理手順のAPIパス、14表67列、座席配置・閾値と文書を照合 |
| INV-008 | preserved | 作業前の差分・未追跡ファイルを確認してから編集。控えと比較して対象外の削除なし。リセットや一括整形なし |
| INV-009 | preserved | 12件と購入・表示・運用・検証に必要な依存箇所のみ。売上分析、汎用CMS、設備管理への拡張なし |
| INV-010 | preserved | 作業前の指示、frontend/AGENTS.md と同梱Next.jsガイドを確認。既存スタックと検証手順を使用 |
| INV-011 | preserved | DB・ブラウザーでの実行と外部サービス代替部分を区別。未実施事項は下記に記載 |
| INV-012 | preserved | 書込みは今回作成したループバック上の専用DBと検証用画像領域のみ。既存DB、共有DB、本番環境には未適用 |

### 判断、暫定仕様、未確認事項

- 要求の優先順に従い、作品の新規登録は手動または管理者による検索・明示取込とした。定期更新は登録済みの対象作品だけ。前回試行から24時間を目安とし、劇場側の上映期間は自動生成しない。
- 配給と制作会社は別に扱う。既存の座席規模に合わせて70・120・200席を選択できるようにした。劇場が未登録の新規環境だけ、初回移行で既定劇場を補う。
- ランクの金額・回数と品目は既存の第2次実装を採用。来館判定には上映開始時刻を使う。**達成ランクごとの累積付与、月間特典との併給、月末失効、窓口引換、未使用分の取消・復活は暫定**。詳細は[会員特典の条件](BOOKING_BENEFITS.md)に記載。
- TMDbの実キーは未設定。検索・取込・更新・障害・競合はテスト用のHTTP応答または取得関数で検証した。実サービス認証・配信データ・ポスター配信と長期連続稼働は未確認。実メールは送信せず、決済は既存テスト決済を使用。
- Orca は登録済み Worktree 限定。この作業ツリーでは `begin` が `worktree_not_enabled` でスキップされ、`verify` は未登録を理由に終了コード1を返した。規定に従い `complete` と独立レビューは起動していない。上の試験結果にOrcaの合格は含めていない。
- Composeは構成検査まで。Dockerデーモンが停止していたため、アプリとDBをWindows上の独立プロセスで動かした。共有DBへの適用、実運用へのデプロイ、別のWSL作業コピーの更新は行っていない。設計資料はリポジトリ内の改訂版として保存し、デスクトップの原本は変更していない。

**completion_predicate_result = true**（依頼の受入条件をローカルの実装・試験で判定）。required_verifications は要求網羅、不変条件、DB整合、移行互換、API連携、UI連携、認可、回帰、型検査、lint、ビルド、文書整合の12項目が passed。受入試験は14件を確認。全12要求・69項目が verified、全12不変条件が preserved。documentation_consistent は true、blocked_requirements はなし、blocking_issues と scope_violations は各0。未確認の外部環境はこの判定に含めていない。

## 変更ファイル

作業前に未追跡ファイルを含めたソースの控えを取り、終了前の内容と比較した。この報告を含む66ファイルが対象。A は追加、M は既存ファイルの変更を示す。この一覧の基準は作業開始時のファイル内容。開始前からの未コミット差分を今回の変更に含めていない。

```text
M  .env.example
A  backend/admin_operations.py
M  backend/app.py
M  backend/auto_schedule.py
M  backend/benefit_routes.py
M  backend/booking_benefits.py
A  backend/database/admin_operations_migration.sql
M  backend/database/booking_benefits_migration.sql
M  backend/manage.py
A  backend/membership.py
M  backend/movie_domain.py
M  backend/movie_image_storage.py
M  backend/movie_repository.py
M  backend/movie_routes.py
M  backend/schedule_routes.py
M  backend/screening_service.py
M  backend/seat_holds.py
M  backend/test_reservation_api.py
M  backend/tests/init_test_db.py
M  backend/tests/test_admin_api.py
A  backend/tests/test_admin_operations.py
M  backend/tests/test_member_cancellation.py
A  backend/tmdb.py
M  docker-compose.shared.yml
M  docker-compose.yml
M  docs/ADMIN_DESIGN.md
M  docs/ADMIN_SETUP.md
M  docs/BOOKING_BENEFITS.md
A  docs/HAL_CINEMA_SPEC_RESOLUTION.md
M  docs/MOVIE_DETAILS.md
M  docs/TEAM_SHARED_ENVIRONMENT.md
A  docs/テーブル定義書.md
A  docs/画面一覧・画面遷移図.md
A  frontend/app/admin/(workspace)/banners/page.tsx
A  frontend/app/admin/(workspace)/coupons/page.tsx
A  frontend/app/admin/(workspace)/foods/page.tsx
A  frontend/app/admin/(workspace)/members/[id]/page.tsx
A  frontend/app/admin/(workspace)/members/page.tsx
M  frontend/app/admin/(workspace)/reservations/page.tsx
M  frontend/app/admin/admin.css
M  frontend/app/admin/components/AdminShell.tsx
A  frontend/app/admin/components/CatalogImages.tsx
A  frontend/app/admin/components/Coupons.tsx
A  frontend/app/admin/components/DashboardAlerts.tsx
M  frontend/app/admin/components/Icon.tsx
A  frontend/app/admin/components/Members.tsx
M  frontend/app/admin/components/MovieDetail.tsx
M  frontend/app/admin/components/MovieForm.tsx
M  frontend/app/admin/components/MovieLibrary.tsx
M  frontend/app/admin/components/Operations.tsx
A  frontend/app/admin/components/Reservations.tsx
A  frontend/app/admin/components/TmdbPanel.tsx
A  frontend/app/admin/components/useAdminData.ts
M  frontend/app/admin/login/page.tsx
M  frontend/app/api/cinema/[...path]/route.ts
M  frontend/app/comfirm/ConfirmClient.jsx
M  frontend/app/food/FoodSelectionClient.jsx
M  frontend/app/food/page.tsx
M  frontend/app/globals.css
M  frontend/app/movie-detail/page.tsx
M  frontend/app/seats/DatabaseSeatSelection.tsx
M  frontend/lib/cinema-types.ts
M  frontend/lib/movie-domain.mjs
M  frontend/lib/movie-domain.test.mjs
M  frontend/lib/reservationApi.mjs
M  frontend/lib/reservationApi.test.mjs
```
