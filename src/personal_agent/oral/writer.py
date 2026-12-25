"""Generate personal-voice oral scripts grounded in the user's own LLM-Wiki and voice profile."""

from __future__ import annotations

import re
from dataclasses import dataclass
from datetime import datetime, timezone
from pathlib import Path

from ..frontmatter import dump_markdown_document, parse_markdown_document, slugify
from ..llm import LLMClient
from ..wiki.ops import ContextHit, WikiEngine
from .profiler import CLAUSE_SPLIT_RE

DEFAULT_BANNED_AI_WORDS: tuple[str, ...] = (
    "总而言之",
    "综上所述",
    "赋能",
    "抓手",
    "底层逻辑",
    "不仅如此",
    "更进一步地说",
    "让我们一起来看看",
    "家人们",
    "闭环思维",
    "众所周知",
)

BANNED_REPLACEMENTS: dict[str, str] = {
    "总而言之": "说白了",
    "综上所述": "聊到这儿其实就一句话",
    "不仅如此": "更有意思的是",
    "更进一步地说": "往深了想一步",
    "让我们一起来看看": "我们直接看",
    "众所周知": "平时大家都见过",
    "赋能": "帮上忙",
    "抓手": "切入点",
    "底层逻辑": "真正起作用的原因",
    "闭环思维": "有始有终的做法",
    "家人们": "朋友们",
}


@dataclass(frozen=True)
class OralAuditReport:
    passed: bool
    banned_hits_removed: list[str]
    long_clauses_count: int
    estimated_seconds: int
    char_count: int


@dataclass(frozen=True)
class OralScriptBundle:
    topic: str
    output_path: Path
    outline_card: str
    full_script: str
    teleprompter_script: str
    short_hook_script: str
    referenced_wiki_paths: list[str]
    audit: OralAuditReport


def sanitize_and_audit_oral_text(
    text: str,
    banned_words: tuple[str, ...] = DEFAULT_BANNED_AI_WORDS,
    max_clause_chars: int = 28,
    chars_per_minute: int = 220,
) -> tuple[str, OralAuditReport]:
    """Strip banned AI clichés, split overly breathless clauses, and produce a read-aloud audit."""
    cleaned = text
    removed: list[str] = []
    for bad in banned_words:
        if bad in cleaned:
            removed.append(bad)
            cleaned = cleaned.replace(bad, BANNED_REPLACEMENTS.get(bad, ""))

    clauses = [seg.strip() for seg in CLAUSE_SPLIT_RE.split(cleaned) if seg.strip()]
    long_clauses = sum(1 for seg in clauses if len(seg) > max_clause_chars)
    char_count = sum(len(seg) for seg in clauses)
    est_seconds = max(15, round((char_count / max(120, chars_per_minute)) * 60))

    report = OralAuditReport(
        passed=(long_clauses <= 2),
        banned_hits_removed=removed,
        long_clauses_count=long_clauses,
        estimated_seconds=est_seconds,
        char_count=char_count,
    )
    return cleaned, report


class OralScriptWriter:
    """Two-stage personal oral script generator with Wiki recall and read-aloud audit."""

    def __init__(self, vault_root: Path, llm: LLMClient | None = None) -> None:
        self.vault_root = vault_root.resolve()
        self.wiki = WikiEngine(self.vault_root, llm=llm)
        self.llm = llm or LLMClient()

    def generate_script(
        self,
        topic: str,
        duration_minutes: float = 2.5,
        chars_per_minute: int = 220,
    ) -> OralScriptBundle:
        target_chars = max(220, int(duration_minutes * chars_per_minute))
        wiki_hits = self.wiki.query_wiki(topic, inline_char_limit=300, max_hits=4)
        voice_profile = self._read_optional(self.vault_root / "craft" / "voice" / "my-oral-style.md")
        golden_pairs = self._read_optional(self.vault_root / "craft" / "voice" / "golden-pairs.md")
        writing_rules = self._read_optional(self.vault_root / "writing" / "AGENTS.md")

        outline_card = self._build_outline_card(topic, target_chars, duration_minutes, wiki_hits)
        raw_draft = self._draft_full_script(
            topic=topic,
            target_chars=target_chars,
            wiki_hits=wiki_hits,
            voice_profile=voice_profile,
            golden_pairs=golden_pairs,
            writing_rules=writing_rules,
        )
        full_script, audit = sanitize_and_audit_oral_text(
            raw_draft,
            chars_per_minute=chars_per_minute,
        )
        teleprompter = self._to_teleprompter_version(full_script)
        short_hook = self._to_short_video_hook(topic, full_script)

        slug = slugify(topic)
        date_prefix = datetime.now(timezone.utc).strftime("%Y%m%d")
        out_path = self.vault_root / "writing" / "scripts" / f"{date_prefix}-{slug}.md"
        self.wiki.guard.check_write(out_path, actor="agent")

        ref_paths = [hit.rel_path for hit in wiki_hits]
        meta = {
            "type": "oral-script",
            "topic": topic,
            "status": "draft",
            "target_minutes": duration_minutes,
            "char_count": audit.char_count,
            "estimated_seconds": audit.estimated_seconds,
            "wiki_refs": ref_paths,
            "created_at": datetime.now(timezone.utc).strftime("%Y-%m-%d"),
        }
        wikilinks_str = " ".join(f"[[{Path(p).stem}]]" for p in ref_paths) or "[[my-oral-style]]"
        body = (
            f"# 口播脚本：{topic}\n\n"
            f"引用个人知识节点：{wikilinks_str}\n\n"
            f"## 0. 轻量确认卡（<=100 词 IM 预览）\n\n{outline_card}\n\n"
            f"## 1. 口播逐字稿（自然原声版）\n\n{full_script}\n\n"
            f"## 2. 提词器气口版（含停顿与重音标记）\n\n{teleprompter}\n\n"
            f"## 3. 30 秒短视频钩子浓缩版\n\n{short_hook}\n\n"
            f"## 4. 上口度与去 AI 味自检报告\n\n"
            f"- 预估口播时长：约 **{audit.estimated_seconds} 秒**（共 {audit.char_count} 字，按 {chars_per_minute} 字/分计）\n"
            f"- 自动拦截并替换的 AI 套话：{', '.join(audit.banned_hits_removed) if audit.banned_hits_removed else '无（零违禁词）'}\n"
            f"- 超 28 字长句数量：{audit.long_clauses_count} 句（{'通过上口度检查' if audit.passed else '建议录制前再拆短长句'}）\n"
        )
        out_path.write_text(dump_markdown_document(meta, body), encoding="utf-8")

        return OralScriptBundle(
            topic=topic,
            output_path=out_path,
            outline_card=outline_card,
            full_script=full_script,
            teleprompter_script=teleprompter,
            short_hook_script=short_hook,
            referenced_wiki_paths=ref_paths,
            audit=audit,
        )

    @staticmethod
    def _build_outline_card(
        topic: str,
        target_chars: int,
        duration_minutes: float,
        wiki_hits: list[ContextHit],
    ) -> str:
        ref_note = f"串联你记过的《{wiki_hits[0].title}》" if wiki_hits else "按你的反常识痛点开场模板"
        return (
            f"选题「{topic}」已备好骨架：{ref_note}切入，拆为「真实痛点切片 -> 踩坑反转 -> 两步落地做法」三段，"
            f"目标约 {target_chars} 字（{duration_minutes:.1f} 分钟）。可直接审阅逐字稿或告诉我需调整哪个论点。"
        )

    def _draft_full_script(
        self,
        topic: str,
        target_chars: int,
        wiki_hits: list[ContextHit],
        voice_profile: str,
        golden_pairs: str,
        writing_rules: str,
    ) -> str:
        personal_notes = "\n".join(
            f"- [{h.rel_path}] {h.inline_excerpt}" for h in wiki_hits
        ) or "- 暂无直接历史笔记，聚焦第一人称真实生活体感展开。"

        live = self.llm.complete(
            system_prompt=(
                "你是用户的专属口播撰稿分身。严格遵守用户的个人声纹档案与黄金对照样本，"
                "用自然上口的第一人称口语写出逐字稿。只输出口播正文段落，不要加小标题或寒暄。"
            ),
            user_prompt=(
                f"【口播主题】：{topic}\n"
                f"【目标字数】：约 {target_chars} 字\n"
                f"【子域写作规范】：\n{writing_rules[:1200]}\n"
                f"【个人声纹档案】：\n{voice_profile[:2400]}\n"
                f"【原声黄金对照】：\n{golden_pairs[:1600]}\n"
                f"【用户过往相关记录】：\n{personal_notes}\n"
            ),
            temperature=0.55,
        )
        if live:
            return live

        # Offline structured synthesis strictly adhering to extracted connectors & cadence
        connectors = self._extract_preferred_connectors(voice_profile)
        c1 = connectors[0] if len(connectors) > 0 else "说白了"
        c2 = connectors[1] if len(connectors) > 1 else "我后来发现"
        c3 = connectors[2] if len(connectors) > 2 else "更有意思的是"
        personal_anchor = ""
        if wiki_hits:
            snippet = re.sub(r"\s+", " ", wiki_hits[0].inline_excerpt)
            snippet = re.sub(r"\[Spill:.*?\]", "", snippet).strip("# -")[:56]
            personal_anchor = f"我之前在笔记里专门记过一笔，{snippet}。"

        paragraphs = [
            f"不知道你有没有这种感觉，每次一提到「{topic}」，很多人第一反应就是先去搜一堆复杂的教程和工具。"
            f"但折腾一圈下来，真正卡住我们的往往根本不是工具不够强，而是启动那一下的摩擦力太大了。",
            f"{c1}，我自己前阵子也踩过一模一样的坑。{personal_anchor}"
            f"一开始总想一步到位搭个完美体系，结果光整理规则就耗光了精力，正事反而一件没推进。",
            f"{c2}，真正能长期跑通的做法其实特别简单，就抓两件事。"
            f"第一件，把记录和启动的门槛压到最低，脑子里冒出念头的时候，一句话先扔进收件箱，别在半路纠结格式。"
            f"第二件，{c3}，把你本来每天就在做的动作顺手接上沉淀，写完改完顺手留个痕迹，让经验自己长出来，而不是硬逼自己每天打卡。",
            f"我试下来最大的真实体感就是，当你不再追求表面上的完美仪式感，「{topic}」反而一下子就顺了。"
            f"如果你最近也在这件事上反复内耗，不妨今晚就挑最小的一步先跑起来试试。",
        ]
        return "\n\n".join(paragraphs)

    @staticmethod
    def _extract_preferred_connectors(voice_profile: str) -> list[str]:
        """Only read the dedicated connector line, so quoted banned examples never leak in."""
        found: list[str] = []
        for line in voice_profile.splitlines():
            if "高频自然口语连接词" in line or "自然口语连接词" in line:
                found = re.findall(r"「([^」]{2,8})」", line)
                if found:
                    break
        return found[:4] if found else ["说白了", "其实", "你会发现"]

    @staticmethod
    def _to_teleprompter_version(full_script: str) -> str:
        blocks: list[str] = []
        for para in full_script.strip().split("\n\n"):
            marked = para.strip()
            for kw in ("说白了", "我后来发现", "更有意思的是", "其实", "第一件", "第二件", "但问题来了"):
                if kw in marked:
                    marked = marked.replace(kw, f"**{kw}** [停顿 0.5s]", 1)
            marked = marked.replace("。", "。 [换气]\n")
            blocks.append(marked.strip())
        return "\n\n".join(blocks)

    @staticmethod
    def _to_short_video_hook(topic: str, full_script: str) -> str:
        paras = [p.strip() for p in full_script.strip().split("\n\n") if p.strip()]
        opener = paras[0] if paras else f"聊个反常识的事，关于「{topic}」，大多数人都使错了劲。"
        closer = paras[-1] if len(paras) > 1 else "先从最小的一步跑通，比囤十套模板管用得多。"
        return f"{opener}\n\n说白了，别一上来就搞重型方案。{closer}"

    @staticmethod
    def _read_optional(path: Path) -> str:
        if not path.exists():
            return ""
        _, body = parse_markdown_document(path.read_text(encoding="utf-8"))
        return body.strip()
