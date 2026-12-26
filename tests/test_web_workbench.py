"""Integration tests for the local Web Workbench HTTP server and REST API."""

from __future__ import annotations

import json
import shutil
import tempfile
import threading
import unittest
import urllib.error
import urllib.request
from pathlib import Path

from personal_agent.settings import SettingsStore
from personal_agent.web.server import PersonalAgentWebApp, create_http_server

REPO_ROOT = Path(__file__).resolve().parents[1]


class WebWorkbenchTestSuite(unittest.TestCase):
    def setUp(self) -> None:
        self.tmp_dir = Path(tempfile.mkdtemp(prefix="pagent-web-test-"))
        self.vault = self.tmp_dir / "vault"
        shutil.copytree(REPO_ROOT / "vault", self.vault)
        self.settings_store = SettingsStore(self.tmp_dir / "config" / "agent.local.json")

        self.app = PersonalAgentWebApp(
            vault_root=self.vault,
            web_root=REPO_ROOT / "web",
            settings_store=self.settings_store,
        )
        self.server = create_http_server(self.app, host="127.0.0.1", port=0)
        self.port = self.server.server_address[1]
        self.base_url = f"http://127.0.0.1:{self.port}"
        self.thread = threading.Thread(target=self.server.serve_forever, daemon=True)
        self.thread.start()

    def tearDown(self) -> None:
        self.server.shutdown()
        self.server.server_close()
        shutil.rmtree(self.tmp_dir, ignore_errors=True)

    def _req(self, method: str, path: str, body: dict | None = None) -> tuple[int, dict | str]:
        data = json.dumps(body).encode("utf-8") if body is not None else None
        headers = {"Content-Type": "application/json"} if body is not None else {}
        req = urllib.request.Request(f"{self.base_url}{path}", data=data, headers=headers, method=method)
        try:
            with urllib.request.urlopen(req, timeout=10) as resp:
                raw = resp.read().decode("utf-8")
                if "application/json" in resp.headers.get("Content-Type", ""):
                    return resp.status, json.loads(raw)
                return resp.status, raw
        except urllib.error.HTTPError as exc:
            raw = exc.read().decode("utf-8")
            return exc.code, json.loads(raw) if raw.startswith("{") else raw

    def test_static_workbench_assets_served(self) -> None:
        code, html = self._req("GET", "/")
        self.assertEqual(code, 200)
        self.assertIn("Personal Super-Agent", str(html))
        self.assertIn("teleprompter-modal", str(html))

        code_js, js = self._req("GET", "/app.js")
        self.assertEqual(code_js, 200)
        self.assertIn("initOralStudio", str(js))

    def test_oral_studio_end_to_end_via_http(self) -> None:
        # 1. Ingest oral sample
        code, ingest_res = self._req(
            "POST",
            "/api/oral/ingest",
            {
                "title": "网页端上传样本测试",
                "content": "说白了，写口播最怕端着架子。我后来发现，把每句话拆短一点，更有意思的是观众反而更爱听。",
                "source_role": "self",
            },
        )
        self.assertEqual(code, 200)
        assert isinstance(ingest_res, dict)
        self.assertIn("说白了", ingest_res["metrics"]["top_connectors"])

        # 2. Draft new oral script
        code, draft_res = self._req(
            "POST",
            "/api/oral/draft",
            {"topic": "为什么下班后总觉得时间不够用", "duration_minutes": 2.0, "chars_per_minute": 220},
        )
        self.assertEqual(code, 200)
        assert isinstance(draft_res, dict)
        rel_path = draft_res["rel_path"]
        self.assertTrue((self.vault / rel_path).exists())

        # 3. Evolve style from user edit diff
        edited = draft_res["full_script"].replace("其实", "老实说")
        code, evolve_res = self._req(
            "POST",
            "/api/oral/evolve",
            {
                "script_rel_path": rel_path,
                "original_draft": draft_res["full_script"],
                "edited_final": edited,
            },
        )
        self.assertEqual(code, 200)
        assert isinstance(evolve_res, dict)
        self.assertEqual(evolve_res["script"]["meta"]["status"], "finalized")

    def test_console_chat_wiki_backlinks_and_settings_security(self) -> None:
        # Chat Fast-Path & Ticket creation
        code, chat_res = self._req(
            "POST",
            "/api/chat/send",
            {"text": "/idea 做一个本地提词器小组件", "thread_id": "web-t1", "addressed_to_agent": True},
        )
        self.assertEqual(code, 200)
        assert isinstance(chat_res, dict)
        self.assertEqual(chat_res["runtime"]["router_eval_count"], 0)

        # Wiki bi-directional backlinks check (principles.md links to [[my-oral-style]])
        code, doc_res = self._req("GET", "/api/wiki/doc?path=craft/voice/my-oral-style.md")
        self.assertEqual(code, 200)
        assert isinstance(doc_res, dict)
        backlink_titles = [b["title"] for b in doc_res["backlinks"]]
        self.assertIn("principles", backlink_titles)

        # Settings masking check (never leak raw API key over GET)
        code, saved = self._req(
            "PUT",
            "/api/settings",
            {"base_url": "https://api.deepseek.com/v1", "api_key": "sk-secret1234567890abcd", "speaking_cpm": 230},
        )
        self.assertEqual(code, 200)
        assert isinstance(saved, dict)
        self.assertTrue(saved["has_key"])
        self.assertEqual(saved["masked_key"], "sk-****abcd")
        self.assertNotIn("secret123456", json.dumps(saved))

        # Path traversal guard check
        code_bad, _ = self._req("GET", "/api/wiki/doc?path=../../pyproject.toml")
        self.assertEqual(code_bad, 403)

    def test_theme_tags_filtering_and_tag_based_drafting(self) -> None:
        code_tags, tags_res = self._req("GET", "/api/wiki/tags")
        self.assertEqual(code_tags, 200)
        assert isinstance(tags_res, dict)
        self.assertGreater(len(tags_res["tags"]), 0)
        top_tag = tags_res["tags"][0]["tag"]

        code_tree, tree_res = self._req("GET", f"/api/wiki/tree?tag={urllib.request.quote(top_tag)}")
        self.assertEqual(code_tree, 200)
        assert isinstance(tree_res, dict)
        self.assertIn("sources", tree_res["groups"])

        code_draft, draft_res = self._req(
            "POST",
            "/api/oral/draft",
            {"topic": "", "tags": [top_tag], "duration_minutes": 5.0},
        )
        self.assertEqual(code_draft, 200)
        assert isinstance(draft_res, dict)
        self.assertEqual(draft_res["selected_tags"], [top_tag])
        self.assertGreater(len(draft_res["referenced_wiki_paths"]), 0)


if __name__ == "__main__":
    unittest.main()
