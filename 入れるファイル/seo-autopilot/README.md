# SEO・AI検索 自動点検(seo-autopilot)

毎週自動でサイトを点検し、直したファイルを **プルリクエスト** で出す仕組みです。
サイトへの反映は、御社がプルリクエストを確認して「Merge」したときだけ行われます。勝手に公開されることはありません。

## 毎週やること

1. **点検**: title・説明文の長さ、見出し(h1)、画像の説明(alt)、canonical、構造化データ(JSON-LD)の壊れ・不足、
   画面にFAQがあるのに構造化データが無い、Service に料金(offers)が無い、サイト内のリンク切れ、サイトマップの漏れ
2. **自動で直す**(機械的に安全なものだけ): サイトマップに載っていないページを追加
3. **サーチコンソールの数字を読む**: 「表示されているのにクリックが少ない語句」を見つける
4. **AIの改善案**: 3 の語句をもとに title・説明文を書き換え(最大3ページ/週、プルリクエストに入る)。
   FAQに足す質問・書くとよい記事のテーマは **提案だけ**(ファイルは変えません)
5. **AI検索の定点観測**: 決めた質問をAI(ウェブ検索つき)に聞き、御社サイトが引用されたかを記録
6. レポートを `seo-autopilot/reports/日付.md` に保存し、プルリクエストの本文にも載せる

## 入れ方(リポジトリごとに1回)

1. このフォルダ `seo-autopilot/` をリポジトリのいちばん上に置く
2. `.github/workflows/seo-weekly.yml` を、リポジトリの `.github/workflows/` に置く
3. `seo-autopilot/seo_config.json` は /ai/ 用になっています(`base_url` は `https://cnw2026.com/ai/`、サイトマップは本体側にあるため `sitemap_path` は `null`)
   - サイト本体のリポジトリに入れるときは、`seo_config.main.json` の中身を `seo_config.json` にコピー
4. GitHub の「Settings → Secrets and variables → Actions」に2つ登録する
   - `ANTHROPIC_API_KEY`: AIの利用キー(御社名義。利用料は御社に直接かかります)
   - `GSC_SERVICE_ACCOUNT_JSON`: サーチコンソールを読むための鍵(下の手順)
5. GitHub の「Settings → Actions → General」の「Workflow permissions」で「Read and write permissions」を選び、
   「Allow GitHub Actions to create and approve pull requests」にチェック
6. 「Actions」タブ →「SEO・AI検索 週次点検」→「Run workflow」で1回目を手動実行

鍵を登録しなくても動きます(その場合は点検とサイトマップの修正だけ行います)。

## サーチコンソールの鍵の作り方(閲覧だけの権限)

1. Google Cloud でプロジェクトを作り、「Google Search Console API」を有効にする
2. 「サービスアカウント」を作り、鍵(JSON)を発行してダウンロード
3. サーチコンソールの「設定 → ユーザーと権限」で、サービスアカウントのメールアドレスを **制限付き** で追加
4. ダウンロードしたJSONの中身を、GitHub の Secrets `GSC_SERVICE_ACCOUNT_JSON` に貼る

## 止め方・元に戻し方

- 止める: 「Actions」タブで、このワークフローを「Disable workflow」
- 変更を採用しない: プルリクエストを「Close」するだけ(サイトは変わりません)
- 反映後に戻したい: GitHub のプルリクエスト画面の「Revert」

## 費用の目安(見込み)

AIの利用は週に数回の呼び出しで、月数百円程度の見込みです(実測前)。GitHub Actions は公開リポジトリなら無料、非公開でも無料枠内に収まる見込みです。

## できないこと

- 検索順位やAI検索での表示の保証
- 記事本文やFAQの自動追加(内容の正しさは御社の確認が必要なため、提案のみ)
- Googleマップ(ビジネスプロフィール)の操作(未登録のため。登録・Googleの利用承認後に追加を検討)
