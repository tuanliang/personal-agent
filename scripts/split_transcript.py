#!/usr/bin/env python3
"""把飞书妙记逐字稿按章节时间轴切分，写入 vault 的独立 Markdown 文件。

用法：
    python3 scripts/split_transcript.py \
        --transcript .runtime-state/minutes/.../transcript.txt \
        --chapters chapters.json \
        --out-dir vault/sources/articles/<slug>

章节 JSON 格式见 vault/skills/podcast-transcribe/references/chapters-example.json
"""

from __future__ import annotations

import argparse
import json
import re
from pathlib import Path

SPEAKER_RE = re.compile(r"^Speaker\s+(\d+)\s+(\d{1,2}):(\d{2}):(\d{2})\.(\d{3})\s*$")


def hms_to_secs(value: str) -> int:
    parts = [int(p) for p in value.strip().split(":")]
    if len(parts) == 3:
        return parts[0] * 3600 + parts[1] * 60 + parts[2]
    if len(parts) == 2:
        return parts[0] * 60 + parts[1]
    return int(parts[0])


def parse_blocks(raw: str) -> list[tuple[int, int, str, list[str]]]:
    """返回 (起始秒, speaker 序号, 时间戳字符串, 内容行)。"""
    blocks: list[tuple[int, int, str, list[str]]] = []
    current: tuple[int, int, str, list[str]] | None = None
    for line in raw.splitlines():
        m = SPEAKER_RE.match(line.strip())
        if m:
            if current is not None:
                blocks.append(current)
            secs = int(m.group(2)) * 3600 + int(m.group(3)) * 60 + int(m.group(4))
            current = (secs, int(m.group(1)), line.strip(), [])
        elif current is not None:
            current[3].append(line)
    if current is not None:
        blocks.append(current)
    return blocks


def render(blocks: list[tuple[int, int, str, list[str]]], names: dict[str, str]) -> str:
    chunks: list[str] = []
    for _, spk, stamp, lines in blocks:
        body = "\n".join(lines).strip()
        if not body:
            continue
        name = names.get(str(spk), f"Speaker {spk}")
        rel = stamp.split()[-1]
        chunks.append(f"**{name} {rel}**\n{body}")
    return "\n\n".join(chunks)


def slugify(text: str, limit: int = 40) -> str:
    return re.sub(r"[^\w\u4e00-\u9fff]+", "-", text).strip("-")[:limit]


def main() -> int:
    ap = argparse.ArgumentParser(description="按章节切分逐字稿")
    ap.add_argument("--transcript", required=True, help="transcript.txt 路径")
    ap.add_argument("--chapters", required=True, help="章节定义 JSON 路径")
    ap.add_argument("--out-dir", required=True, help="输出目录（建议 vault/sources/articles/<slug>）")
    ap.add_argument("--no-full", action="store_true", help="不生成 00-full-transcript.md")
    args = ap.parse_args()

    raw = Path(args.transcript).read_text(encoding="utf-8")
    cfg = json.loads(Path(args.chapters).read_text(encoding="utf-8"))

    speaker_names = {str(i + 1): n for i, n in enumerate(cfg.get("speakers", []))}
    slug = cfg.get("slug", "podcast")
    title = cfg.get("title", slug)
    episode_url = cfg.get("episode_url", "")

    blocks = parse_blocks(raw)
    if not blocks:
        print("[error] 逐字稿里没解析到 Speaker 段落，请检查文件格式")
        return 1

    out_dir = Path(args.out_dir)
    out_dir.mkdir(parents=True, exist_ok=True)
    total = 0

    for ch in cfg["chapters"]:
        lo, hi = hms_to_secs(ch["start"]), hms_to_secs(ch["end"])
        picked = [b for b in blocks if lo <= b[0] < hi]
        if not picked:
            print(f"[skip] {ch['index']} {ch['title']}（该区间无发言）")
            continue
        body = render(picked, speaker_names)
        total += len(body)
        doc = (
            "---\n"
            "type: podcast-chapter\n"
            f"title: {ch['title']}\n"
            f"source: {title}\n"
            f"episode_url: {episode_url}\n"
            f"module: {ch.get('module', '')}\n"
            f"time_range: {ch['start']} - {ch['end']}\n"
            f"chapter_index: {ch['index']}/{len(cfg['chapters'])}\n"
            f"speakers: [{', '.join(cfg.get('speakers', []))}]\n"
            "status: unread\n"
            f"tags: [逐字稿, {slug}]\n"
            f"ingested_at: {ch.get('ingested_at', '')}\n"
            "---\n\n"
            f"# {ch['index']}. {ch['title']}（{ch['start']} - {ch['end']}）\n\n"
            f"> {ch.get('module', '')} ｜ 逐字稿来源：飞书妙记（{len(picked)} 段发言，保留原始口语助词）\n\n"
            f"## 逐字稿原文\n\n{body}\n"
        )
        path = out_dir / f"{ch['index']}-{slugify(ch['title'])}.md"
        path.write_text(doc, encoding="utf-8")
        print(f"[ok] {path.name}  {len(body)} 字, {len(picked)} 段")

    if not args.no_full:
        full = render(blocks, speaker_names)
        full_doc = (
            "---\n"
            "type: podcast-transcript\n"
            f"title: {title} 完整逐字稿\n"
            f"episode_url: {episode_url}\n"
            f"speakers: [{', '.join(cfg.get('speakers', []))}]\n"
            "status: unread\n"
            f"tags: [完整逐字稿, {slug}]\n"
            "---\n\n"
            f"# {title} 完整逐字稿\n\n"
            "> 转写来源：飞书妙记（自动语音识别，保留原始口语与语气助词，未做删减改写）\n\n"
            f"## 全文\n\n{full}\n"
        )
        (out_dir / "00-full-transcript.md").write_text(full_doc, encoding="utf-8")
        print(f"[ok] 00-full-transcript.md  {len(full)} 字, {len(blocks)} 段")

    print(f"章节正文合计 {total} 字")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
