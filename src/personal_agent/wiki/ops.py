"""LLM-Wiki core verbs: Ingest (write-time amortization), Query (Inline & Spill), and Lint."""

from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime, timezone
from pathlib import Path
from typing import Literal

from ..frontmatter import dump_markdown_document, extract_wikilinks, parse_markdown_document, slugify
from ..llm import LLMClient
from .guard import ActorKind, VaultAccessGuard


@dataclass(frozen=True)
class ContextHit:
    rel_path: str
    title: str
    inline_excerpt: str
    spilled: bool
    full_chars: int


@dataclass(frozen=True)
class LintReport:
    total_markdown_files: int
    broken_wikilinks: list[tuple[str, str]]
    missing_frontmatter: list[str]
    unread_articles: list[str]
    domain_distribution: dict[str, int]
    markdown_summary: str


class WikiEngine:
    """Implements Karpathy's LLM-Wiki pattern over a plain Markdown + Obsidian vault."""

    def __init__(self, vault_root: Path, llm: LLMClient | None = None) -> None:
        self.vault_root = vault_root.resolve()
        self.guard = VaultAccessGuard(self.vault_root)
        self.llm = llm or LLMClient()

    def capture_fragment(
        self,
        kind: Literal["todo", "idea-topic", "idea-life", "principle"],
        content: str,
        actor: ActorKind = "human",
    ) -> Path:
        """Zero-friction daily capture into todo.md, ideas/, or reflections/principles.md."""
        now_str = datetime.now(timezone.utc).strftime("%Y-%m-%d %H:%M UTC")
        mapping = {
            "todo": self.vault_root / "todo.md",
            "idea-topic": self.vault_root / "ideas" / "topics.md",
            "idea-life": self.vault_root / "ideas" / "life.md",
            "principle": self.vault_root / "reflections" / "principles.md",
        }
        target = self.guard.check_write(mapping[kind], actor=actor)
        existing = target.read_text(encoding="utf-8") if target.exists() else f"# {target.stem}\n\n"
        prefix = "- [ ] " if kind == "todo" else "- "
        entry = f"{prefix}[{now_str}] {content.strip()}\n"
        target.write_text(existing.rstrip("\n") + "\n" + entry, encoding="utf-8")
        return target

    def ingest_article(
        self,
        title: str,
        raw_content: str,
        source_url: str = "",
        tags: list[str] | None = None,
    ) -> Path:
        """Write-time 4-step article processing: rating, fallacy check, fact anchors, insight."""
        slug = slugify(title)
        date_prefix = datetime.now(timezone.utc).strftime("%Y%m%d")
        target = self.vault_root / "sources" / "articles" / f"{date_prefix}-{slug}.md"
        if target.exists():
            target = self.vault_root / "sources" / "articles" / f"{date_prefix}-{slug}-{int(datetime.now().timestamp())}.md"
        self.guard.check_write(target, actor="agent")

        related_entities = self._discover_related_concepts(raw_content)
        analysis_block = self._build_four_step_digest(title, raw_content, related_entities)
        meta = {
            "type": "article-source",
            "title": title,
            "url": source_url or "local-upload",
            "status": "unread",
            "rating": self._estimate_relevance_score(raw_content, related_entities),
            "tags": tags or ["reading"],
            "ingested_at": datetime.now(timezone.utc).strftime("%Y-%m-%d"),
        }
        wikilink_line = " ".join(f"[[{name}]]" for name in related_entities) or "[[index]]"
        body = (
            f"# {title}\n\n"
            f"关联知识节点：{wikilink_line}\n\n"
            f"{analysis_block}\n\n"
            f"## 原始正文归档（只读）\n\n"
            f"{raw_content.strip()}\n"
        )
        target.write_text(dump_markdown_document(meta, body), encoding="utf-8")
        self._append_index_entry(f"sources/articles/{target.name}", title)
        return target

    def list_theme_tags(self) -> list[dict[str, object]]:
        """Aggregate canonical theme tags across vault/sources/** with document counts and previews."""
        sources_dir = self.vault_root / "sources"
        if not sources_dir.exists():
            return []

        tag_map: dict[str, list[dict[str, object]]] = {}
        for path in sorted(sources_dir.rglob("*.md")):
            meta, _ = parse_markdown_document(path.read_text(encoding="utf-8"))
            themes = meta.get("themes")
            if not isinstance(themes, list) or not themes:
                themes = meta.get("tags") if isinstance(meta.get("tags"), list) else []
            clean_themes = [str(t).strip() for t in themes if str(t).strip()]
            if not clean_themes:
                continue

            rel_path = str(path.relative_to(self.vault_root))
            display_title = str(
                meta.get("title")
                or (path.parent.name if path.stem == "00-full-transcript" else path.stem)
            )
            doc_info: dict[str, object] = {
                "rel_path": rel_path,
                "title": display_title,
                "source": str(meta.get("source") or meta.get("author") or ""),
                "themes": clean_themes,
                "status": str(meta.get("status") or ""),
            }
            for tag in clean_themes:
                tag_map.setdefault(tag, []).append(doc_info)

        result = [
            {"tag": tag, "count": len(docs), "docs": docs}
            for tag, docs in sorted(tag_map.items(), key=lambda kv: (-len(kv[1]), kv[0]))
        ]
        return result

    def query_wiki(
        self,
        query: str,
        inline_char_limit: int = 420,
        max_hits: int = 5,
        tags: list[str] | None = None,
    ) -> list[ContextHit]:
        """Search across the vault (optionally boosted by theme tags) and return Inline & Spill excerpts."""
        keywords = [tok.lower() for tok in query.replace("，", " ").replace("：", " ").split() if tok.strip()]
        if not keywords and query.strip():
            keywords = [query.strip().lower()]
        tag_set = {str(t).strip().lower() for t in (tags or []) if str(t).strip()}

        scored: list[tuple[int, Path, str, dict[str, object], str]] = []
        for md_path in sorted(self.vault_root.rglob("*.md")):
            rel_parts = md_path.relative_to(self.vault_root).parts
            if rel_parts and rel_parts[0] in ("skills", "logs"):
                continue
            raw = md_path.read_text(encoding="utf-8")
            meta, body = parse_markdown_document(raw)
            display_title = str(
                meta.get("title")
                or (md_path.parent.name if md_path.stem == "00-full-transcript" else md_path.stem)
            )
            haystack = (display_title + "\n" + md_path.stem + "\n" + raw[:6000]).lower()

            score = 0
            # Theme / tag match gets strong priority when user selects tags
            if tag_set:
                doc_themes = meta.get("themes") if isinstance(meta.get("themes"), list) else []
                doc_tags = meta.get("tags") if isinstance(meta.get("tags"), list) else []
                theme_lowers = {str(t).strip().lower() for t in doc_themes}
                tag_lowers = {str(t).strip().lower() for t in doc_tags}
                score += 8 * len(tag_set & theme_lowers)
                score += 3 * len(tag_set & (tag_lowers - theme_lowers))

            for kw in keywords:
                if kw in display_title.lower() or kw in md_path.stem.lower():
                    score += 3
                elif kw in haystack:
                    score += 1

            # Substring match fallback for CJK phrases without spaces
            if score == 0 and query.strip():
                for chunk in self._cjk_bigrams(query):
                    if chunk in haystack:
                        score += 1

            if score > 0:
                scored.append((score, md_path, display_title, meta, body))

        scored.sort(key=lambda item: item[0], reverse=True)
        hits: list[ContextHit] = []
        for _, path, display_title, _, body in scored[:max_hits]:
            clean_body = body.strip()
            # For long ASR transcripts, skip header boilerplate and jump to spoken text
            if "## 全文" in clean_body:
                after_full = clean_body.split("## 全文", 1)[1].strip()
                if "Speaker " in after_full:
                    after_full = after_full[after_full.find("Speaker ") :]
                clean_body = after_full
            spilled = len(clean_body) > inline_char_limit
            excerpt = clean_body[:inline_char_limit].rstrip()
            if spilled:
                rel = str(path.relative_to(self.vault_root))
                excerpt += f" ... [Spill: 全文共 {len(clean_body)} 字，按需深读 {rel}]"
            hits.append(
                ContextHit(
                    rel_path=str(path.relative_to(self.vault_root)),
                    title=display_title,
                    inline_excerpt=excerpt,
                    spilled=spilled,
                    full_chars=len(clean_body),
                )
            )
        return hits

    def lint_vault(self) -> LintReport:
        """Scan broken [[wikilinks]], missing frontmatter, unread backlog, and domain focus."""
        md_files = [p for p in sorted(self.vault_root.rglob("*.md")) if "skills" not in p.parts]
        known_stems = {p.stem for p in md_files}
        known_rels = {str(p.relative_to(self.vault_root).with_suffix("")) for p in md_files}

        broken_links: list[tuple[str, str]] = []
        missing_fm: list[str] = []
        unread_articles: list[str] = []
        domain_dist: dict[str, int] = {}

        for path in md_files:
            rel = str(path.relative_to(self.vault_root))
            top_domain = path.relative_to(self.vault_root).parts[0]
            domain_dist[top_domain] = domain_dist.get(top_domain, 0) + 1

            raw = path.read_text(encoding="utf-8")
            meta, body = parse_markdown_document(raw)
            if top_domain in ("sources", "craft", "writing") and path.name != "AGENTS.md" and not meta:
                missing_fm.append(rel)
            if meta.get("status") == "unread":
                unread_articles.append(rel)

            for target in extract_wikilinks(body):
                if target not in known_stems and target not in known_rels:
                    broken_links.append((rel, target))

        lines = [
            f"# Wiki 月度体检与盲区镜像报告（{datetime.now(timezone.utc).strftime('%Y-%m-%d')}）",
            "",
            f"- 知识库 Markdown 总数：**{len(md_files)}**",
            f"- 待消化未读素材（`status: unread`）：**{len(unread_articles)}** 篇",
            f"- 断链 `[[wikilink]]` 数量：**{len(broken_links)}** 处",
            "",
            "## 1. 各域内容累积分布（照见近期注意力偏移）",
        ]
        for dom, cnt in sorted(domain_dist.items(), key=lambda x: x[1], reverse=True):
            lines.append(f"- `{dom}/`: {cnt} 篇")

        if broken_links:
            lines.append("\n## 2. 待修复断链")
            for src, link in broken_links[:20]:
                lines.append(f"- `{src}` 引用了尚未建档的 `[[{link}]]`")

        if unread_articles:
            lines.append("\n## 3. 待带回讨论的未读文章")
            for item in unread_articles[:10]:
                lines.append(f"- `{item}`")

        summary = "\n".join(lines) + "\n"
        log_file = self.vault_root / "logs" / f"lint-{datetime.now(timezone.utc).strftime('%Y%m')}.md"
        log_file.parent.mkdir(parents=True, exist_ok=True)
        log_file.write_text(summary, encoding="utf-8")

        return LintReport(
            total_markdown_files=len(md_files),
            broken_wikilinks=broken_links,
            missing_frontmatter=missing_fm,
            unread_articles=unread_articles,
            domain_distribution=domain_dist,
            markdown_summary=summary,
        )

    def pick_daily_unread(self, limit: int = 2) -> list[str]:
        """Return brief nudge cards from status: unread articles for daily proactive review."""
        cards: list[str] = []
        articles_dir = self.vault_root / "sources" / "articles"
        if not articles_dir.exists():
            return cards
        for path in sorted(articles_dir.glob("*.md")):
            meta, body = parse_markdown_document(path.read_text(encoding="utf-8"))
            if meta.get("status") == "unread":
                preview = body.strip().splitlines()[:6]
                snippet = " ".join(line.strip("# ").strip() for line in preview if line.strip())[:110]
                cards.append(f"《{meta.get('title', path.stem)}》（评分 {meta.get('rating', 4)}/5）：{snippet}")
                if len(cards) >= limit:
                    break
        return cards

    def _discover_related_concepts(self, content: str) -> list[str]:
        related: list[str] = []
        for path in sorted(self.vault_root.rglob("*.md")):
            if path.stem in ("AGENTS", "SOUL", "USER", "MEMORY", "index", "todo"):
                continue
            if len(path.stem) >= 2 and path.stem.lower() in content.lower():
                related.append(path.stem)
        return related[:5]

    def _estimate_relevance_score(self, content: str, related: list[str]) -> int:
        base = 3
        if len(content) > 600:
            base += 1
        if related:
            base += 1
        return min(5, base)

    def _build_four_step_digest(self, title: str, content: str, related: list[str]) -> str:
        live = self.llm.complete(
            system_prompt=(
                "你是个人 LLM-Wiki 入库深加工助手。请按『1. 核心价值摘要、2. 潜在论证漏洞/待追问点、"
                "3. 关键事实核查锚点、4. 延伸洞察与个人口播选题潜力』四段输出精炼中文分析。"
            ),
            user_prompt=f"标题：{title}\n已有相关节点：{related}\n正文：\n{content[:6000]}",
        )
        if live:
            return "## Ingest 四步深加工提炼\n\n" + live

        first_lines = [ln.strip() for ln in content.splitlines() if ln.strip()][:3]
        lead = " ".join(first_lines)[:180]
        return (
            "## Ingest 四步深加工提炼\n\n"
            f"1. **核心价值摘要**：围绕「{title}」展开，核心切入点为：{lead}\n"
            "2. **潜在论证盲区（待追问种子）**：需结合自身真实场景验证原文假设是否适用于长期低维护节奏。\n"
            "3. **事实核查锚点**：核对文中引用的关键数据、工具版本与适用前提。\n"
            "4. **延伸洞察与口播选题潜力**：可结合 `ideas/topics.md` 转化为「反常识踩坑 -> 个人实践验证」口播脚本。"
        )

    def _append_index_entry(self, rel_path: str, title: str) -> None:
        idx_path = self.vault_root / "memory" / "wiki" / "index.md"
        idx_path.parent.mkdir(parents=True, exist_ok=True)
        existing = idx_path.read_text(encoding="utf-8") if idx_path.exists() else "# LLM-Wiki 索引\n\n"
        stem = Path(rel_path).stem
        marker = f"[[{stem}]]"
        if marker not in existing:
            line = f"- {marker} — {title} (`{rel_path}`)\n"
            idx_path.write_text(existing.rstrip("\n") + "\n" + line, encoding="utf-8")

    @staticmethod
    def _cjk_bigrams(text: str) -> list[str]:
        compact = "".join(ch for ch in text.lower() if "\u4e00" <= ch <= "\u9fff")
        return [compact[i : i + 2] for i in range(max(0, len(compact) - 1))][:12]
