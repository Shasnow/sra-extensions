#!/usr/bin/env python3
"""通过 Cloudflare R2 REST API 上传文件。

凭据：R2_ACCOUNT_ID、R2_API_TOKEN、R2_BUCKET。
"""
from __future__ import annotations

import argparse
import os
import sys
import urllib.error
import urllib.parse
import urllib.request
from pathlib import Path


def upload(path: Path, object_key: str, content_type: str) -> None:
    account_id = os.environ.get("R2_ACCOUNT_ID", "")
    token = os.environ.get("R2_API_TOKEN", "")
    bucket = os.environ.get("R2_BUCKET", "")
    missing = [name for name, value in {
        "R2_ACCOUNT_ID": account_id,
        "R2_API_TOKEN": token,
        "R2_BUCKET": bucket,
    }.items() if not value]
    if missing:
        raise SystemExit(f"[ERROR] 缺少环境变量: {', '.join(missing)}")

    url = (
        f"https://api.cloudflare.com/client/v4/accounts/{account_id}"
        f"/r2/buckets/{bucket}/objects/{urllib.parse.quote(object_key, safe='/.-')}"
    )
    request = urllib.request.Request(
        url,
        data=path.read_bytes(),
        method="PUT",
        headers={
            "Authorization": f"Bearer {token}",
            "Content-Type": content_type,
        },
    )
    try:
        with urllib.request.urlopen(request, timeout=60) as response:
            response.read()
    except urllib.error.HTTPError as exc:
        body = exc.read().decode("utf-8", errors="replace")
        raise SystemExit(f"[ERROR] 上传失败: HTTP {exc.code} {body}") from exc
    except urllib.error.URLError as exc:
        raise SystemExit(f"[ERROR] 上传失败: {exc.reason}") from exc
    print(f"[OK] r2://{bucket}/{object_key}")


def main() -> int:
    parser = argparse.ArgumentParser(description="上传文件到 Cloudflare R2")
    parser.add_argument("path", help="本地文件")
    parser.add_argument("object_key", help="对象键，例如 extensions/v1/index.json")
    parser.add_argument("--content-type", default="application/octet-stream")
    args = parser.parse_args()

    upload(Path(args.path), args.object_key, args.content_type)
    return 0


if __name__ == "__main__":
    sys.exit(main())
