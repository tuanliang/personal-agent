#!/usr/bin/env python3
"""从 .runtime-state/podcasts/ 生成去重后的批量转写清单。

自动跳过：
1. 内容完全重复的副本（size + 前 2MB MD5）
2. 已经存在 vault/sources/articles/<slug>/00-full-transcript.md 的期号
3. 已知的已处理 episode id（内置列表）
"""

from __future__ import annotations

import hashlib
import re
from pathlib import Path

PODCAST_DIR = Path(".runtime-state/podcasts")
ARTICLES_DIR = Path("vault/sources/articles")
OUT = Path(".runtime-state/episodes.tsv")

# 早期手动处理过的 12 期（小宇宙 episode id 前 24 位）
DONE_IDS = {
    "6b2e271fb49fa4e70d41ccdf",  # 轻刀快马 155
    "68e1266f8e321a0d6fe88efe",  # EP17 向死而在与向死而生
    "6835b94838dcc57c643f13a9",  # EP02 人生第二次开始
    "6aafef61ac389df82734dc43",  # EP30 放过自己
    "6afee260a4a79edf137bce77",  # EP34 人生没有那么多重要的选择
    "693a42b137f52a644e53aa6b",  # EP21 真正的成就
    "6ad04a6de742e36efcc33a48",  # EP31 我们知道生命有限
    "6af2d9205b7c4709bfe3f837",  # EP33 为什么别人过得好
    "6b044f70f5a3c747f63ad381",  # EP35 究竟怎样才算真正活过
    "6b14ceed1cf81347ed83bde0",  # EP37 把自己放在第一位
    "6b27938af59d3cbe2270d692",  # EP39 真实的生命体验
    "6b1cc00a8b841ef58e60d1ff",  # EP38 解决问题还是想赢
}

HEX24 = re.compile(r"^([0-9a-f]{24})")


def file_hash(path: Path) -> str:
    with path.open("rb") as fh:
        return hashlib.md5(fh.read(2_000_000)).hexdigest()[:12]


def existing_slugs() -> set[str]:
    if not ARTICLES_DIR.exists():
        return set()
    return {
        p.parent.name
        for p in ARTICLES_DIR.glob("*/00-full-transcript.md")
        if p.is_file()
    }


def main() -> None:
    groups: dict[tuple[int, str], list[Path]] = {}
    for f in sorted(PODCAST_DIR.glob("*.m4a")):
        groups.setdefault((f.stat().st_size, file_hash(f)), []).append(f)

    done_slugs = existing_slugs()
    rows: list[tuple[str, str]] = []
    skipped_done = 0
    skipped_existing = 0
    dups = 0

    for (_, _), files in groups.items():
        dups += len(files) - 1
        name = files[0].name
        m = HEX24.match(name)
        eid = m.group(1) if m else ""

        if eid and eid in DONE_IDS:
            skipped_done += 1
            continue

        slug = f"ep-{eid}" if eid else f"unknown-{name[:12]}"
        if slug in done_slugs:
            skipped_existing += 1
            continue

        url = f"https://www.xiaoyuzhoufm.com/episode/{eid}" if eid else "-"
        rows.append((name, f"{name}\t{slug}\t待填标题\t{url}"))

    rows.sort()
    lines = ["# 音频文件名\tslug\t标题\t小宇宙链接"] + [r[1] for r in rows]
    OUT.parent.mkdir(parents=True, exist_ok=True)
    OUT.write_text("\n".join(lines) + "\n", encoding="utf-8")

    print(f"唯一音频: {len(groups)}")
    print(f"重复副本: {dups}")
    print(f"已处理跳过（内置列表）: {skipped_done}")
    print(f"已处理跳过（已有逐字稿）: {skipped_existing}")
    print(f"待处理: {len(rows)}")
    print(f"清单已写入: {OUT}")


if __name__ == "__main__":
    main()
