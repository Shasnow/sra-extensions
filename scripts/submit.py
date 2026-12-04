#!/usr/bin/env python3
"""生成 SRA 扩展清单草稿。

交互式（推荐首次使用，按提示逐项填写）：
    python scripts/submit.py --interactive

非交互式：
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
import io
import json
import re
import sys
import urllib.error
import urllib.parse
import urllib.request
import zipfile
from datetime import datetime, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
MANIFEST_DIR = ROOT / "manifests"
MAX_ARCHIVE_BYTES = 20 * 1024 * 1024
IDENTIFIER_RE = re.compile(r"^[A-Za-z0-9]+(?:_[A-Za-z0-9]+)*\.[A-Za-z0-9]+(?:_[A-Za-z0-9]+)*$")
EXTENSION_ID_RE = re.compile(r"^[A-Za-z][A-Za-z0-9_]*$")
VERSION_RE = re.compile(r"^[A-Za-z0-9][A-Za-z0-9._+-]{0,63}$")

CAPABILITIES = ("operator", "filesystem", "network", "subprocess", "notification")
LANGUAGES = ("zh-CN", "en-US", "ru-RU")


# ── 通用工具 ──

def now_iso() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="seconds").replace("+00:00", "Z")


def download(url: str) -> bytes:
    request = urllib.request.Request(
        url, headers={"User-Agent": "sra-extension-submit/1.0"}
    )
    with urllib.request.urlopen(request, timeout=60) as response:
        data = response.read(MAX_ARCHIVE_BYTES + 1)
    if len(data) > MAX_ARCHIVE_BYTES:
        raise SystemExit(f"[ERROR] 产物超过 {MAX_ARCHIVE_BYTES} 字节上限")
    return data


def fetch_artifact(url: str) -> bytes:
    print(f"下载产物: {url}")
    try:
        return download(url)
    except (urllib.error.URLError, TimeoutError, OSError) as exc:
        raise SystemExit(f"[ERROR] 下载失败: {exc}") from exc


def inspect_archive(data: bytes) -> dict[str, str]:
    """从产物中尽力推断清单字段，读取失败时返回空字典。"""
    try:
        archive = zipfile.ZipFile(io.BytesIO(data))
    except zipfile.BadZipFile:
        return {}

    result: dict[str, str] = {}
    with archive:
        names = archive.namelist()
        roots = {name.split("/", 1)[0] for name in names if name.split("/", 1)[0]}
        if len(roots) != 1:
            return result
        root = next(iter(roots))
        if IDENTIFIER_RE.match(root):
            result["identifier"] = root
        inner = f"{root}/extension.json"
        if inner not in names:
            return result
        try:
            manifest = json.loads(archive.read(inner).decode("utf-8"))
        except (zipfile.BadZipFile, json.JSONDecodeError, UnicodeDecodeError):
            return result
        if not isinstance(manifest, dict):
            return result
        for key in ("identifier", "extension_id", "version", "author", "license"):
            value = manifest.get(key)
            if isinstance(value, str) and value.strip():
                result[key] = value.strip()
        display = manifest.get("display")
        if isinstance(display, dict):
            for lang in LANGUAGES:
                entry = display.get(lang)
                if not isinstance(entry, dict):
                    continue
                if isinstance(entry.get("name"), str) and entry["name"].strip():
                    result[f"name_{lang}"] = entry["name"].strip()
                if isinstance(entry.get("description"), str):
                    result[f"description_{lang}"] = entry["description"].strip()
    return result


def version_from_url(url: str) -> str:
    match = re.search(r"/download/([^/]+)/", url)
    if not match:
        return ""
    value = urllib.parse.unquote(match.group(1))
    return value if VERSION_RE.match(value) else ""


def derive_extension_id(identifier: str) -> str:
    part = identifier.split(".", 1)[-1]
    cleaned = re.sub(r"[^A-Za-z0-9_]", "", part)
    if not cleaned or not cleaned[0].isalpha():
        cleaned = f"Ext{cleaned}"
    return cleaned


# ── 输入校验 ──

def check_https(value: str) -> str | None:
    return None if value.startswith("https://") else "必须是 HTTPS 地址"


def check_identifier(value: str) -> str | None:
    return None if IDENTIFIER_RE.match(value) else "格式应为 Publisher.Extension"


def check_extension_id(value: str) -> str | None:
    return None if EXTENSION_ID_RE.match(value) else "需以字母开头，只包含字母、数字和下划线"


def check_version(value: str) -> str | None:
    return None if VERSION_RE.match(value) else "只能包含字母、数字、点、下划线、加号和连字符"


def check_positive_int(value: str) -> str | None:
    return None if value.isdigit() and int(value) >= 1 else "必须是大于等于 1 的整数"


def check_timestamp(value: str) -> str | None:
    try:
        datetime.fromisoformat(value.replace("Z", "+00:00"))
    except ValueError:
        return "不是合法的 ISO 8601 时间，例如 2026-12-04T10:00:00Z"
    return None


def parse_capabilities(text: str) -> tuple[list[str], str | None]:
    items = [item.strip() for item in text.split(",") if item.strip()]
    invalid = [item for item in items if item not in CAPABILITIES]
    if invalid:
        return [], f"未知权限: {', '.join(invalid)}"
    return list(dict.fromkeys(items)), None


# ── 交互式收集 ──

def ask(prompt: str, default: str = "", *, required: bool = False,
        max_length: int | None = None, checker=None) -> str:
    """读取一项输入；回车使用默认值，Ctrl+C / EOF 取消。"""
    while True:
        hint = f" [{default}]" if default else ""
        try:
            answer = input(f"{prompt}{hint}: ").strip()
        except (EOFError, KeyboardInterrupt):
            print("\n已取消。")
            raise SystemExit(1)
        value = answer or default
        if required and not value:
            print("  不能为空，请重新输入。")
            continue
        if max_length is not None and len(value) > max_length:
            print(f"  长度不能超过 {max_length} 个字符。")
            continue
        if checker and value:
            message = checker(value)
            if message:
                print(f"  {message}")
                continue
        return value


def ask_capabilities(default: str) -> list[str]:
    print("  可选权限: " + ", ".join(CAPABILITIES))
    while True:
        text = ask("权限声明（逗号分隔）", default)
        items, error = parse_capabilities(text)
        if error:
            print(f"  {error}")
            continue
        return items


def collect_interactive(args: argparse.Namespace) -> dict:
    print("SRA 扩展清单向导：直接回车使用方括号中的默认值，Ctrl+C 取消。\n")

    url = args.url or ask("Release zip 直链（HTTPS）", required=True, checker=check_https)
    if args.url:
        print(f"Release zip 直链（HTTPS）: {url}")
    data = fetch_artifact(url)
    sha256 = hashlib.sha256(data).hexdigest()
    guess = inspect_archive(data)
    print(f"sha256: {sha256}")
    print(f"size:   {len(data)}")
    if not guess:
        print("提示：无法从压缩包读取 extension.json，以下字段需要手动填写。")
    print()

    identifier = ask("扩展标识 Publisher.Extension",
                     args.identifier or guess.get("identifier", ""),
                     required=True, checker=check_identifier)
    extension_id = ask("运行时扩展 id（@extension 注册名）",
                       args.extension_id or guess.get("extension_id")
                       or derive_extension_id(identifier),
                       required=True, checker=check_extension_id)
    version = ask("版本标签",
                  args.version or guess.get("version") or version_from_url(url),
                  required=True, checker=check_version)
    author = ask("作者/组织", args.author or guess.get("author", ""),
                 required=True, max_length=80)
    license_id = ask("许可证（SPDX）", args.license or guess.get("license") or "MIT",
                     required=True)

    name_zh = ask("中文显示名", args.name or guess.get("name_zh-CN") or identifier,
                  required=True, max_length=80)
    desc_zh = ask("中文简介", args.description or guess.get("description_zh-CN", ""),
                  max_length=500)
    name_en = ask("英文显示名（留空跳过）", guess.get("name_en-US", ""), max_length=80)
    desc_en = (ask("英文简介", guess.get("description_en-US", ""), max_length=500)
               if name_en else "")
    name_ru = ask("俄文显示名（留空跳过）", guess.get("name_ru-RU", ""), max_length=80)
    desc_ru = (ask("俄文简介", guess.get("description_ru-RU", ""), max_length=500)
               if name_ru else "")

    homepage = ask("项目主页（HTTPS，可留空）", args.homepage or "", checker=check_https)
    sra = ask("兼容的 SRA 版本范围", args.sra, required=True)
    extension_api = ask("扩展 API 版本", str(args.extension_api), required=True,
                        checker=check_positive_int)
    python = ask("Python 版本", args.python, required=True)
    capabilities = ask_capabilities(args.capabilities)
    notes = ask("更新说明（可留空）", args.notes, max_length=2000)
    published_at = ask("发布时间（ISO 8601）", args.published_at or now_iso(),
                       required=True, checker=check_timestamp)

    return {
        "url": url,
        "identifier": identifier,
        "extension_id": extension_id,
        "version": version,
        "author": author,
        "license": license_id,
        "name_zh": name_zh,
        "desc_zh": desc_zh,
        "name_en": name_en,
        "desc_en": desc_en,
        "name_ru": name_ru,
        "desc_ru": desc_ru,
        "homepage": homepage,
        "sra": sra,
        "extension_api": int(extension_api),
        "python": python,
        "capabilities": capabilities,
        "notes": notes,
        "published_at": published_at,
        "artifact_data": data,
        "sha256": sha256,
        "size": len(data),
    }


# ── 非交互式收集 ──

def collect_arguments(args: argparse.Namespace) -> dict:
    required = (
        ("--url", args.url), ("--identifier", args.identifier),
        ("--extension-id", args.extension_id), ("--version", args.version),
        ("--author", args.author), ("--license", args.license),
    )
    missing = [flag for flag, value in required if not value]
    if missing:
        raise SystemExit(f"[ERROR] 缺少参数: {', '.join(missing)}")

    for value, checker in ((args.url, check_https), (args.identifier, check_identifier),
                           (args.extension_id, check_extension_id),
                           (args.version, check_version)):
        message = checker(value)
        if message:
            raise SystemExit(f"[ERROR] {value!r}: {message}")
    if args.homepage:
        message = check_https(args.homepage)
        if message:
            raise SystemExit(f"[ERROR] --homepage: {message}")
    message = check_positive_int(str(args.extension_api))
    if message:
        raise SystemExit(f"[ERROR] --extension-api: {message}")
    message = check_timestamp(args.published_at or now_iso())
    if message:
        raise SystemExit(f"[ERROR] --published-at: {message}")
    capabilities, error = parse_capabilities(args.capabilities)
    if error:
        raise SystemExit(f"[ERROR] --capabilities: {error}")

    data = fetch_artifact(args.url)
    return {
        "url": args.url,
        "identifier": args.identifier,
        "extension_id": args.extension_id,
        "version": args.version,
        "author": args.author,
        "license": args.license,
        "name_zh": args.name or args.identifier,
        "desc_zh": args.description,
        "name_en": "",
        "desc_en": "",
        "name_ru": "",
        "desc_ru": "",
        "homepage": args.homepage or "",
        "sra": args.sra,
        "extension_api": args.extension_api,
        "python": args.python,
        "capabilities": capabilities,
        "notes": args.notes,
        "published_at": args.published_at or now_iso(),
        "artifact_data": data,
        "sha256": hashlib.sha256(data).hexdigest(),
        "size": len(data),
    }


# ── 生成与写入 ──

def build_manifest(values: dict) -> dict:
    display = {"zh-CN": {"name": values["name_zh"], "description": values["desc_zh"]}}
    if values["name_en"]:
        display["en-US"] = {"name": values["name_en"], "description": values["desc_en"]}
    if values["name_ru"]:
        display["ru-RU"] = {"name": values["name_ru"], "description": values["desc_ru"]}

    manifest = {
        "schema_version": 1,
        "identifier": values["identifier"],
        "extension_id": values["extension_id"],
        "version": values["version"],
        "display": display,
        "author": values["author"],
        "license": values["license"],
        "artifact": {
            "url": values["url"],
            "sha256": values["sha256"],
            "size": values["size"],
        },
        "compatibility": {
            "sra": values["sra"],
            "extension_api": values["extension_api"],
            "python": values["python"],
        },
        "capabilities": values["capabilities"],
        "python_dependencies": [],
        "release_notes": values["notes"],
        "published_at": values["published_at"],
    }
    if values["homepage"]:
        manifest["homepage"] = values["homepage"]
    return manifest


def resolve_output(values: dict, output: str | None) -> Path:
    if output:
        path = Path(output)
        return path if path.is_absolute() else ROOT / path
    publisher, extension = values["identifier"].split(".", 1)
    return (MANIFEST_DIR / values["identifier"][0].lower() / publisher / extension
            / values["version"] / "extension.json")


def confirm_overwrite(path: Path, interactive: bool) -> bool:
    if interactive:
        answer = ask(f"{path} 已存在，覆盖？(y/N)", "N")
        return answer.lower() in ("y", "yes")
    return False


def write_manifest(values: dict, args: argparse.Namespace) -> int:
    manifest = build_manifest(values)
    output = resolve_output(values, args.output)
    if output.exists() and not args.force:
        if not confirm_overwrite(output, args.interactive):
            raise SystemExit(f"[ERROR] 已存在 {output}，请使用新版本号或加 --force")

    output.parent.mkdir(parents=True, exist_ok=True)
    output.write_text(json.dumps(manifest, ensure_ascii=False, indent=2) + "\n",
                      encoding="utf-8")
    print(f"[OK] 已生成 {output}")
    print("下一步：运行 scripts/validate.py 校验，然后提交 PR")
    return 0


def main() -> int:
    parser = argparse.ArgumentParser(description="生成 SRA 扩展清单草稿")
    parser.add_argument("-i", "--interactive", action="store_true",
                        help="交互式逐项填写（推荐首次使用）")
    parser.add_argument("--url", help="产物 HTTPS 直链")
    parser.add_argument("--identifier", help="Publisher.Extension")
    parser.add_argument("--extension-id", help="运行时 @extension id")
    parser.add_argument("--version")
    parser.add_argument("--author")
    parser.add_argument("--license", help="SPDX 标识")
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

    values = collect_interactive(args) if args.interactive else collect_arguments(args)
    return write_manifest(values, args)


if __name__ == "__main__":
    sys.exit(main())
