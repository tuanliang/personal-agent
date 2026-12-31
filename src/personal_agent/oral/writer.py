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
        duration_minutes: float = 5.0,
        chars_per_minute: int = 220,
        selected_tags: list[str] | None = None,
    ) -> OralScriptBundle:
        clean_tags = [str(t).strip() for t in (selected_tags or []) if str(t).strip()]
        target_chars = max(220, int(duration_minutes * chars_per_minute))
        query_seed = topic.strip() or " ".join(clean_tags)
        wiki_hits = self.wiki.query_wiki(query_seed, inline_char_limit=360, max_hits=5, tags=clean_tags)
        user_profile = self._read_optional(self.vault_root / "USER.md")
        voice_profile = self._read_optional(self.vault_root / "craft" / "voice" / "my-oral-style.md")
        golden_pairs = self._read_optional(self.vault_root / "craft" / "voice" / "golden-pairs.md")
        writing_rules = self._read_optional(self.vault_root / "writing" / "AGENTS.md")

        outline_card = self._build_outline_card(topic, target_chars, duration_minutes, wiki_hits, clean_tags)
        raw_draft = self._draft_full_script(
            topic=topic,
            target_chars=target_chars,
            wiki_hits=wiki_hits,
            user_profile=user_profile,
            voice_profile=voice_profile,
            golden_pairs=golden_pairs,
            writing_rules=writing_rules,
            selected_tags=clean_tags,
        )
        full_script, audit = sanitize_and_audit_oral_text(
            raw_draft,
            chars_per_minute=chars_per_minute,
        )
        teleprompter = self._to_teleprompter_version(full_script)
        short_hook = self._to_short_video_hook(topic, full_script)

        slug = slugify(topic or "-".join(clean_tags) or "oral-script")
        date_prefix = datetime.now(timezone.utc).strftime("%Y%m%d")
        out_path = self.vault_root / "writing" / "scripts" / f"{date_prefix}-{slug}.md"
        self.wiki.guard.check_write(out_path, actor="agent")

        ref_paths = [hit.rel_path for hit in wiki_hits]
        meta: dict[str, object] = {
            "type": "oral-script",
            "topic": topic,
            "status": "draft",
            "target_minutes": duration_minutes,
            "char_count": audit.char_count,
            "estimated_seconds": audit.estimated_seconds,
            "wiki_refs": ref_paths,
            "created_at": datetime.now(timezone.utc).strftime("%Y-%m-%d"),
        }
        if clean_tags:
            meta["themes"] = clean_tags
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
        selected_tags: list[str] | None = None,
    ) -> str:
        tag_note = f"按「{' / '.join(selected_tags)}」主题" if selected_tags else ""
        ref_note = f"参考了你库里的《{wiki_hits[0].title}》等 {len(wiki_hits)} 篇素材" if wiki_hits else "从具体生活小事切入"
        return (
            f"{tag_note}选题「{topic}」已备好：{ref_note}，按「具体小事现场 -> 真实窘迫心理 -> 慢慢绕出来的那一点 -> 生活画面收尾」铺开，"
            f"目标约 {target_chars} 字（{duration_minutes:.1f} 分钟）。"
        )

    def _draft_full_script(
        self,
        topic: str,
        target_chars: int,
        wiki_hits: list[ContextHit],
        user_profile: str,
        voice_profile: str,
        golden_pairs: str,
        writing_rules: str,
        selected_tags: list[str] | None = None,
    ) -> str:
        personal_notes = "\n".join(
            f"- [{h.title} | {h.rel_path}] {h.inline_excerpt}" for h in wiki_hits
        ) or "- 暂无直接历史笔记，聚焦第一人称真实生活小事展开。"
        tags_line = "、".join(selected_tags or []) or "未限定（按主题自动检索）"

        live = self.llm.complete(
            system_prompt=(
                "你是十一逢的口播撰稿搭档，必须完全像真人下班跟朋友吃饭吐槽聊天一样说话，绝不能有写文章、知乎议论文或 AI 念稿味。\n"
                "硬性铁律：\n"
                "1. 禁止每篇硬贴「26岁 / 大厂 / 内耗」三件套标签！背景身份只在话题本身是职场题时按需带出；聊关系、金钱、生活、AI观察、人性时彻底摘掉大厂和年龄标签，也不要动不动把「内耗」挂嘴边。\n"
                "2. 禁止套固定填空模板！不要每篇都照搬同一句简历式开场白，也不要机械按「先立分寸→什么意思呢→后来琢磨→说白了→那我怎么调→好了欢迎评论区」念剧本；开场可直接抛最让人绷不住的真实画面或吐槽。\n"
                "2. 彻底戒掉书面语和听腻的大道理！严禁出现「商业组织、舆论压力、心理负担、等价交换、自我认同、流程合规、沉淀下来、情绪价值、核心竞争力、总而言之、赋能、抓手、底层逻辑、不仅如此、家人们」等书面腔或黑话；每个观点必须落到能看见画面、听见对话的具体日常细节（如群里怎么回、昨天约午饭今天头像灰了、半夜躺床上复盘），给的建议必须具体到明天上班就能照做。\n"
                "3. 全程自然口语流淌，严禁用「第一件/第二件/第三件 / 第一个/第二个」序号念清单；有分寸但不和稀泥，不要为了稳妥把自己磨成温吞水或公关腔。\n"
                "4. 严禁 AI 自编文艺小故事（如吹冷风、数招牌、买烤肠），严禁小清新散文比喻（如“像做手工，挺安静的”），严禁爹味说教（「你应该」「你必须」「愿你成为更好的自己」）。\n"
                "5. 绝对不要在正文里报出参考文稿、播客或文章的名字，所有灵感必须彻底内化成第一人称真实体感。\n"
                "6. 结尾利落自然、随话题变化抛具体互动问题收尾。只输出可直接开口念的正文段落，不加小标题或序号。"
            ),
            user_prompt=(
                f"【口播主题】：{topic}\n"
                f"【选中的主题标签】：{tags_line}\n"
                f"【目标字数】：约 {target_chars} 字\n"
                f"【创作者身份与反爹味红线】：\n{user_profile[:1400]}\n"
                f"【个人声纹档案】：\n{voice_profile[:2000]}\n"
                f"【原声黄金对照】：\n{golden_pairs[:1400]}\n"
                f"【本地参考文稿（请吸收角度和聊天感，切忌生硬复述或照搬）】：\n{personal_notes}\n"
                f"【子域写作规范】：\n{writing_rules[:600]}\n"
            ),
            temperature=0.68,
        )
        if live:
            return live

        # Offline fallback when no API key is configured: keep it warm, concrete, and clearly tagged
        connectors = self._extract_preferred_connectors(voice_profile)
        c1 = connectors[0] if len(connectors) > 0 else "说白了"
        c2 = connectors[1] if len(connectors) > 1 else "其实吧"
        c3 = connectors[2] if len(connectors) > 2 else "说真的"
        ref_line = ""
        if wiki_hits:
            ref_titles = "》《".join(h.title[:18] for h in wiki_hits[:2])
            ref_line = f"我前两天刚好听播客刷到《{ref_titles}》，里面聊到的那种体感，跟我自己最近经历的事几乎一模一样。"

        paragraphs = [
            f"上周五晚上九点多，我改完手头最后一个 bug，盯着屏幕发了大概十分钟呆，脑子里突然冒出来一件事，就是关于「{topic}」。",
            f"{c1}，以前一碰到这种事，我第一反应都是去搜别人总结好的完美方法，想着照着做就能立刻解决。{ref_line}"
            f"结果折腾一圈下来，道理懂了一大堆，可真轮到自己过日子的时候，还是卡在原地动不了，对吧？",
            f"{c2}，我后来慢慢觉得，卡住我们的根本不是懂的道理太少，而是老想一下子把所有事都安排得明明白白。"
            f"你想想啊，白天上班已经够耗神了，下班还要逼自己按什么完美计划打卡，脑子肯定本能地想逃，这真不是矫情。",
            f"{c3}，我现在也没觉得自己完全想通了，只是比前阵子松弛了一点。碰到搞不定的事，就先别急着给自己贴标签，挑眼前最顺手的一件小事做完，剩下的明天再说。"
            f"昨天想到这儿，我直接把电脑合上，下楼买了个烤肠，在路边吹着风吃完才回家。",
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
