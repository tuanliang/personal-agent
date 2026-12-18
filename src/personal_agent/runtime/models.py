"""Domain models adapted from DeepSeek Super-agent for personal all-scenario workflows."""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Literal

PolicyMode = Literal["off", "observe", "auto"]
TicketKind = Literal["oral_script", "article_ingest", "life_concierge"]
TicketStage = Literal["queued", "working", "awaiting_review", "idle", "ended"]


@dataclass(frozen=True)
class Trigger:
    trigger_id: str
    source: str
    thread_id: str
    sender: str
    text: str
    addressed_to_agent: bool = True


@dataclass
class Ticket:
    ticket_id: str
    kind: TicketKind
    origin_trigger_id: str
    subscribed_threads: set[str]
    topic_or_title: str
    stage: TicketStage = "queued"
    artifact_path: str = ""
    follow_up_notes: list[str] = field(default_factory=list)


@dataclass(frozen=True)
class OutboundNotice:
    channel: str
    thread_id: str
    purpose: Literal["acknowledgement", "result", "attention", "nudge", "observed_only"]
    message: str
    artifact_path: str = ""
