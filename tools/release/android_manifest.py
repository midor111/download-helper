"""生成 / 校验应用内更新清单（android-update.json）。"""
from __future__ import annotations

import argparse
import hashlib
import json
import re
import sys
from pathlib import Path


def sha256_file(path: Path) -> str:
    h = hashlib.sha256()
    with path.open("rb") as f:
        for chunk in iter(lambda: f.read(64 * 1024), b""):
            h.update(chunk)
    return h.hexdigest()


def build_manifest(apk: Path, package_name: str, version_code: int, version_name: str) -> dict:
    if not apk.is_file() or apk.stat().st_size <= 0:
        raise ValueError(f"APK 不存在或为空：{apk}")
    if version_code <= 0:
        raise ValueError("versionCode 必须是正整数")
    if not version_name.strip():
        raise ValueError("versionName 不能为空")
    return {
        "schema": 1,
        "package": package_name,
        "versionCode": version_code,
        "versionName": version_name.strip(),
        "apk": apk.name,
        "sha256": sha256_file(apk),
        "size": apk.stat().st_size,
    }


def verify_manifest(manifest_path: Path, apk: Path, expected_code: int | None = None, expected_name: str | None = None) -> dict:
    data = json.loads(manifest_path.read_text(encoding="utf-8"))
    if data.get("schema") != 1:
        raise ValueError("schema 必须是 1")
    if data.get("package") != "io.github.downloadhelper.mobile":
        raise ValueError("package 与安卓 applicationId 不一致")
    if data.get("apk") != apk.name:
        raise ValueError(f"manifest.apk={data.get('apk')!r} 与实际文件名 {apk.name!r} 不一致")
    if not re.fullmatch(r"[0-9a-f]{64}", str(data.get("sha256", ""))):
        raise ValueError("sha256 必须是 64 位小写十六进制")
    if data.get("size") != apk.stat().st_size:
        raise ValueError("manifest.size 与实际 APK 大小不一致")
    if data["sha256"] != sha256_file(apk):
        raise ValueError("manifest.sha256 与实际 APK 摘要不一致")
    if expected_code is not None and data.get("versionCode") != expected_code:
        raise ValueError("manifest.versionCode 与构建版本不一致")
    if expected_name is not None and data.get("versionName") != expected_name:
        raise ValueError("manifest.versionName 与构建版本不一致")
    if not isinstance(data.get("versionCode"), int) or data["versionCode"] <= 0:
        raise ValueError("versionCode 必须是正整数")
    return data


def main(argv: list[str] | None = None) -> int:
    p = argparse.ArgumentParser()
    sub = p.add_subparsers(dest="cmd", required=True)
    gen = sub.add_parser("generate")
    gen.add_argument("--apk", type=Path, required=True)
    gen.add_argument("--out", type=Path, required=True)
    gen.add_argument("--version-code", type=int, required=True)
    gen.add_argument("--version-name", required=True)
    ver = sub.add_parser("verify")
    ver.add_argument("--manifest", type=Path, required=True)
    ver.add_argument("--apk", type=Path, required=True)
    ver.add_argument("--version-code", type=int)
    ver.add_argument("--version-name")
    args = p.parse_args(argv)
    try:
        if args.cmd == "generate":
            data = build_manifest(args.apk, "io.github.downloadhelper.mobile", args.version_code, args.version_name)
            args.out.parent.mkdir(parents=True, exist_ok=True)
            args.out.write_text(json.dumps(data, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
            verify_manifest(args.out, args.apk, args.version_code, args.version_name)
        else:
            verify_manifest(args.manifest, args.apk, args.version_code, args.version_name)
    except (OSError, ValueError, KeyError, json.JSONDecodeError) as exc:
        print(f"android-update manifest error: {exc}", file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())