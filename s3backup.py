#!/usr/bin/env python3
"""
s3backup.py - ファイル/フォルダを S3 Glacier Instant Retrieval にアップロードする個人用ツール

使い方:
  python s3backup.py <ファイルまたはフォルダ> [...] --bucket my-bucket [--prefix backup/] [--skip-existing]

認証情報は boto3 の標準の方法で読み込みます
(環境変数 AWS_ACCESS_KEY_ID など / ~/.aws/credentials / --profile)。
"""
import argparse
import sys
from pathlib import Path

import boto3
from boto3.s3.transfer import TransferConfig
from botocore.exceptions import ClientError

STORAGE_CLASS = "GLACIER_IR"  # S3 Glacier Instant Retrieval

# 大きいファイルは自動でマルチパート(並列)アップロード
TRANSFER_CONFIG = TransferConfig(
    multipart_threshold=64 * 1024 * 1024,
    multipart_chunksize=64 * 1024 * 1024,
    max_concurrency=8,
)


def iter_files(paths):
    """指定されたパスから (ローカルパス, S3キーの相対部分) を列挙する"""
    for p in paths:
        path = Path(p).expanduser()
        if path.is_file():
            yield path, path.name
        elif path.is_dir():
            base = path.resolve()
            for f in sorted(base.rglob("*")):
                if f.is_file() and not f.is_symlink():
                    # フォルダ名を先頭に残す: photos/2024/a.jpg
                    yield f, f"{base.name}/{f.relative_to(base).as_posix()}"
        else:
            print(f"[スキップ] 見つかりません: {p}", file=sys.stderr)


def exists_same_size(s3, bucket, key, size):
    try:
        head = s3.head_object(Bucket=bucket, Key=key)
        return head["ContentLength"] == size
    except ClientError as e:
        if e.response["Error"]["Code"] in ("404", "NoSuchKey", "NotFound"):
            return False
        raise


def main(argv=None):
    ap = argparse.ArgumentParser(description="S3 Glacier Instant Retrieval へバックアップ")
    ap.add_argument("paths", nargs="+", help="アップロードするファイル/フォルダ")
    ap.add_argument("--bucket", required=True, help="アップロード先バケット名")
    ap.add_argument("--prefix", default="", help="S3キーの先頭に付ける文字列 (例: backup/)")
    ap.add_argument("--profile", help="使用する AWS プロファイル名")
    ap.add_argument("--region", help="リージョン (例: ap-northeast-1)")
    ap.add_argument("--skip-existing", action="store_true",
                    help="同じキー・同じサイズのオブジェクトが既にあればスキップ")
    args = ap.parse_args(argv)

    session = boto3.Session(profile_name=args.profile, region_name=args.region)
    s3 = session.client("s3")

    prefix = args.prefix
    if prefix and not prefix.endswith("/"):
        prefix += "/"

    ok = skipped = failed = 0
    for local, rel in iter_files(args.paths):
        key = prefix + rel
        size = local.stat().st_size
        try:
            if args.skip_existing and exists_same_size(s3, args.bucket, key, size):
                print(f"[既存] s3://{args.bucket}/{key}")
                skipped += 1
                continue
            s3.upload_file(
                str(local), args.bucket, key,
                ExtraArgs={
                    "StorageClass": STORAGE_CLASS,
                    "ChecksumAlgorithm": "SHA256",  # 転送中の破損を検出
                },
                Config=TRANSFER_CONFIG,
            )
            print(f"[完了] {local} -> s3://{args.bucket}/{key} ({size:,} bytes)")
            ok += 1
        except (ClientError, OSError) as e:
            print(f"[失敗] {local}: {e}", file=sys.stderr)
            failed += 1

    print(f"\n完了 {ok} / スキップ {skipped} / 失敗 {failed}")
    return 1 if failed else 0


if __name__ == "__main__":
    sys.exit(main())
