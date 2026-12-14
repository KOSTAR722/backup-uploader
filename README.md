# 個人用バックアップ (S3 Glacier Instant Retrieval)

- `index.html` / `config.js` … スマホ用アップロード画面 (GitHub Pages で配信)
- `lambda/` … 署名付きURLを発行する Lambda (CloudFormation)
- `s3backup.py` … PC 用のコマンドラインアップロードツール

```
スマホ ──(1) GitHub Pages の画面を開く
      ──(2) パスワード送信 ──> Lambda ──> 署名付きURL
      ──(3) ファイルを直接 PUT ──> S3 (GLACIER_IR)
```

## セットアップ

### 1. Lambda をデプロイ (初回のみ)

```bash
cd lambda
openssl rand -base64 24   # パスワードを作る

aws cloudformation package --template-file template.yaml \
  --s3-bucket my-backup --s3-prefix lambda-code \
  --output-template-file packaged.yaml

aws cloudformation deploy --template-file packaged.yaml \
  --stack-name phone-upload --capabilities CAPABILITY_IAM \
  --parameter-overrides BucketName=my-backup \
    UploadPassword='作ったパスワード' \
    AllowedOrigin=https://<GitHubユーザー名>.github.io
```

出力された `SignUrl` を `config.js` に貼り付けます。

### 2. S3 バケットに CORS を設定 (初回のみ)

```bash
aws s3api put-bucket-cors --bucket my-backup --cors-configuration '{
  "CORSRules":[{"AllowedOrigins":["https://<GitHubユーザー名>.github.io"],
  "AllowedMethods":["PUT"],"AllowedHeaders":["content-type","x-amz-storage-class"]}]}'
```

### 3. GitHub Pages を有効化

リポジトリの **Settings → Pages → Build and deployment** で
Source を「Deploy from a branch」、Branch を `main` / `/ (root)` にして保存。

数分後に `https://<GitHubユーザー名>.github.io/<リポジトリ名>/` で画面が開けます。
以後は `main` に push するだけで画面が更新されます。

## 注意

- 無料プランの GitHub Pages は**公開リポジトリ**が前提です。このリポジトリには秘密情報
  (パスワードや AWS キー) を入れないでください。パスワードは Lambda の環境変数にだけあります。
- Lambda が書き込めるのは `phone/` 以下だけで、読み取り・削除はできません。
- Glacier Instant Retrieval は最低保存期間 90 日、最低課金サイズ 128KB です。
