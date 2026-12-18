"""Extract quantitative cadence fingerprints and 4D personal voice profiles from oral samples."""

from __future__ import annotations

import re
from dataclasses import dataclass
from datetime import datetime, timezone
from pathlib import Path
from typing import Literal

from ..frontmatter import dump_markdown_document, parse_markdown_document, slugify
from ..llm import LLMClient
from ..wiki.guard import VaultAccessGuard

CANDIDATE_CONNECTORS: tuple[str, ...] = (
    "说白了",
    "其实",
    "你想想",
    "但问题来了",
    "更有意思的是",
    "我后来发现",
    "老实说",
    "换句话说",
    "坦白讲",
    "你会发现",
    "说实话",
    "最关键的是",
)

CLAUSE_SPLIT_RE = re.compile(r"[，。！？；…\n]+")
PARAGRAPH_SPLIT_RE = re.compile(r"\n\s*\n")


@dataclass(frozen=True)
class CadenceMetrics:
    total_chars: int
    clause_count: int
    avg_clause_chars: float
    short_clause_ratio: float
    question_count: int
    top_connectors: list[str]
    opening_hook_style: str


def analyze_oral_cadence(text: str) -> CadenceMetrics:
    """Compute spoken rhythm statistics from a transcript or sample article."""
    clean = text.strip()
    clauses = [seg.strip() for seg in CLAUSE_SPLIT_RE.split(clean) if len(seg.strip()) >= 2]
    if not clauses:
        clauses = [clean] if clean else [""]

    lengths = [len(c) for c in clauses if c]
    total_chars = sum(lengths)
    clause_count = max(1, len(lengths))
    avg_len = round(total_chars / clause_count, 1)
    short_ratio = round(sum(1 for ln in lengths if ln <= 16) / clause_count, 2)
    questions = clean.count("？") + clean.count("?")

    connector_hits = [(conn, clean.count(conn)) for conn in CANDIDATE_CONNECTORS if clean.count(conn) > 0]
    connector_hits.sort(key=lambda item: item[1], reverse=True)
    top_connectors = [name for name, _ in connector_hits[:5]]

    first_para = PARAGRAPH_SPLIT_RE.split(clean)[0] if clean else ""
    if "？" in first_para or "?" in first_para:
        hook_style = "反问/痛点提问切入（前 3 句直接抛问题抓注意力）"
    elif any(pron in first_para for pron in ("我", "前几天", "昨天", "有一次", "上个月")):
        hook_style = "真实个人经历/生活切片切入（先讲具体场景再引观点）"
    else:
        hook_style = "反常识判断直切主题（省略寒暄铺垫，开门见山给结论）"

    return CadenceMetrics(
        total_chars=total_chars,
        clause_count=clause_count,
        avg_clause_chars=avg_len,
        short_clause_ratio=short_ratio,
        question_count=questions,
        top_connectors=top_connectors,
        opening_hook_style=hook_style,
    )


class OralVoiceProfiler:
    """Ingests personal/reference oral transcripts and maintains craft/voice/my-oral-style.md."""

    def __init__(self, vault_root: Path, llm: LLMClient | None = None) -> None:
        self.vault_root = vault_root.resolve()
        self.guard = VaultAccessGuard(self.vault_root)
        self.llm = llm or LLMClient()

    def ingest_sample(
        self,
        title: str,
        raw_text: str,
        source_role: Literal["self", "reference"] = "self",
    ) -> tuple[Path, CadenceMetrics]:
        """Archive immutable oral transcript and update 4D voice profile + golden pairs."""
        slug = slugify(title)
        date_str = datetime.now(timezone.utc).strftime("%Y%m%d")
        sample_path = self.vault_root / "sources" / "oral-samples" / f"{date_str}-{slug}.md"
        if sample_path.exists():
            sample_path = (
                self.vault_root
                / "sources"
                / "oral-samples"
                / f"{date_str}-{slug}-{int(datetime.now().timestamp())}.md"
            )
        self.guard.check_write(sample_path, actor="agent")

        metrics = analyze_oral_cadence(raw_text)
        sample_meta = {
            "type": "oral-sample",
            "title": title,
            "source_role": source_role,
            "avg_clause_chars": metrics.avg_clause_chars,
            "short_clause_ratio": metrics.short_clause_ratio,
            "ingested_at": datetime.now(timezone.utc).strftime("%Y-%m-%d"),
        }
        sample_body = (
            f"# {title}\n\n"
            f"- 样本角色：`{source_role}`（`self` 学语言声纹与观点，`reference` 仅学结构节奏）\n"
            f"- 平均气口句长：{metrics.avg_clause_chars} 字 | 短句占比：{int(metrics.short_clause_ratio * 100)}%\n"
            f"- 开场钩子特征：{metrics.opening_hook_style}\n\n"
            f"## 原始逐字稿（只读）\n\n{raw_text.strip()}\n"
        )
        sample_path.write_text(dump_markdown_document(sample_meta, sample_body), encoding="utf-8")

        self._update_voice_profile(title, raw_text, metrics, source_role)
        if source_role == "self":
            self._append_golden_pair(title, raw_text)

        return sample_path, metrics

    def _update_voice_profile(
        self,
        title: str,
        raw_text: str,
        metrics: CadenceMetrics,
        source_role: Literal["self", "reference"],
    ) -> Path:
        profile_path = self.vault_root / "craft" / "voice" / "my-oral-style.md"
        self.guard.check_write(profile_path, actor="agent")

        existing_meta: dict[str, object] = {}
        existing_validated_notes = ""
        if profile_path.exists():
            existing_meta, existing_body = parse_markdown_document(profile_path.read_text(encoding="utf-8"))
            if "## 5. 经实战定稿验证的进化规则（Validated）" in existing_body:
                existing_validated_notes = (
                    "## 5. 经实战定稿验证的进化规则（Validated）"
                    + existing_body.split("## 5. 经实战定稿验证的进化规则（Validated）", 1)[1]
                )

        prev_count = int(existing_meta.get("sample_count", 0)) if existing_meta else 0
        new_count = prev_count + 1
        connectors_str = "、".join(f"「{c}」" for c in metrics.top_connectors) or "「说白了」「其实」「我后来发现」"

        llm_extra = self.llm.complete(
            system_prompt=(
                "你是个人口播声纹解构专家。请从给定口播稿中提炼 3 条最独特的个人表达习惯（具体到句式、转折方式、叙事节奏），"
                "禁止使用『幽默风趣、通俗易懂』等空泛形容词，每条不超过 45 字。"
            ),
            user_prompt=f"样本角色：{source_role}\n标题：{title}\n内容：\n{raw_text[:4000]}",
        )

        meta = {
            "type": "voice-profile",
            "owner": "self",
            "confidence": "established" if new_count >= 3 else "emerging",
            "sample_count": new_count,
            "avg_clause_target": metrics.avg_clause_chars,
            "updated": datetime.now(timezone.utc).strftime("%Y-%m-%d"),
        }
        extra_section = f"\n### 最新样本提炼观察（来自《{title}》）\n{llm_extra}\n" if llm_extra else ""
        validated_tail = (
            f"\n{existing_validated_notes.strip()}\n"
            if existing_validated_notes
            else "\n## 5. 经实战定稿验证的进化规则（Validated）\n- 暂无自动晋升条目（运行 `pagent oral-evolve` 比对初稿与定稿后自动累积）。\n"
        )

        body = (
            "# 个人口播表达画像（my-oral-style）\n\n"
            "## 1. 叙事骨架与开场钩子（Narrative Arc）\n"
            f"- 偏好开场方式：{metrics.opening_hook_style}\n"
            "- 标准推进弧线：前 3 句抛具体痛点切片或反直觉现象 -> 讲一个真实踩坑/亲历细节 -> 拆解 2~3 个可落地动作 -> 用一句克制的个人感悟收尾。\n\n"
            "## 2. 句法节奏与呼吸感（Cadence & Breath）\n"
            f"- 目标单句气口长度：**{max(10, int(metrics.avg_clause_chars - 3))}~{min(24, int(metrics.avg_clause_chars + 4))} 字**（实测均值 {metrics.avg_clause_chars} 字，短句占比 {int(metrics.short_clause_ratio * 100)}%）。\n"
            f"- 高频自然口语连接词：{connectors_str}。\n"
            "- 长短句交替：连续 2~3 个短句后允许接 1 个转折复句，严禁出现超过 28 字不换气的书面长定语。\n"
            f"{extra_section}\n"
            "## 3. 反 AI 腔绝对黑名单（Anti-AI Lexicon）\n"
            "- 禁用词汇：总而言之、综上所述、赋能、抓手、底层逻辑、不仅如此、更进一步地说、让我们一起来看看、家人们、闭环思维、众所周知。\n"
            "- 禁用句式：禁止机械排比三连问；用「我试下来的真实体感是…」替代居高临下的「你必须要…」。\n\n"
            "## 4. 提词器与多版本输出规范\n"
            "- 使用 `[停顿]` 标注转折气口，使用 `**加粗**` 标注口播重音词；默认按 **220 字/分钟** 折算口播时长。\n"
            f"{validated_tail}"
        )
        profile_path.write_text(dump_markdown_document(meta, body), encoding="utf-8")
        return profile_path

    def _append_golden_pair(self, title: str, raw_text: str) -> None:
        pairs_path = self.vault_root / "craft" / "voice" / "golden-pairs.md"
        self.guard.check_write(pairs_path, actor="agent")
        paragraphs = [p.strip() for p in PARAGRAPH_SPLIT_RE.split(raw_text.strip()) if len(p.strip()) >= 45]
        if not paragraphs:
            paragraphs = [raw_text.strip()[:220]]
        chosen = paragraphs[0][:260]
        first_clause = CLAUSE_SPLIT_RE.split(chosen)[0][:36]
        dry_outline = f"表达关于「{title}」的核心切入观点：{first_clause}。"

        existing = (
            pairs_path.read_text(encoding="utf-8")
            if pairs_path.exists()
            else "# 干瘪提纲 -> 本人原声黄金对照样本（Few-Shot）\n\n"
        )
        block = (
            f"## 样本：《{title}》\n"
            f"- **干瘪要点提纲**：{dry_outline}\n"
            f"- **本人真实口播原话**：{chosen}\n\n"
        )
        if f"## 样本：《{title}》" not in existing:
            pairs_path.write_text(existing.rstrip("\n") + "\n\n" + block, encoding="utf-8")
