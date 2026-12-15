"""安卓发布版本规则：与 GitHub tag 对齐，保证 versionCode 严格单调递增。"""
from __future__ import annotations

import argparse
import re
import sys
from pathlib import Path

# 每次升级只需移动这个版本；旧版 tag（如 v0.7.0-android.3）只作为历史记录，不能再用于新构建。
BASE_VERSION = (0, 8, 0)
BASE_ANDROID_REVISION = 4
VERSION_NAME = "0.8.0"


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
    name = f"{BASE_VERSION[0]}.{BASE_VERSION[1]}.{BASE_VERSION[2]}"
    return code, name, next_tag(*BASE_VERSION, BASE_ANDROID_REVISION)


def validate_against_existing(existing_tags: list[str], planned_code: int, planned_tag: str) -> None:
    """拒绝把新 APK 发到旧 tag 上，也拒绝 versionCode 不高于历史 Android 版本的候选构建。"""
    if planned_tag in existing_tags:
        raise ValueError(f"tag {planned_tag} 已存在：请递增 BASE_ANDROID_REVISION，不能覆盖已发布版本")
    # 历史规则：vX.Y.Z-android.N 的 versionCode 取 N；vX.Y.Z 合并发布的 APK 是 versionCode 1。
    previous = []
    for tag in existing_tags:
        m = re.fullmatch(r"v(\d+)\.(\d+)\.(\d+)-android\.(\d+)", tag)
        if m:
            previous.append(int(m.group(4)))
        elif re.fullmatch(r"v\d+\.\d+\.\d+", tag):
            previous.append(1)
        else:
            continue
    if previous and planned_code <= max(previous):
        raise ValueError(f"versionCode {planned_code} 必须大于历史最大值 {max(previous)}：请递增版本，否则已装用户收不到更新")


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="计算 DL Helper 安卓发布版本")
    parser.add_argument("--tag", action="store_true", help="输出建议发布 tag")
    parser.add_argument("--github-output", type=Path, help="写入 GITHUB_OUTPUT 文件")
    parser.add_argument("--check-existing", help="已有 tag 列表文件（每行一个）")
    parser.add_argument("--code", type=int, help="只校验给定的 versionCode")
    args = parser.parse_args(argv)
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
    else:
        print(f"versionCode={code} versionName={name} tag={tag}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
