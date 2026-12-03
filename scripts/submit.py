#!/usr/bin/env python3
"""根据 Release 产物生成扩展清单草稿。

用法：
    python scripts/submit.py \
      --url https://github.com/owner/repo/releases/download/1.0.0/Extension.zip \
      --identifier Example.Extension \
      --extension-id ExampleExtension \
      --version 1.0.0 \
      --author Example \
      --license MIT \
      --name "示例扩展" \
      --description "示例简介"
"""
from __future__ import annotations

import argparse
import hashlib
import json
import re
import sys
import urllib.error
import urllib.request
from datetime import datetime, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
MANIFEST_DIR = ROOT / "manifests"
MAX_ARCHIVE_BYTES = 20 * 1024 * 1024
IDENTIFIER_RE = re.compile(r"^[A-Za-z0-9]+(?:_[A-Za-z0-9]+)*\.[A-Za-z0-9]+(?:_[A-Za-z0-9]+)*$")
VERSION_RE = re.compile(r"^[A-Za-z0-9][A-Za-z0-9._+-]{0,63}$")


def download(url: str) -> bytes:
    request = urllib.request.Request(
        url, headers={"User-Agent": "sra-extension-submit/1.0"}
    )
    with urllib.request.urlopen(request, timeout=60) as response:
        data = response.read(MAX_ARCHIVE_BYTES + 1)
    if len(data) > MAX_ARCHIVE_BYTES:
        raise SystemExit(f"[ERROR] 产物超过 {MAX_ARCHIVE_BYTES} 字节上限")
    return data


def main() -> int:
    parser = argparse.ArgumentParser(description="生成 SRA 扩展清单草稿")
    parser.add_argument("--url", required=True, help="产物 HTTPS 直链")
    parser.add_argument("--identifier", required=True, help="Publisher.Extension")
    parser.add_argument("--extension-id", required=True, help="运行时 @extension id")
    parser.add_argument("--version", required=True)
    parser.add_argument("--author", required=True)
    parser.add_argument("--license", required=True, help="SPDX 标识")
    parser.add_argument("--name", help="zh-CN 显示名，默认使用 identifier")
    parser.add_argument("--description", default="", help="zh-CN 简介")
    parser.add_argument("--homepage")
    parser.add_argument("--sra", default=">=2.24.1,<3.0.0", help="PEP 440 版本范围")
    parser.add_argument("--extension-api", type=int, default=1)
    parser.add_argument("--python", default="3.12")
    parser.add_argument("--capabilities", default="operator", help="逗号分隔")
    parser.add_argument("--notes", default="")
    parser.add_argument("--published-at", help="默认当前时间")
    parser.add_argument("--output", help="输出路径，默认按 identifier/version 计算")
    parser.add_argument("--force", action="store_true", help="允许覆盖输出文件")
    args = parser.parse_args()

    if not args.url.startswith("https://"):
        raise SystemExit("[ERROR] 只接受 HTTPS 产物地址")
    if not IDENTIFIER_RE.match(args.identifier):
        raise SystemExit("[ERROR] identifier 必须形如 Publisher.Extension")
    if not VERSION_RE.match(args.version):
        raise SystemExit("[ERROR] version 格式非法")

    print(f"下载产物: {args.url}")
    try:
        data = download(args.url)
    except (urllib.error.URLError, TimeoutError) as exc:
        raise SystemExit(f"[ERROR] 下载失败: {exc}") from exc
    sha256 = hashlib.sha256(data).hexdigest()
    print(f"sha256: {sha256}")
    print(f"size:   {len(data)}")

    publisher, extension = args.identifier.split(".", 1)
    manifest = {
        "schema_version": 1,
        "identifier": args.identifier,
        "extension_id": args.extension_id,
        "version": args.version,
        "display": {
            "zh-CN": {
                "name": args.name or args.identifier,
                "description": args.description,
            }
        },
        "author": args.author,
        "license": args.license,
        "artifact": {
            "url": args.url,
            "sha256": sha256,
            "size": len(data),
        },
        "compatibility": {
            "sra": args.sra,
            "extension_api": args.extension_api,
            "python": args.python,
        },
        "capabilities": [item.strip() for item in args.capabilities.split(",") if item.strip()],
        "python_dependencies": [],
        "release_notes": args.notes,
        "published_at": args.published_at or datetime.now(timezone.utc).isoformat(timespec="seconds").replace("+00:00", "Z"),
    }
    if args.homepage:
        manifest["homepage"] = args.homepage

    output = Path(args.output) if args.output else (
        MANIFEST_DIR / args.identifier[0].lower() / publisher / extension / args.version / "extension.json"
    )
    if not output.is_absolute():
        output = ROOT / output
    if output.exists() and not args.force:
        raise SystemExit(f"[ERROR] 已存在 {output}，请使用新版本号或加 --force")

    output.parent.mkdir(parents=True, exist_ok=True)
    output.write_text(json.dumps(manifest, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    print(f"[OK] 已生成 {output}")
    print("下一步：补充 display/homepage 等信息，运行 validate.py 后提交 PR")
    return 0


if __name__ == "__main__":
    sys.exit(main())
