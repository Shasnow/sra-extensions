#!/usr/bin/env python3
"""校验扩展清单与产物。

用法：
    python scripts/validate.py --all
    python scripts/validate.py --changed
    python scripts/validate.py manifests/y/YukkiSSYB/CurrencyWarsPlus/plusv1/extension.json
"""
from __future__ import annotations

import argparse
import hashlib
import io
import json
import os
import re
import stat
import subprocess
import sys
import urllib.error
import urllib.request
import zipfile
from datetime import datetime
from pathlib import Path, PurePosixPath

ROOT = Path(__file__).resolve().parents[1]
MANIFEST_DIR = ROOT / "manifests"
SCHEMA_PATH = ROOT / "schemas" / "extension.schema.json"
RESERVED_IDS_PATH = ROOT / "reserved-ids.json"

MAX_ARCHIVE_BYTES = 20 * 1024 * 1024
MAX_UNCOMPRESSED_BYTES = 100 * 1024 * 1024
MAX_FILES = 5000
MAX_PATH_LENGTH = 200
BANNED_SUFFIXES = {".exe", ".dll", ".pyd", ".pyc", ".so", ".dylib"}
BANNED_DIRS = {"__pycache__"}
IDENTIFIER_RE = re.compile(r"^[A-Za-z0-9]+(?:_[A-Za-z0-9]+)*\.[A-Za-z0-9]+(?:_[A-Za-z0-9]+)*$")
VERSION_RE = re.compile(r"^[A-Za-z0-9][A-Za-z0-9._+-]{0,63}$")


class ValidationError(Exception):
    pass


def log(message: str) -> None:
    print(message, flush=True)


def load_json(path: Path) -> dict:
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError) as exc:
        raise ValidationError(f"无法读取 JSON: {exc}") from exc


def parse_timestamp(value: str) -> datetime:
    try:
        return datetime.fromisoformat(value.replace("Z", "+00:00"))
    except ValueError as exc:
        raise ValidationError(f"published_at 不是合法的 ISO 8601 时间: {value!r}") from exc


def check_schema(data: dict) -> None:
    try:
        import jsonschema
    except ImportError as exc:
        raise ValidationError("缺少依赖 jsonschema，请先 pip install jsonschema") from exc

    schema = load_json(SCHEMA_PATH)
    validator = jsonschema.Draft202012Validator(
        schema, format_checker=jsonschema.FormatChecker()
    )
    errors = sorted(validator.iter_errors(data), key=lambda item: list(item.path))
    if errors:
        details = "\n".join(
            f"  - {'.'.join(str(part) for part in error.path) or '<root>'}: {error.message}"
            for error in errors
        )
        raise ValidationError(f"Schema 校验失败:\n{details}")


def check_path(path: Path, identifier: str, version: str) -> None:
    publisher, extension = identifier.split(".", 1)
    expected = MANIFEST_DIR / identifier[0].lower() / publisher / extension / version / "extension.json"
    if path.resolve() != expected.resolve():
        raise ValidationError(
            "清单路径不符合规则\n"
            f"  期望: {expected.relative_to(ROOT).as_posix()}\n"
            f"  实际: {path.resolve().relative_to(ROOT).as_posix()}"
        )


def download(url: str) -> bytes:
    request = urllib.request.Request(
        url, headers={"User-Agent": "sra-extension-validator/1.0"}
    )
    try:
        with urllib.request.urlopen(request, timeout=60) as response:
            data = response.read(MAX_ARCHIVE_BYTES + 1)
    except (urllib.error.URLError, TimeoutError) as exc:
        raise ValidationError(f"产物下载失败: {url} ({exc})") from exc
    if len(data) > MAX_ARCHIVE_BYTES:
        raise ValidationError(f"产物超过 {MAX_ARCHIVE_BYTES} 字节上限")
    return data


def check_archive(data: bytes, manifest: dict) -> None:
    identifier = manifest["identifier"]
    expected_hash = manifest["artifact"]["sha256"]
    expected_size = manifest["artifact"]["size"]

    if len(data) != expected_size:
        raise ValidationError(f"size 不匹配: 清单 {expected_size}，实际 {len(data)}")
    actual_hash = hashlib.sha256(data).hexdigest()
    if actual_hash != expected_hash:
        raise ValidationError(f"sha256 不匹配: 清单 {expected_hash}，实际 {actual_hash}")

    try:
        archive = zipfile.ZipFile(io.BytesIO(data))
    except zipfile.BadZipFile as exc:
        raise ValidationError("产物不是合法的 zip") from exc

    with archive:
        infos = archive.infolist()
        if not infos:
            raise ValidationError("产物为空")
        if len(infos) > MAX_FILES:
            raise ValidationError(f"文件数超过上限 {MAX_FILES}")
        names = [info.filename for info in infos]
        if len(names) != len(set(names)):
            raise ValidationError("产物包含重复路径")
        if sum(info.file_size for info in infos) > MAX_UNCOMPRESSED_BYTES:
            raise ValidationError("解压后体积超过上限")

        for info in infos:
            name = info.filename
            if len(name) > MAX_PATH_LENGTH:
                raise ValidationError(f"路径过长: {name}")
            pure = PurePosixPath(name)
            if pure.is_absolute() or ".." in pure.parts:
                raise ValidationError(f"非法路径: {name}")
            mode = info.external_attr >> 16
            if stat.S_ISLNK(mode):
                raise ValidationError(f"不允许符号链接: {name}")
            suffix = pure.suffix.lower()
            if suffix in BANNED_SUFFIXES:
                raise ValidationError(f"不允许的文件类型: {name}")
            if BANNED_DIRS.intersection(pure.parts):
                raise ValidationError(f"不允许的目录: {name}")
            if info.file_size > MAX_UNCOMPRESSED_BYTES:
                raise ValidationError(f"单文件过大: {name}")

        roots = {PurePosixPath(name).parts[0] for name in names}
        if roots != {identifier}:
            raise ValidationError(f"zip 顶层目录必须只有一个且等于 {identifier}，实际: {sorted(roots)}")

        inner_path = f"{identifier}/extension.json"
        if inner_path not in names:
            raise ValidationError(f"产物缺少 {inner_path}")
        try:
            inner = json.loads(archive.read(inner_path).decode("utf-8"))
        except (json.JSONDecodeError, UnicodeDecodeError) as exc:
            raise ValidationError(f"{inner_path} 不是合法 JSON") from exc
        for field in ("identifier", "version", "extension_id"):
            if inner.get(field) != manifest.get(field):
                raise ValidationError(
                    f"{inner_path} 的 {field} 与仓库清单不一致: "
                    f"{inner.get(field)!r} != {manifest.get(field)!r}"
                )

        for info in infos:
            if not info.filename.endswith(".py"):
                continue
            source = archive.read(info.filename)
            try:
                compile(source, info.filename, "exec")
            except SyntaxError as exc:
                raise ValidationError(f"Python 语法错误 {info.filename}: {exc}") from exc


def collect_manifests() -> dict[Path, dict]:
    result: dict[Path, dict] = {}
    if not MANIFEST_DIR.is_dir():
        return result
    for path in sorted(MANIFEST_DIR.rglob("extension.json")):
        try:
            data = load_json(path)
        except ValidationError as exc:
            log(f"[WARN] 跳过无法解析的清单 {path}: {exc}")
            continue
        result[path] = data
    return result


def changed_manifests() -> list[Path]:
    base = os.environ.get("GITHUB_BASE_REF") or "main"
    candidates = [
        ["git", "diff", "--name-only", "--diff-filter=ACMR", f"origin/{base}...HEAD", "--", "manifests"],
        ["git", "diff", "--name-only", "--diff-filter=ACMR", "HEAD^", "HEAD", "--", "manifests"],
    ]
    for command in candidates:
        try:
            output = subprocess.check_output(command, cwd=ROOT, text=True, stderr=subprocess.DEVNULL)
        except (subprocess.CalledProcessError, FileNotFoundError):
            continue
        paths = [ROOT / line.strip() for line in output.splitlines() if line.strip().endswith("extension.json")]
        return [path for path in paths if path.is_file()]
    raise ValidationError("无法计算变更清单，请在 PR 中先 fetch 目标分支，或直接传入路径")


def validate_one(path: Path, data: dict, all_manifests: dict[Path, dict], reserved_ids: set[str],
                 skip_download: bool) -> None:
    check_schema(data)

    identifier = data["identifier"]
    version = data["version"]
    extension_id = data["extension_id"]

    if not IDENTIFIER_RE.match(identifier):
        raise ValidationError(f"identifier 格式非法: {identifier!r}")
    if not VERSION_RE.match(version):
        raise ValidationError(f"version 格式非法: {version!r}")
    check_path(path, identifier, version)

    if extension_id in reserved_ids:
        raise ValidationError(f"extension_id 与内置扩展冲突: {extension_id}")

    for other_path, other in all_manifests.items():
        if other_path == path:
            continue
        if other.get("extension_id") == extension_id and other.get("identifier") != identifier:
            raise ValidationError(
                f"extension_id {extension_id} 已被 {other.get('identifier')} 使用"
            )

    current_time = parse_timestamp(data["published_at"])
    siblings = [
        (other_path, other)
        for other_path, other in all_manifests.items()
        if other_path != path and other.get("identifier") == identifier
    ]
    for _, sibling in siblings:
        if sibling.get("version") == version:
            raise ValidationError(f"版本 {version} 已存在，不能修改已合并版本")
        try:
            sibling_time = parse_timestamp(sibling["published_at"])
        except (KeyError, ValidationError):
            continue
        if current_time < sibling_time:
            raise ValidationError(
                f"published_at 早于已有版本 {sibling.get('version')}，新版本必须不早于上一版本"
            )

    if skip_download:
        log(f"[SKIP] 已跳过产物校验: {identifier} {version}")
        return
    check_archive(download(data["artifact"]["url"]), data)


def main() -> int:
    parser = argparse.ArgumentParser(description="校验 SRA 扩展清单")
    parser.add_argument("paths", nargs="*", help="要校验的 extension.json 路径")
    parser.add_argument("--all", action="store_true", help="校验 manifests/ 下的全部清单")
    parser.add_argument("--changed", action="store_true", help="只校验当前分支相对目标分支变更的清单")
    parser.add_argument("--skip-download", action="store_true", help="跳过产物下载与哈希校验")
    args = parser.parse_args()

    try:
        reserved = set(load_json(RESERVED_IDS_PATH).get("ids", []))
        all_manifests = collect_manifests()

        if args.paths:
            targets = [Path(item) if Path(item).is_absolute() else ROOT / item for item in args.paths]
        elif args.changed:
            targets = changed_manifests()
        elif args.all:
            targets = sorted(all_manifests)
        else:
            parser.error("需要指定清单路径，或使用 --all / --changed")

        if not targets:
            log("[OK] 没有需要校验的清单")
            return 0

        failures = 0
        for path in targets:
            try:
                data = all_manifests.get(path) or load_json(path)
                validate_one(path, data, all_manifests, reserved, args.skip_download)
                log(f"[OK] {path.resolve().relative_to(ROOT).as_posix()}")
            except ValidationError as exc:
                failures += 1
                log(f"[FAIL] {path}: {exc}")
            except Exception as exc:  # noqa: BLE001 - 保证单个清单失败不影响其余清单
                failures += 1
                log(f"[FAIL] {path}: 未预期错误: {exc}")

        log(f"\n共 {len(targets)} 个清单，失败 {failures} 个")
        return 1 if failures else 0
    except ValidationError as exc:
        log(f"[FAIL] {exc}")
        return 1


if __name__ == "__main__":
    sys.exit(main())
