#!/usr/bin/env python3
"""从小宇宙页面抓取原始中文标题，将 vault/sources/articles/ep-*/ 重命名为真实节目名。

用法：
    python3 scripts/fetch_episode_titles.py            # 只预览
    python3 scripts/fetch_episode_titles.py --apply    # 实际重命名 + 更新 frontmatter 与索引
"""

from __future__ import annotations

import argparse
import concurrent.futures
import html
import json
import re
import urllib.request
from pathlib import Path

ART = Path("vault/sources/articles")
IDX = Path("vault/memory/wiki/index.md")
CACHE = Path(".runtime-state/titles.json")

SUFFIX_RE = re.compile(r"\s*[|\-]\s*小宇宙\s*-\s*听播客，上小宇宙\s*$")


def fetch_title(eid: str) -> str | None:
    url = f"https://www.xiaoyuzhoufm.com/episode/{eid}"
    req = urllib.request.Request(
        url,
        headers={
            "User-Agent": (
                "Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) "
                "AppleWebKit/537.36 (KHTML, like Gecko) Chrome/126.0 Safari/537.36"
            )
        },
    )
    try:
        with urllib.request.urlopen(req, timeout=15) as resp:
            raw = resp.read().decode("utf-8", errors="ignore")
    except Exception:
        return None

    m = re.search(r"<title>(.*?)</title>", raw, re.S)
    if not m:
        return None
    title = html.unescape(m.group(1)).strip()
    title = SUFFIX_RE.sub("", title).strip()
    if not title or title == "小宇宙":
        return None
    return title


def split_title_and_show(full_title: str) -> tuple[str, str]:
    """拆分 '单集标题 - 播客名'，便于 frontmatter 分别记录 title 和 source。"""
    if " - " in full_title:
        ep_title, show = full_title.rsplit(" - ", 1)
        if ep_title.strip() and show.strip():
            return ep_title.strip(), show.strip()
    return full_title.strip(), ""


def make_slug(full_title: str, limit: int = 56) -> str:
    """将完整标题转成干净的中文目录名（去除 wikilink 保留字符如 #、|、: 等）。"""
    clean = re.sub(r'[\\/:*?"<>|｜#\s]+', "-", full_title)
    clean = re.sub(r"[！!？?，,。、《》「」【】()（）·：:”“'‘’]+", "-", clean)
    clean = re.sub(r"-+", "-", clean).strip("-")
    return clean[:limit].rstrip("-")


def update_transcript_markdown(path: Path, ep_title: str, show: str, new_slug: str, old_slug: str) -> None:
    text = path.read_text(encoding="utf-8")
    # Update frontmatter title
    text = re.sub(r"^title:.*$", f"title: {ep_title}", text, count=1, flags=re.M)
    # Update or insert source if show name known
    if show:
        if re.search(r"^source:.*$", text, flags=re.M):
            text = re.sub(r"^source:.*$", f"source: {show}", text, count=1, flags=re.M)
        else:
            text = re.sub(r"^(title:.*)$", rf"\1\nsource: {show}", text, count=1, flags=re.M)
    # Replace old slug in tags and H1 heading
    text = text.replace(old_slug, new_slug)
    text = re.sub(r"^# .*$", f"# {ep_title}" + (f" — {show}" if show else ""), text, count=1, flags=re.M)
    path.write_text(text, encoding="utf-8")


def rebuild_batch_index() -> int:
    """重建 vault/memory/wiki/index.md 的批量转写逐字稿索引分组。"""
    fixed_prefixes = ("damaige-", "xifu-", "xiaoyuzhou-", "2026")
    slugs = sorted(
        p.parent.name
        for p in ART.glob("*/00-full-transcript.md")
        if not p.parent.name.startswith(fixed_prefixes)
    )
    existing = IDX.read_text(encoding="utf-8")
    head = existing.split("## 批量转写逐字稿")[0].rstrip()

    lines = ["\n## 批量转写逐字稿（飞书妙记 · 小宇宙音频）\n"]
    for s in slugs:
        tf = ART / s / "00-full-transcript.md"
        title, show = s, ""
        for ln in tf.read_text(encoding="utf-8").splitlines()[:15]:
            if ln.startswith("title:"):
                title = ln.split(":", 1)[1].strip()
            elif ln.startswith("source:"):
                show = ln.split(":", 1)[1].strip()
        label = f"{title}（{show}）" if show and show not in title else title
        lines.append(
            f"- [[sources/articles/{s}/00-full-transcript|{title}]] — {label} "
            f"(`sources/articles/{s}/00-full-transcript.md`)"
        )

    IDX.write_text(head + "\n" + "\n".join(lines) + "\n", encoding="utf-8")
    return len(slugs)


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--apply", action="store_true", help="实际重命名并更新索引（默认只预览）")
    args = ap.parse_args()

    slugs = sorted(p.parent.name for p in ART.glob("ep-*/00-full-transcript.md"))
    if not slugs:
        print("没有找到 ep-* 目录")
        if args.apply:
            cnt = rebuild_batch_index()
            print(f"已刷新索引：{cnt} 篇")
        return

    cache: dict[str, str] = {}
    if CACHE.exists():
        try:
            cache = json.loads(CACHE.read_text(encoding="utf-8"))
        except Exception:
            cache = {}

    to_fetch = [s[3:] for s in slugs if s[3:] not in cache]
    if to_fetch:
        print(f"正在并发抓取 {len(to_fetch)} 个小宇宙单集标题...")
        with concurrent.futures.ThreadPoolExecutor(max_workers=8) as pool:
            futs = {pool.submit(fetch_title, eid): eid for eid in to_fetch}
            for fut in concurrent.futures.as_completed(futs):
                eid = futs[fut]
                title = fut.result()
                if title:
                    cache[eid] = title

    CACHE.parent.mkdir(parents=True, exist_ok=True)
    CACHE.write_text(json.dumps(cache, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")

    results: dict[str, str] = {}
    for i, slug in enumerate(slugs, 1):
        eid = slug[3:]
        title = cache.get(eid)
        if title:
            results[slug] = title
            print(f"[{i:2d}/{len(slugs)}] {slug} -> {title}")
        else:
            print(f"[{i:2d}/{len(slugs)}] {slug} -> (未取到)")

    print(f"\n成功抓取 {len(results)}/{len(slugs)} 个标题。")
    if not args.apply:
        print("当前为预览模式，加 --apply 执行实际重命名。")
        return

    renamed = 0
    for slug, full_title in results.items():
        src = ART / slug
        ep_title, show = split_title_and_show(full_title)
        base_slug = make_slug(f"{show}-{ep_title}" if show else ep_title)
        if not base_slug:
            continue
        new_slug = base_slug
        dst = ART / new_slug
        if dst.exists() and dst != src:
            new_slug = f"{base_slug[:48]}-{slug[3:9]}"
            dst = ART / new_slug
        src.rename(dst)
        tf = dst / "00-full-transcript.md"
        if tf.exists():
            update_transcript_markdown(tf, ep_title, show, new_slug, slug)
        renamed += 1

    cnt = rebuild_batch_index()
    print(f"\n完成！已重命名 {renamed} 个 ep-* 目录，索引已更新共 {cnt} 篇。")


if __name__ == "__main__":
    main()
