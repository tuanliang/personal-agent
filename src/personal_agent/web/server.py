"""Zero-dependency multi-threaded local HTTP server for the Personal Super-Agent Workbench."""

from __future__ import annotations

import json
import mimetypes
import threading
import urllib.parse
import webbrowser
from dataclasses import asdict
from http import HTTPStatus
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from typing import Any

from ..frontmatter import dump_markdown_document, extract_wikilinks, parse_markdown_document
from ..llm import LLMClient, LLMConfig
from ..oral.evolver import OralStyleEvolver
from ..oral.profiler import OralVoiceProfiler
from ..oral.writer import OralScriptWriter, sanitize_and_audit_oral_text
from ..runtime.engine import PersonalSuperAgentRuntime
from ..runtime.models import Trigger
from ..settings import SettingsStore
from ..trends import fetch_and_categorize_trends, load_cached_trends, save_trends_digest
from ..wiki.guard import HumanPurityError, ImmutableSourceError
from ..wiki.ops import WikiEngine


def resolve_default_web_dir(vault_root: Path) -> Path:
    """Locate the top-level web/ directory next to vault/ or relative to package source."""
    candidate = vault_root.resolve().parent / "web"
    if candidate.is_dir():
        return candidate
    pkg_repo_web = Path(__file__).resolve().parents[3] / "web"
    if pkg_repo_web.is_dir():
        return pkg_repo_web
    return candidate


class PersonalAgentWebApp:
    """Thread-safe application controller backing all /api/* endpoints."""

    def __init__(
        self,
        vault_root: Path,
        web_root: Path | None = None,
        settings_store: SettingsStore | None = None,
    ) -> None:
        self.vault_root = vault_root.resolve()
        self.web_root = (web_root or resolve_default_web_dir(self.vault_root)).resolve()
        self.settings_store = settings_store or SettingsStore.default_for_vault(self.vault_root)
        self._lock = threading.RLock()
        self._trigger_seq = 0
        self.chat_history: list[dict[str, Any]] = []

        settings = self.settings_store.load()
        self.runtime = PersonalSuperAgentRuntime(
            self.vault_root,
            proactive_mode=settings.proactive_mode,
            llm=self._make_llm("worker"),
        )

    def _make_llm(self, role: str = "worker") -> LLMClient:
        settings = self.settings_store.load()
        return LLMClient(LLMConfig.from_settings(settings, role=role))

    def _sync_runtime_settings(self) -> None:
        settings = self.settings_store.load()
        llm = self._make_llm("worker")
        self.runtime.proactive_mode = settings.proactive_mode
        self.runtime.llm = llm
        self.runtime.wiki.llm = llm
        self.runtime.oral_writer.llm = llm

    def _safe_vault_file(self, rel_path: str) -> Path:
        cleaned = rel_path.strip().lstrip("/")
        resolved = (self.vault_root / cleaned).resolve()
        try:
            resolved.relative_to(self.vault_root)
        except ValueError as exc:
            raise PermissionError(f"非法路径访问: {rel_path}") from exc
        return resolved

    # ─── Overview & Settings ───────────────────────────────────────────────

    def get_overview(self) -> dict[str, Any]:
        with self._lock:
            settings = self.settings_store.load()
            llm = self._make_llm("worker")

            style_path = self.vault_root / "craft" / "voice" / "my-oral-style.md"
            pairs_path = self.vault_root / "craft" / "voice" / "golden-pairs.md"
            style_raw = style_path.read_text(encoding="utf-8") if style_path.exists() else ""
            style_meta, style_body = parse_markdown_document(style_raw) if style_raw else ({}, "")
            pairs_raw = pairs_path.read_text(encoding="utf-8") if pairs_path.exists() else ""

            oral_samples = list((self.vault_root / "sources" / "oral-samples").rglob("*.md"))
            scripts = list((self.vault_root / "writing" / "scripts").rglob("*.md"))
            articles = list((self.vault_root / "sources" / "articles").rglob("*.md"))
            unread_cnt = 0
            for art in articles:
                m, _ = parse_markdown_document(art.read_text(encoding="utf-8"))
                if m.get("status") == "unread":
                    unread_cnt += 1

            ideas_cnt = sum(
                sum(1 for ln in p.read_text(encoding="utf-8").splitlines() if ln.strip().startswith("- "))
                for p in (self.vault_root / "ideas").glob("*.md")
            )
            principles_file = self.vault_root / "reflections" / "principles.md"
            principles_cnt = (
                sum(1 for ln in principles_file.read_text(encoding="utf-8").splitlines() if ln.strip().startswith("- "))
                if principles_file.exists()
                else 0
            )
            todos = self.get_todos()["items"]
            open_todos = sum(1 for item in todos if not item["done"])

            return {
                "llm": {
                    "live": llm.is_live,
                    "base_url": settings.effective_base_url(),
                    "router_model": settings.router_model,
                    "worker_model": settings.worker_model,
                    "has_key": bool(settings.effective_api_key()),
                    "masked_key": settings.masked_key(),
                    "proactive_mode": settings.proactive_mode,
                    "speaking_cpm": settings.speaking_cpm,
                },
                "voice": {
                    "sample_count": int(style_meta.get("sample_count", len(oral_samples))),
                    "confidence": str(style_meta.get("confidence", "emerging")),
                    "avg_clause_target": style_meta.get("avg_clause_target", 15.0),
                    "updated": str(style_meta.get("updated", "")),
                    "style_markdown": style_body.strip(),
                    "style_raw": style_raw,
                    "golden_pairs_raw": pairs_raw,
                },
                "stats": {
                    "oral_samples": len(oral_samples),
                    "scripts": len(scripts),
                    "articles": len(articles),
                    "unread_articles": unread_cnt,
                    "ideas": ideas_cnt,
                    "open_todos": open_todos,
                    "principles": principles_cnt,
                },
                "runtime": self._serialize_runtime_state(),
            }

    def get_settings(self) -> dict[str, Any]:
        settings = self.settings_store.load()
        return {
            "base_url": settings.effective_base_url(),
            "has_key": bool(settings.effective_api_key()),
            "masked_key": settings.masked_key(),
            "router_model": settings.router_model,
            "worker_model": settings.worker_model,
            "proactive_mode": settings.proactive_mode,
            "speaking_cpm": settings.speaking_cpm,
        }

    def update_settings(self, payload: dict[str, Any]) -> dict[str, Any]:
        with self._lock:
            self.settings_store.save(payload)
            self._sync_runtime_settings()
            return self.get_settings()

    def test_llm_connection(self, payload: dict[str, Any] | None = None) -> dict[str, Any]:
        settings = self.settings_store.load()
        if payload:
            base_url = str(payload.get("base_url") or settings.effective_base_url()).rstrip("/")
            raw_key = str(payload.get("api_key") or "").strip()
            api_key = raw_key if (raw_key and "****" not in raw_key) else settings.effective_api_key()
            model = str(payload.get("worker_model") or settings.worker_model).strip()
            cfg = LLMConfig(base_url=base_url, model=model, api_key=api_key, timeout_seconds=20)
        else:
            cfg = LLMConfig.from_settings(settings, role="worker")

        client = LLMClient(cfg)
        reply, diag = client.complete_with_diagnostics(
            "你是一个连通性测试助手，请只回复『连接成功』四个字。",
            "ping",
            temperature=0.0,
        )
        return {
            "ok": reply is not None,
            "model": cfg.model,
            "base_url": cfg.base_url,
            "reply": reply or "",
            "message": diag,
        }

    # ─── Oral Studio ───────────────────────────────────────────────────────

    def ingest_oral_sample(self, payload: dict[str, Any]) -> dict[str, Any]:
        title = str(payload.get("title") or "").strip()
        content = str(payload.get("content") or "").strip()
        role = str(payload.get("source_role") or "self").strip()
        if not content:
            raise ValueError("口播样本内容不能为空。")
        if role not in ("self", "reference"):
            role = "self"
        if not title:
            title = content.splitlines()[0][:24].strip("# ") or "未命名口播样本"

        with self._lock:
            profiler = OralVoiceProfiler(self.vault_root, llm=self._make_llm("worker"))
            saved_path, metrics = profiler.ingest_sample(title=title, raw_text=content, source_role=role)  # type: ignore[arg-type]
            overview = self.get_overview()
            return {
                "saved_rel_path": str(saved_path.relative_to(self.vault_root)),
                "metrics": asdict(metrics),
                "voice": overview["voice"],
            }

    def save_voice_profile(self, payload: dict[str, Any]) -> dict[str, Any]:
        with self._lock:
            if isinstance(payload.get("style_raw"), str) and payload["style_raw"].strip():
                style_path = self.vault_root / "craft" / "voice" / "my-oral-style.md"
                style_path.parent.mkdir(parents=True, exist_ok=True)
                style_path.write_text(payload["style_raw"].strip() + "\n", encoding="utf-8")
            if isinstance(payload.get("golden_pairs_raw"), str) and payload["golden_pairs_raw"].strip():
                pairs_path = self.vault_root / "craft" / "voice" / "golden-pairs.md"
                pairs_path.parent.mkdir(parents=True, exist_ok=True)
                pairs_path.write_text(payload["golden_pairs_raw"].strip() + "\n", encoding="utf-8")
            return self.get_overview()["voice"]

    def list_oral_scripts(self) -> dict[str, Any]:
        scripts_dir = self.vault_root / "writing" / "scripts"
        scripts_dir.mkdir(parents=True, exist_ok=True)
        items: list[dict[str, Any]] = []
        for path in sorted(scripts_dir.glob("*.md"), reverse=True):
            meta, _ = parse_markdown_document(path.read_text(encoding="utf-8"))
            items.append(
                {
                    "rel_path": str(path.relative_to(self.vault_root)),
                    "topic": str(meta.get("topic") or path.stem),
                    "status": str(meta.get("status") or "draft"),
                    "char_count": int(meta.get("char_count", 0)),
                    "estimated_seconds": int(meta.get("estimated_seconds", 0)),
                    "created_at": str(meta.get("created_at") or ""),
                }
            )
        return {"items": items}

    def get_oral_script(self, rel_path: str) -> dict[str, Any]:
        target = self._safe_vault_file(rel_path)
        if not target.exists():
            raise FileNotFoundError(f"找不到口播脚本: {rel_path}")
        raw = target.read_text(encoding="utf-8")
        meta, body = parse_markdown_document(raw)
        sections = self._parse_script_sections(body)
        return {
            "rel_path": str(target.relative_to(self.vault_root)),
            "meta": meta,
            "outline_card": sections.get("outline", ""),
            "full_script": sections.get("full", ""),
            "teleprompter_script": sections.get("teleprompter", ""),
            "short_hook_script": sections.get("hook", ""),
            "audit_markdown": sections.get("audit", ""),
            "raw_markdown": raw,
        }

    def draft_oral_script(self, payload: dict[str, Any]) -> dict[str, Any]:
        topic = str(payload.get("topic") or "").strip()
        raw_tags = payload.get("tags")
        selected_tags = [str(t).strip() for t in raw_tags if str(t).strip()] if isinstance(raw_tags, list) else []
        if not topic and not selected_tags:
            raise ValueError("请输入本期口播主题，或至少选择一个主题标签。")
        if not topic:
            topic = f"聊聊关于「{'、'.join(selected_tags[:2])}」的一件最近小事"
        settings = self.settings_store.load()
        minutes = float(payload.get("duration_minutes") or 5.0)
        cpm = int(payload.get("chars_per_minute") or settings.speaking_cpm)

        with self._lock:
            writer = OralScriptWriter(self.vault_root, llm=self._make_llm("worker"))
            bundle = writer.generate_script(
                topic=topic,
                duration_minutes=minutes,
                chars_per_minute=cpm,
                selected_tags=selected_tags,
            )
            rel_path = str(bundle.output_path.relative_to(self.vault_root))
            return {
                "rel_path": rel_path,
                "topic": bundle.topic,
                "outline_card": bundle.outline_card,
                "full_script": bundle.full_script,
                "teleprompter_script": bundle.teleprompter_script,
                "short_hook_script": bundle.short_hook_script,
                "referenced_wiki_paths": bundle.referenced_wiki_paths,
                "selected_tags": selected_tags,
                "audit": asdict(bundle.audit),
            }

    def evolve_oral_script(self, payload: dict[str, Any]) -> dict[str, Any]:
        rel_path = str(payload.get("script_rel_path") or "").strip()
        original_draft = str(payload.get("original_draft") or "").strip()
        edited_final = str(payload.get("edited_final") or "").strip()
        if not original_draft or not edited_final:
            raise ValueError("初稿与修改定稿均不能为空。")

        with self._lock:
            evolver = OralStyleEvolver(self.vault_root)
            res = evolver.evolve_from_diff(original_draft, edited_final)

            updated_script_data = None
            if rel_path:
                target = self._safe_vault_file(rel_path)
                if target.exists():
                    meta, body = parse_markdown_document(target.read_text(encoding="utf-8"))
                    sections = self._parse_script_sections(body)
                    cleaned_final, audit = sanitize_and_audit_oral_text(
                        edited_final,
                        chars_per_minute=self.settings_store.load().speaking_cpm,
                    )
                    teleprompter = OralScriptWriter._to_teleprompter_version(cleaned_final)
                    short_hook = sections.get("hook") or OralScriptWriter._to_short_video_hook(
                        str(meta.get("topic") or ""), cleaned_final
                    )
                    meta["status"] = "finalized"
                    meta["char_count"] = audit.char_count
                    meta["estimated_seconds"] = audit.estimated_seconds

                    new_body = (
                        f"# 口播脚本：{meta.get('topic', target.stem)}\n\n"
                        f"## 0. 轻量确认卡（<=100 词 IM 预览）\n\n{sections.get('outline', '')}\n\n"
                        f"## 1. 口播逐字稿（自然原声版）\n\n{cleaned_final}\n\n"
                        f"## 2. 提词器气口版（含停顿与重音标记）\n\n{teleprompter}\n\n"
                        f"## 3. 30 秒短视频钩子浓缩版\n\n{short_hook}\n\n"
                        f"## 4. 上口度与去 AI 味自检报告\n\n"
                        f"- 定稿状态：**已人工润色定稿并回写声纹库**\n"
                        f"- 预估口播时长：约 **{audit.estimated_seconds} 秒**（共 {audit.char_count} 字）\n"
                    )
                    target.write_text(dump_markdown_document(meta, new_body), encoding="utf-8")
                    updated_script_data = self.get_oral_script(rel_path)

            return {
                "avg_clause_delta": res.avg_clause_delta,
                "observations_updated": [asdict(item) for item in res.observations_updated],
                "newly_validated": [asdict(item) for item in res.newly_validated],
                "voice": self.get_overview()["voice"],
                "script": updated_script_data,
            }

    # ─── Super-agent Console & Nudges ──────────────────────────────────────

    def send_chat_message(self, payload: dict[str, Any]) -> dict[str, Any]:
        text = str(payload.get("text") or "").strip()
        if not text:
            raise ValueError("消息内容不能为空。")
        thread_id = str(payload.get("thread_id") or "web-main").strip() or "web-main"
        addressed = bool(payload.get("addressed_to_agent", True))

        with self._lock:
            self._sync_runtime_settings()
            self._trigger_seq += 1
            trig = Trigger(
                trigger_id=f"web-{self._trigger_seq:04d}",
                source="web-console",
                thread_id=thread_id,
                sender="owner",
                text=text,
                addressed_to_agent=addressed,
            )
            self.chat_history.append(
                {
                    "role": "user",
                    "thread_id": thread_id,
                    "addressed": addressed,
                    "text": text,
                }
            )
            notices = self.runtime.receive_batch([trig])
            serialized_notices = [asdict(n) for n in notices]
            for n in serialized_notices:
                self.chat_history.append(
                    {
                        "role": "agent",
                        "thread_id": n["thread_id"],
                        "purpose": n["purpose"],
                        "text": n["message"],
                        "artifact_path": n["artifact_path"],
                    }
                )
            return {
                "notices": serialized_notices,
                "history": self.chat_history[-50:],
                "runtime": self._serialize_runtime_state(),
            }

    def trigger_nudge(self, payload: dict[str, Any]) -> dict[str, Any]:
        mode = str(payload.get("mode") or "unread").strip()
        with self._lock:
            self._sync_runtime_settings()
            notice = (
                self.runtime.build_daily_unread_nudge()
                if mode == "unread"
                else self.runtime.build_self_persuasion_nudge()
            )
            if notice is None:
                return {"ok": False, "message": "当前暂无待唤醒的未读文章或原则条目。"}
            entry = {
                "role": "agent",
                "thread_id": notice.thread_id,
                "purpose": notice.purpose,
                "text": notice.message,
                "artifact_path": notice.artifact_path,
            }
            self.chat_history.append(entry)
            return {"ok": True, "notice": asdict(notice), "history": self.chat_history[-50:]}

    # ─── LLM-Wiki & Vault Browser ──────────────────────────────────────────

    def get_wiki_tags(self) -> dict[str, Any]:
        wiki = WikiEngine(self.vault_root, llm=self._make_llm("worker"))
        tags = wiki.list_theme_tags()
        return {"tags": tags}

    def get_wiki_tree(self, tag_filter: str = "") -> dict[str, Any]:
        groups: dict[str, list[dict[str, Any]]] = {}
        clean_filter = tag_filter.strip()
        for path in sorted(self.vault_root.rglob("*.md")):
            rel = path.relative_to(self.vault_root)
            parts = rel.parts
            domain = parts[0] if len(parts) > 1 else "root"
            meta, _ = parse_markdown_document(path.read_text(encoding="utf-8"))
            themes = meta.get("themes") if isinstance(meta.get("themes"), list) else []
            tags = meta.get("tags") if isinstance(meta.get("tags"), list) else []
            theme_list = [str(t) for t in themes if str(t).strip()]
            all_tags = theme_list + [str(t) for t in tags if str(t).strip() and str(t) not in theme_list]

            if clean_filter and clean_filter not in all_tags:
                continue

            badge = ""
            if parts[0] == "ideas":
                badge = "人工保护"
            elif parts[0] == "sources":
                badge = "素材只读"

            fallback_name = path.parent.name if path.stem == "00-full-transcript" else path.stem
            title = str(meta.get("title") or meta.get("topic") or fallback_name)
            groups.setdefault(domain, []).append(
                {
                    "rel_path": str(rel),
                    "name": title if path.stem == "00-full-transcript" else fallback_name,
                    "title": title,
                    "source": str(meta.get("source") or meta.get("author") or ""),
                    "themes": theme_list,
                    "tags": all_tags,
                    "status": str(meta.get("status") or ""),
                    "badge": badge,
                }
            )
        return {"groups": groups}

    def get_wiki_doc(self, rel_path: str) -> dict[str, Any]:
        target = self._safe_vault_file(rel_path)
        if not target.exists():
            # Allow resolving by stem name for [[wikilink]] clicks
            stem_name = Path(rel_path).stem
            matches = [p for p in self.vault_root.rglob(f"{stem_name}.md")]
            if not matches:
                raise FileNotFoundError(f"找不到文档: {rel_path}")
            target = matches[0]

        raw = target.read_text(encoding="utf-8")
        meta, body = parse_markdown_document(raw)
        outgoing = extract_wikilinks(body)

        # Compute bi-directional backlinks across vault
        stem = target.stem
        rel_no_ext = str(target.relative_to(self.vault_root).with_suffix(""))
        backlinks: list[dict[str, str]] = []
        for other in sorted(self.vault_root.rglob("*.md")):
            if other == target:
                continue
            other_links = extract_wikilinks(other.read_text(encoding="utf-8"))
            if stem in other_links or rel_no_ext in other_links:
                backlinks.append(
                    {
                        "rel_path": str(other.relative_to(self.vault_root)),
                        "title": other.stem,
                    }
                )

        top_dir = target.relative_to(self.vault_root).parts[0]
        return {
            "rel_path": str(target.relative_to(self.vault_root)),
            "title": str(meta.get("title") or meta.get("topic") or target.stem),
            "meta": meta,
            "body": body.strip(),
            "outgoing_links": outgoing,
            "backlinks": backlinks,
            "protection": "human_only" if top_dir == "ideas" else ("immutable" if top_dir == "sources" else "normal"),
        }

    def capture_wiki_fragment(self, payload: dict[str, Any]) -> dict[str, Any]:
        kind = str(payload.get("kind") or "todo").strip()
        text = str(payload.get("text") or "").strip()
        if kind not in ("todo", "idea-topic", "idea-life", "principle"):
            raise ValueError(f"不支持的碎片类型: {kind}")
        if not text:
            raise ValueError("记录内容不能为空。")

        with self._lock:
            wiki = WikiEngine(self.vault_root, llm=self._make_llm("worker"))
            saved = wiki.capture_fragment(kind, text, actor="human")  # type: ignore[arg-type]
            return {
                "rel_path": str(saved.relative_to(self.vault_root)),
                "todos": self.get_todos()["items"],
            }

    def get_todos(self) -> dict[str, Any]:
        todo_path = self.vault_root / "todo.md"
        if not todo_path.exists():
            return {"items": []}
        items: list[dict[str, Any]] = []
        for idx, line in enumerate(todo_path.read_text(encoding="utf-8").splitlines()):
            stripped = line.strip()
            if stripped.startswith("- [ ] ") or stripped.startswith("- [x] ") or stripped.startswith("- [X] "):
                done = not stripped.startswith("- [ ] ")
                items.append({"line_index": idx, "done": done, "text": stripped[6:].strip()})
        return {"items": items}

    def toggle_todo(self, payload: dict[str, Any]) -> dict[str, Any]:
        line_idx = int(payload.get("line_index", -1))
        done = bool(payload.get("done", True))
        todo_path = self.vault_root / "todo.md"
        if not todo_path.exists():
            raise FileNotFoundError("todo.md 不存在")

        with self._lock:
            lines = todo_path.read_text(encoding="utf-8").splitlines()
            if 0 <= line_idx < len(lines):
                stripped = lines[line_idx].strip()
                if stripped.startswith("- ["):
                    body_txt = stripped[6:].strip()
                    lines[line_idx] = f"- [{'x' if done else ' '}] {body_txt}"
                    todo_path.write_text("\n".join(lines) + "\n", encoding="utf-8")
            return self.get_todos()

    def ingest_article(self, payload: dict[str, Any]) -> dict[str, Any]:
        title = str(payload.get("title") or "").strip()
        content = str(payload.get("content") or "").strip()
        url = str(payload.get("url") or "").strip()
        if not content:
            raise ValueError("文章正文内容不能为空。")
        if not title:
            title = content.splitlines()[0][:28].strip("# ") or "未命名收藏文章"

        with self._lock:
            wiki = WikiEngine(self.vault_root, llm=self._make_llm("worker"))
            saved = wiki.ingest_article(title=title, raw_content=content, source_url=url)
            rel = str(saved.relative_to(self.vault_root))
            return {"rel_path": rel, "doc": self.get_wiki_doc(rel)}

    def update_article_status(self, payload: dict[str, Any]) -> dict[str, Any]:
        rel_path = str(payload.get("rel_path") or "").strip()
        new_status = str(payload.get("status") or "read").strip()
        if new_status not in ("read", "unread"):
            raise ValueError("状态仅支持 read 或 unread")
        target = self._safe_vault_file(rel_path)
        if not target.exists():
            raise FileNotFoundError(rel_path)

        with self._lock:
            meta, body = parse_markdown_document(target.read_text(encoding="utf-8"))
            meta["status"] = new_status
            target.write_text(dump_markdown_document(meta, body), encoding="utf-8")
            return self.get_wiki_doc(rel_path)

    def get_latest_trends(self) -> dict[str, Any]:
        cached = load_cached_trends(self.vault_root)
        if cached:
            return {"ok": True, "cached": True, **cached}
        return {"ok": True, "cached": False, "fetched_at": "", "total_raw": 0, "categories": []}

    def refresh_trends(self, payload: dict[str, Any] | None = None) -> dict[str, Any]:
        per_cat = int((payload or {}).get("per_category") or 10)
        per_cat = max(1, min(20, per_cat))
        data = fetch_and_categorize_trends(per_category=per_cat)
        with self._lock:
            saved = save_trends_digest(self.vault_root, data)
            rel = str(saved.relative_to(self.vault_root))
        return {"ok": True, "cached": False, "saved_rel_path": rel, **data}

    def run_wiki_lint(self) -> dict[str, Any]:
        with self._lock:
            wiki = WikiEngine(self.vault_root, llm=self._make_llm("worker"))
            report = wiki.lint_vault()
            return {
                "total_markdown_files": report.total_markdown_files,
                "broken_wikilinks": [
                    {"source": src, "target": tgt} for src, tgt in report.broken_wikilinks
                ],
                "missing_frontmatter": report.missing_frontmatter,
                "unread_articles": report.unread_articles,
                "domain_distribution": report.domain_distribution,
                "markdown_summary": report.markdown_summary,
            }

    # ─── Internal Helpers ──────────────────────────────────────────────────

    def _serialize_runtime_state(self) -> dict[str, Any]:
        tickets_list = [
            {
                "ticket_id": t.ticket_id,
                "kind": t.kind,
                "stage": t.stage,
                "topic_or_title": t.topic_or_title,
                "threads": sorted(t.subscribed_threads),
                "artifact_path": t.artifact_path,
                "follow_ups": t.follow_up_notes,
            }
            for t in reversed(list(self.runtime.tickets.values()))
        ]
        return {
            "proactive_mode": self.runtime.proactive_mode,
            "router_eval_count": self.runtime.router_eval_count,
            "direct_passthrough_count": self.runtime.direct_passthrough_count,
            "tickets": tickets_list,
            "history": self.chat_history[-50:],
        }

    @staticmethod
    def _parse_script_sections(body: str) -> dict[str, str]:
        markers = [
            ("outline", "## 0. "),
            ("full", "## 1. "),
            ("teleprompter", "## 2. "),
            ("hook", "## 3. "),
            ("audit", "## 4. "),
        ]
        positions: list[tuple[int, int, str]] = []
        for key, prefix in markers:
            idx = body.find(prefix)
            if idx != -1:
                line_end = body.find("\n", idx)
                content_start = (line_end + 1) if line_end != -1 else len(body)
                positions.append((idx, content_start, key))
        positions.sort(key=lambda item: item[0])

        result: dict[str, str] = {}
        for i, (_, content_start, key) in enumerate(positions):
            next_start = positions[i + 1][0] if i + 1 < len(positions) else len(body)
            result[key] = body[content_start:next_start].strip()
        if not result and body.strip():
            result["full"] = body.strip()
        return result


def create_http_server(
    app: PersonalAgentWebApp,
    host: str = "127.0.0.1",
    port: int = 8765,
) -> ThreadingHTTPServer:
    """Create a configured ThreadingHTTPServer bound to host:port."""

    class Handler(BaseHTTPRequestHandler):
        def log_message(self, format: str, *args: Any) -> None:  # noqa: A002
            return

        def do_GET(self) -> None:  # noqa: N802
            parsed = urllib.parse.urlparse(self.path)
            path = parsed.path
            query = urllib.parse.parse_qs(parsed.query)

            try:
                if path == "/api/overview":
                    self._send_json(app.get_overview())
                elif path == "/api/settings":
                    self._send_json(app.get_settings())
                elif path == "/api/oral/scripts":
                    self._send_json(app.list_oral_scripts())
                elif path == "/api/oral/script":
                    rel = (query.get("path") or [""])[0]
                    self._send_json(app.get_oral_script(rel))
                elif path == "/api/wiki/tree":
                    tag_q = (query.get("tag") or [""])[0]
                    self._send_json(app.get_wiki_tree(tag_filter=tag_q))
                elif path == "/api/wiki/tags":
                    self._send_json(app.get_wiki_tags())
                elif path == "/api/wiki/doc":
                    rel = (query.get("path") or [""])[0]
                    self._send_json(app.get_wiki_doc(rel))
                elif path == "/api/wiki/todos":
                    self._send_json(app.get_todos())
                elif path == "/api/trends/latest":
                    self._send_json(app.get_latest_trends())
                else:
                    self._serve_static(path)
            except Exception as exc:  # noqa: BLE001
                self._handle_exception(exc)

        def do_POST(self) -> None:  # noqa: N802
            self._dispatch_mutation("POST")

        def do_PUT(self) -> None:  # noqa: N802
            self._dispatch_mutation("PUT")

        def _dispatch_mutation(self, method: str) -> None:
            parsed = urllib.parse.urlparse(self.path)
            path = parsed.path
            try:
                payload = self._read_json_body()
                if method == "PUT" and path == "/api/settings":
                    self._send_json(app.update_settings(payload))
                elif method == "POST" and path == "/api/settings/test-llm":
                    self._send_json(app.test_llm_connection(payload))
                elif method == "POST" and path == "/api/oral/ingest":
                    self._send_json(app.ingest_oral_sample(payload))
                elif method == "PUT" and path == "/api/oral/profile":
                    self._send_json(app.save_voice_profile(payload))
                elif method == "POST" and path == "/api/oral/draft":
                    self._send_json(app.draft_oral_script(payload))
                elif method == "POST" and path == "/api/oral/evolve":
                    self._send_json(app.evolve_oral_script(payload))
                elif method == "POST" and path == "/api/chat/send":
                    self._send_json(app.send_chat_message(payload))
                elif method == "POST" and path == "/api/runtime/nudge":
                    self._send_json(app.trigger_nudge(payload))
                elif method == "POST" and path == "/api/wiki/capture":
                    self._send_json(app.capture_wiki_fragment(payload))
                elif method == "POST" and path == "/api/wiki/todo-toggle":
                    self._send_json(app.toggle_todo(payload))
                elif method == "POST" and path == "/api/wiki/ingest-article":
                    self._send_json(app.ingest_article(payload))
                elif method == "POST" and path == "/api/wiki/article-status":
                    self._send_json(app.update_article_status(payload))
                elif method == "POST" and path == "/api/wiki/lint":
                    self._send_json(app.run_wiki_lint())
                elif method == "POST" and path == "/api/trends/refresh":
                    self._send_json(app.refresh_trends(payload))
                else:
                    self._send_json({"error": f"未知接口: {method} {path}"}, status=HTTPStatus.NOT_FOUND)
            except Exception as exc:  # noqa: BLE001
                self._handle_exception(exc)

        def _read_json_body(self) -> dict[str, Any]:
            length = int(self.headers.get("Content-Length") or "0")
            if length <= 0:
                return {}
            raw = self.rfile.read(length).decode("utf-8")
            data = json.loads(raw) if raw.strip() else {}
            if not isinstance(data, dict):
                raise ValueError("JSON 请求体必须为对象。")
            return data

        def _serve_static(self, req_path: str) -> None:
            clean_rel = "index.html" if req_path in ("", "/") else req_path.lstrip("/")
            target = (app.web_root / clean_rel).resolve()
            try:
                target.relative_to(app.web_root)
            except ValueError as exc:
                raise PermissionError("静态资源路径越界") from exc

            if not target.is_file():
                self._send_json({"error": f"资源不存在: {req_path}"}, status=HTTPStatus.NOT_FOUND)
                return

            ctype, _ = mimetypes.guess_type(str(target))
            if target.suffix == ".js":
                ctype = "application/javascript; charset=utf-8"
            elif target.suffix == ".css":
                ctype = "text/css; charset=utf-8"
            elif target.suffix == ".html":
                ctype = "text/html; charset=utf-8"
            content = target.read_bytes()
            self.send_response(HTTPStatus.OK)
            self.send_header("Content-Type", ctype or "application/octet-stream")
            self.send_header("Content-Length", str(len(content)))
            self.send_header("Cache-Control", "no-store")
            self.end_headers()
            self.wfile.write(content)

        def _handle_exception(self, exc: Exception) -> None:
            if isinstance(exc, ValueError):
                self._send_json({"error": str(exc)}, status=HTTPStatus.BAD_REQUEST)
            elif isinstance(exc, (PermissionError, HumanPurityError, ImmutableSourceError)):
                self._send_json({"error": str(exc)}, status=HTTPStatus.FORBIDDEN)
            elif isinstance(exc, FileNotFoundError):
                self._send_json({"error": str(exc)}, status=HTTPStatus.NOT_FOUND)
            else:
                self._send_json({"error": f"服务内部错误: {exc}"}, status=HTTPStatus.INTERNAL_SERVER_ERROR)

        def _send_json(self, payload: Any, status: HTTPStatus = HTTPStatus.OK) -> None:
            raw = json.dumps(payload, ensure_ascii=False).encode("utf-8")
            self.send_response(status)
            self.send_header("Content-Type", "application/json; charset=utf-8")
            self.send_header("Content-Length", str(len(raw)))
            self.send_header("Cache-Control", "no-store")
            self.end_headers()
            self.wfile.write(raw)

    return ThreadingHTTPServer((host, port), Handler)


def run_web_server(
    vault_root: Path,
    host: str = "127.0.0.1",
    port: int = 8765,
    open_browser: bool = False,
) -> None:
    app = PersonalAgentWebApp(vault_root=vault_root)
    server = create_http_server(app, host=host, port=port)
    actual_port = server.server_address[1]
    url = f"http://{host}:{actual_port}"
    print(f"[Personal Super-Agent] 本地可视化工作台已启动: {url}")
    print(f"[Vault 资产目录] {app.vault_root}")
    print("按 Ctrl+C 停止服务。")
    if open_browser:
        threading.Timer(0.4, lambda: webbrowser.open(url)).start()
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        print("\n[已停止] 本地工作台服务已关闭。")
    finally:
        server.server_close()
