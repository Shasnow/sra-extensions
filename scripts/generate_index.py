#!/usr/bin/env python3
"""从 manifests/ 生成客户端读取的 index.json。"""
from __future__ import annotations

import argparse
import json
import sys
from datetime import datetime, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
MANIFEST_DIR = ROOT / "manifests"


def load_json(path: Path) -> dict:
    return json.loads(path.read_text(encoding="utf-8"))


def build_index() -> dict:
    extensions: dict[str, dict] = {}
    displays: dict[str, dict[str, dict]] = {}
    for path in sorted(MANIFEST_DIR.rglob("extension.json")):
        manifest = load_json(path)
        identifier = manifest["identifier"]
        version = manifest["version"]
        status_path = path.parent / "status.json"
        status = load_json(status_path) if status_path.is_file() else {}

        entry = extensions.setdefault(
            identifier,
            {
                "identifier": identifier,
                "extension_id": manifest["extension_id"],
                "display": {},
                "author": manifest.get("author", ""),
                "capabilities": manifest.get("capabilities", []),
                "versions": {},
            },
        )
        displays.setdefault(identifier, {})[version] = manifest.get("display", {})
        entry["extension_id"] = manifest["extension_id"]
        entry["author"] = manifest.get("author", "")
        entry["capabilities"] = manifest.get("capabilities", [])
        entry["versions"][version] = {
            "download": manifest["artifact"]["url"],
            "sha256": manifest["artifact"]["sha256"],
            "size": manifest["artifact"]["size"],
            "sra": manifest["compatibility"]["sra"],
            "extension_api": manifest["compatibility"]["extension_api"],
            "published_at": manifest["published_at"],
            "yanked": bool(status.get("yanked", False)),
            "deprecated": status.get("deprecated"),
        }

    for identifier, entry in extensions.items():
        versions = entry["versions"]
        ordered = sorted(
            versions.items(),
            key=lambda item: datetime.fromisoformat(
                item[1]["published_at"].replace("Z", "+00:00")
            ),
        )
        entry["versions"] = dict(ordered)
        available = [version for version, info in ordered if not info["yanked"]]
        entry["latest"] = available[-1] if available else None
        latest = entry["latest"] or (ordered[-1][0] if ordered else None)
        entry["display"] = displays.get(identifier, {}).get(latest, {}) if latest else {}

    return {
        "schema_version": 1,
        "generated_at": datetime.now(timezone.utc).isoformat(timespec="seconds").replace("+00:00", "Z"),
        "extensions": dict(sorted(extensions.items())),
    }


def main() -> int:
    parser = argparse.ArgumentParser(description="生成 SRA 扩展索引")
    parser.add_argument("--output", default="dist/index.json", help="输出路径")
    args = parser.parse_args()

    index = build_index()
    output = Path(args.output)
    if not output.is_absolute():
        output = ROOT / output
    output.parent.mkdir(parents=True, exist_ok=True)
    output.write_text(json.dumps(index, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    print(f"[OK] 已生成 {output}，扩展数 {len(index['extensions'])}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
