"""发布版本规则：安卓 versionCode 严格递增，Windows portable 独立版本、独立 tag。"""
from __future__ import annotations

import argparse
import re
import sys
from pathlib import Path

# 每次升级只需移动这个版本；旧版 tag（如 v0.7.0-android.3）只作为历史记录，不能再用于新构建。
BASE_VERSION = (0, 8, 0)
BASE_ANDROID_REVISION = 5
# Windows portable 包有自己的版本号；只有发布 Windows 包时才递增，不受安卓修订号影响。
WINDOWS_VERSION = "0.8.1"


def version_code(major: int, minor: int, patch: int, revision: int) -> int:
    """把语义版本的安卓轮次压成递增整数。versionCode 最大允许 2_100_000_000（Android 限制）。"""
    if not (0 <= minor < 1000 and 0 <= patch < 1000 and 0 <= revision < 100):
        raise ValueError("minor/patch 必须 <1000，revision 必须 <100；否则版本码会产生歧义")
    code = ((major * 1000 + minor) * 1000 + patch) * 100 + revision
    if not (1 <= code <= 2_100_000_000):
        raise ValueError("versionCode 超出 Android 允许范围")
    return code


def next_tag(major: int, minor: int, patch: int, revision: int) -> str:
    return f"v{major}.{minor}.{patch}-android.{revision}"


def planned_release() -> tuple[int, str, str]:
    code = version_code(*BASE_VERSION, BASE_ANDROID_REVISION)
    name = ".".join(str(part) for part in BASE_VERSION)
    return code, name, f"v{WINDOWS_VERSION}"


def validate_against_existing(existing_tags: list[str], planned_code: int, planned_tag: str) -> None:
    """拒绝覆盖旧发布 tag，也拒绝 versionCode 不高于历史安卓构建的候选。"""
    if planned_tag in existing_tags:
        raise ValueError(f"tag {planned_tag} 已存在：请递增 Windows 发布版本，不能覆盖已发布版本")
    # 旧安卓版本线的 vX.Y.Z-android.N 对应 versionCode X/Y/Z/N；更早的正式发布实际是 1。
    previous = []
    for tag in existing_tags:
        m = re.fullmatch(r"v(\d+)\.(\d+)\.(\d+)-android\.(\d+)", tag)
        if m:
            major, minor, patch, revision = (int(part) for part in m.groups())
            if minor < 1000 and patch < 1000 and revision < 100:
                previous.append(version_code(major, minor, patch, revision))
        elif re.fullmatch(r"v\d+\.\d+\.\d+", tag):
            previous.append(1)
        else:
            continue
    if previous and planned_code <= max(previous):
        raise ValueError(f"versionCode {planned_code} 必须大于历史最大值 {max(previous)}：请递增 BASE_ANDROID_REVISION，否则已装用户收不到更新")


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="计算 DL Helper 安卓构建版本与 Windows 发布版本")
    parser.add_argument("--tag", action="store_true", help="输出建议发布 tag")
    parser.add_argument("--windows-version", action="store_true", help="输出当前 Windows 发布版本（与安卓 versionCode 独立递增）")
    parser.add_argument("--github-output", type=Path, help="写入 GITHUB_OUTPUT 文件")
    parser.add_argument("--check-existing", help="已有 tag 列表文件（每行一个）")
    parser.add_argument("--code", type=int, help="只校验给定的 versionCode")
    args = parser.parse_args(argv)
    if args.windows_version:
        print(WINDOWS_VERSION)
        return 0
    code, name, tag = planned_release()
    if args.code is not None:
        code = args.code
    if args.check_existing:
        existing = [line.strip() for line in Path(args.check_existing).read_text(encoding="utf-8").splitlines() if line.strip()]
        try:
            validate_against_existing(existing, code, tag)
        except ValueError as exc:
            print(str(exc), file=sys.stderr)
            return 2
    if args.tag:
        print(tag)
    elif args.github_output:
        with args.github_output.open("a", encoding="utf-8") as out:
            out.write(f"versionCode={code}\nversionName={name}\ntag={tag}\n")
            out.write(f"windowsVersion={WINDOWS_VERSION}\n")
    else:
        print(f"versionCode={code} versionName={name} tag={tag}")
        print(f"windowsVersion={WINDOWS_VERSION}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
