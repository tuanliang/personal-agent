"""Dual-layer Router/Worker engine with Fast-Path filtering, Subscriptions, and Watchdog nudges."""

from __future__ import annotations

import re
from pathlib import Path

from ..llm import LLMClient
from ..oral.writer import OralScriptWriter
from ..wiki.ops import WikiEngine
from .models import OutboundNotice, PolicyMode, Ticket, TicketKind, Trigger

WORD_OR_CJK_TOKEN_RE = re.compile(r"[\u4e00-\u9fff]|[A-Za-z0-9_]+")


def enforce_im_reply_budget(text: str, max_units: int = 100) -> str:
    """Enforce Super-agent <=100-word (or CJK token) low-noise rule for IM channels."""
    clean = " ".join(line.strip() for line in text.strip().splitlines() if line.strip())
    matches = list(WORD_OR_CJK_TOKEN_RE.finditer(clean))
    if len(matches) <= max_units:
        return clean
    cutoff_idx = matches[max_units - 1].end()
    return clean[:cutoff_idx].rstrip("，、； ") + "…（详情见仓库文档）"


class PersonalSuperAgentRuntime:
    """Implements Fast/Slow Path intake, Thread Subscription pass-through, and isolated Worker Tickets."""

    def __init__(
        self,
        vault_root: Path,
        allowed_senders: set[str] | None = None,
        proactive_mode: PolicyMode = "observe",
        llm: LLMClient | None = None,
    ) -> None:
        self.vault_root = vault_root.resolve()
        self.allowed_senders = allowed_senders or {"owner"}
        self.proactive_mode: PolicyMode = proactive_mode
        self.llm = llm or LLMClient()
        self.wiki = WikiEngine(self.vault_root, llm=self.llm)
        self.oral_writer = OralScriptWriter(self.vault_root, llm=self.llm)

        self.tickets: dict[str, Ticket] = {}
        self.thread_subscriptions: dict[str, list[str]] = {}
        self.router_eval_count: int = 0
        self.direct_passthrough_count: int = 0
        self._ticket_seq: int = 0

    def receive_batch(self, triggers: list[Trigger]) -> list[OutboundNotice]:
        """Process one or more inbound Triggers: Fast-Path first, then batched Router evaluation."""
        notices: list[OutboundNotice] = []
        router_candidates: list[Trigger] = []

        for trig in triggers:
            # 1. Sender gate
            if trig.sender not in self.allowed_senders:
                continue

            # 2. Fast-Path deterministic slash capture (zero LLM cost)
            fast_notice = self._try_fast_capture(trig)
            if fast_notice is not None:
                notices.append(fast_notice)
                continue

            # 3. Fast-Path Thread Subscription direct pass-through (bypasses Router LLM!)
            subscribed_ticket_ids = self.thread_subscriptions.get(trig.thread_id, [])
            active_tickets = [
                self.tickets[tid]
                for tid in subscribed_ticket_ids
                if tid in self.tickets and self.tickets[tid].stage != "ended"
            ]
            if active_tickets:
                self.direct_passthrough_count += 1
                for ticket in active_tickets:
                    notices.append(self._deliver_followup_to_worker(ticket, trig))
                continue

            # 4. Unaddressed proactive event check (off / observe / auto)
            if not trig.addressed_to_agent:
                if self.proactive_mode == "off":
                    continue
                if self.proactive_mode == "observe" and self._looks_worth_proactive_prep(trig.text):
                    notices.append(
                        OutboundNotice(
                            channel=trig.source,
                            thread_id=trig.thread_id,
                            purpose="observed_only",
                            message=f"[observe 静默记录] 检测到潜在可协助事项：{trig.text[:48]}",
                        )
                    )
                    continue

            router_candidates.append(trig)

        # 5. Slow-Path batched Router dispatch -> isolated Worker Ticket execution
        if router_candidates:
            self.router_eval_count += 1
            for cand in router_candidates:
                kind = self._classify_ticket_kind(cand.text)
                ticket = self._open_ticket(cand, kind)
                notices.append(self._execute_worker_ticket(ticket, cand))

        return notices

    def build_self_persuasion_nudge(self) -> OutboundNotice | None:
        """Pick the user's own recorded words from reflections/principles.md for gentle reminders."""
        principles_file = self.vault_root / "reflections" / "principles.md"
        if not principles_file.exists():
            return None
        bullets = [
            ln.strip("- ").strip()
            for ln in principles_file.read_text(encoding="utf-8").splitlines()
            if ln.strip().startswith("- ")
        ]
        if not bullets:
            return None
        latest = bullets[-1]
        msg = enforce_im_reply_budget(f"来自你自己记下的原则提醒：{latest}")
        return OutboundNotice(channel="im", thread_id="watchdog-principle", purpose="nudge", message=msg)

    def build_daily_unread_nudge(self, limit: int = 2) -> OutboundNotice | None:
        """Resurface status: unread articles with digest snippets so nothing rots in bookmarks."""
        cards = self.wiki.pick_daily_unread(limit=limit)
        if not cards:
            return None
        joined = "今日待消化收藏：" + "；".join(cards)
        return OutboundNotice(
            channel="im",
            thread_id="watchdog-unread",
            purpose="nudge",
            message=enforce_im_reply_budget(joined),
        )

    def _try_fast_capture(self, trig: Trigger) -> OutboundNotice | None:
        text = trig.text.strip()
        prefixes: tuple[tuple[str, str, str], ...] = (
            ("/todo ", "todo", "已记入待办 todo.md"),
            ("/idea ", "idea-topic", "已原样记入原创保护区 ideas/topics.md"),
            ("/life-idea ", "idea-life", "已原样记入生活点子池 ideas/life.md"),
            ("/principle ", "principle", "已归档至个人原则库 reflections/principles.md"),
        )
        for prefix, kind, ack_label in prefixes:
            if text.startswith(prefix):
                payload = text[len(prefix) :].strip()
                if payload:
                    saved = self.wiki.capture_fragment(kind, payload, actor="human")  # type: ignore[arg-type]
                    rel = str(saved.relative_to(self.vault_root))
                    return OutboundNotice(
                        channel=trig.source,
                        thread_id=trig.thread_id,
                        purpose="acknowledgement",
                        message=enforce_im_reply_budget(f"{ack_label}：{payload[:32]}"),
                        artifact_path=rel,
                    )
        return None

    def _open_ticket(self, trig: Trigger, kind: TicketKind) -> Ticket:
        self._ticket_seq += 1
        tid = f"T-{self._ticket_seq:04d}"
        ticket = Ticket(
            ticket_id=tid,
            kind=kind,
            origin_trigger_id=trig.trigger_id,
            subscribed_threads={trig.thread_id},
            topic_or_title=trig.text.strip()[:60],
            stage="working",
        )
        self.tickets[tid] = ticket
        self.thread_subscriptions.setdefault(trig.thread_id, []).append(tid)
        return ticket

    def _execute_worker_ticket(self, ticket: Ticket, trig: Trigger) -> OutboundNotice:
        if ticket.kind == "oral_script":
            topic = re.sub(r"^(写口播|口播|聊一下)[:：\s]*", "", trig.text.strip())
            bundle = self.oral_writer.generate_script(topic=topic or trig.text.strip())
            rel = str(bundle.output_path.relative_to(self.vault_root))
            ticket.stage = "awaiting_review"
            ticket.artifact_path = rel
            return OutboundNotice(
                channel=trig.source,
                thread_id=trig.thread_id,
                purpose="result",
                message=enforce_im_reply_budget(f"[{ticket.ticket_id}] {bundle.outline_card}"),
                artifact_path=rel,
            )

        if ticket.kind == "article_ingest":
            saved = self.wiki.ingest_article(title=trig.text[:32], raw_content=trig.text)
            rel = str(saved.relative_to(self.vault_root))
            ticket.stage = "idle"
            ticket.artifact_path = rel
            return OutboundNotice(
                channel=trig.source,
                thread_id=trig.thread_id,
                purpose="result",
                message=enforce_im_reply_budget(f"[{ticket.ticket_id}] 素材已完成四步提炼入库（{rel}），标记为 unread。"),
                artifact_path=rel,
            )

        # Speculative life concierge prep
        hits = self.wiki.query_wiki(trig.text, inline_char_limit=160, max_hits=2)
        pref_hint = f"结合你记录的偏好（{hits[0].title}），" if hits else ""
        suggestion = enforce_im_reply_budget(
            f"[{ticket.ticket_id}] {pref_hint}建议直接收敛为二选一低阻力方案，不在此事消耗超过 5 分钟带宽。"
        )
        ticket.stage = "idle"
        return OutboundNotice(
            channel=trig.source,
            thread_id=trig.thread_id,
            purpose="result",
            message=suggestion,
        )

    def _deliver_followup_to_worker(self, ticket: Ticket, trig: Trigger) -> OutboundNotice:
        ticket.follow_up_notes.append(trig.text.strip())
        if "停止" in trig.text or trig.text.strip().lower() == "stop":
            ticket.stage = "ended"
            return OutboundNotice(
                channel=trig.source,
                thread_id=trig.thread_id,
                purpose="acknowledgement",
                message=enforce_im_reply_budget(f"[{ticket.ticket_id}] 已按要求停止当前任务。"),
            )
        return OutboundNotice(
            channel=trig.source,
            thread_id=trig.thread_id,
            purpose="acknowledgement",
            message=enforce_im_reply_budget(
                f"[{ticket.ticket_id} 直通续办] 已收到补充要求，正在原工单上下文内更新产出。"
            ),
            artifact_path=ticket.artifact_path,
        )

    @staticmethod
    def _classify_ticket_kind(text: str) -> TicketKind:
        if any(kw in text for kw in ("口播", "脚本", "逐字稿", "聊一下", "讲一期")):
            return "oral_script"
        if any(kw in text for kw in ("http://", "https://", "入库", "收藏", "精读")):
            return "article_ingest"
        return "life_concierge"

    @staticmethod
    def _looks_worth_proactive_prep(text: str) -> bool:
        return any(kw in text for kw in ("纠结", "吃什么", "周末去哪", "会议", "日程", "怎么回"))
