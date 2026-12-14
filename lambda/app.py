"""
署名付きURL発行 Lambda (Lambda 関数 URL で公開)

POST /sign -> パスワードを確認し、S3 への署名付き PUT URL を返す
アップロード画面 (index.html) は GitHub Pages で配信します。
ファイル本体は Lambda を通らず、ブラウザから S3 へ直接送られます (最大 5GB / ファイル)。
CORS は関数 URL の設定 (template.yaml) で GitHub Pages のオリジンだけを許可しています。
"""
import base64
import datetime
import hmac
import json
import os
import re
import secrets

import boto3
from botocore.config import Config

BUCKET = os.environ["BUCKET"]
PASSWORD = os.environ["UPLOAD_PASSWORD"]
PREFIX = os.environ.get("PREFIX", "phone/")
STORAGE_CLASS = "GLACIER_IR"
JST = datetime.timezone(datetime.timedelta(hours=9))

s3 = boto3.client(
    "s3",
    region_name=os.environ.get("AWS_REGION"),
    config=Config(signature_version="s3v4", s3={"addressing_style": "virtual"}),
)


def _resp(status, body):
    return {
        "statusCode": status,
        "headers": {"Content-Type": "application/json; charset=utf-8", "Cache-Control": "no-store"},
        "body": json.dumps(body, ensure_ascii=False),
    }


def _safe_name(name):
    # パス区切りや制御文字を除去 (日本語ファイル名はそのまま残す)
    name = name.replace("\\", "/").split("/")[-1]
    name = re.sub(r"[\x00-\x1f\x7f]", "", name).strip()
    return name[:200] or "file"


def handler(event, context):
    http = event.get("requestContext", {}).get("http", {})
    if http.get("method") != "POST" or http.get("path") != "/sign":
        return _resp(404, {"error": "not found"})

    raw = event.get("body") or ""
    if event.get("isBase64Encoded"):
        raw = base64.b64decode(raw).decode()
    try:
        req = json.loads(raw)
    except ValueError:
        return _resp(400, {"error": "bad request"})

    if not hmac.compare_digest(str(req.get("password", "")).encode(), PASSWORD.encode()):
        return _resp(401, {"error": "パスワードが違います"})

    now = datetime.datetime.now(JST)
    # 例: phone/2026-12-12/103015_a1b2c3_IMG_0001.HEIC
    # 同じ名前のファイルを同時に送っても上書きされないよう、時刻と乱数を付ける
    key = (f"{PREFIX}{now:%Y-%m-%d}/{now:%H%M%S}_{secrets.token_hex(3)}_"
           f"{_safe_name(str(req.get('name', '')))}")
    ctype = str(req.get("type") or "application/octet-stream")[:100]

    url = s3.generate_presigned_url(
        "put_object",
        Params={"Bucket": BUCKET, "Key": key, "ContentType": ctype,
                "StorageClass": STORAGE_CLASS},
        ExpiresIn=3600,
    )
    return _resp(200, {"url": url, "key": key,
                       "headers": {"Content-Type": ctype, "x-amz-storage-class": STORAGE_CLASS}})
