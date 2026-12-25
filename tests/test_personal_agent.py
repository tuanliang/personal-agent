"""End-to-end unit tests for Oral Voice Engine, LLM-Wiki Purity Guard, and Super-agent Runtime."""

from __future__ import annotations

import shutil
import tempfile
import unittest
from pathlib import Path

from personal_agent.oral.evolver import OralStyleEvolver
from personal_agent.oral.profiler import OralVoiceProfiler, analyze_oral_cadence
from personal_agent.oral.writer import OralScriptWriter, sanitize_and_audit_oral_text
from personal_agent.runtime.engine import PersonalSuperAgentRuntime, enforce_im_reply_budget
from personal_agent.runtime.models import Trigger
from personal_agent.wiki.guard import HumanPurityError, ImmutableSourceError, VaultAccessGuard
from personal_agent.wiki.ops import WikiEngine

REPO_VAULT = Path(__file__).resolve().parents[1] / "vault"


class PersonalAgentTestSuite(unittest.TestCase):
    def setUp(self) -> None:
        self.tmp_dir = Path(tempfile.mkdtemp(prefix="pagent-test-"))
        self.vault = self.tmp_dir / "vault"
        shutil.copytree(REPO_VAULT, self.vault)

    def tearDown(self) -> None:
        shutil.rmtree(self.tmp_dir, ignore_errors=True)

    def test_oral_cadence_and_profile_ingest(self) -> None:
        sample = (
            "前几天有个朋友问我，为什么他每次写口播稿都像在念说明书？"
            "说白了，问题就出在太想把每句话都写圆满。我后来发现，真正好听的口播全是短句，"
            "更有意思的是，你留一点口语停顿，听众反而更容易跟上你的思路。"
        )
        metrics = analyze_oral_cadence(sample)
        self.assertGreater(metrics.clause_count, 4)
        self.assertIn("说白了", metrics.top_connectors)
        self.assertIn("我后来发现", metrics.top_connectors)

        from personal_agent.frontmatter import parse_markdown_document

        before_meta, _ = parse_markdown_document(
            (self.vault / "craft" / "voice" / "my-oral-style.md").read_text(encoding="utf-8")
        )
        expected_count = int(before_meta.get("sample_count", 0)) + 1

        profiler = OralVoiceProfiler(self.vault)
        saved_path, _ = profiler.ingest_sample("口播为什么像念说明书", sample, source_role="self")
        self.assertTrue(saved_path.exists())
        style_md = (self.vault / "craft" / "voice" / "my-oral-style.md").read_text(encoding="utf-8")
        self.assertIn(f"sample_count: {expected_count}", style_md)
        pairs_md = (self.vault / "craft" / "voice" / "golden-pairs.md").read_text(encoding="utf-8")
        self.assertIn("口播为什么像念说明书", pairs_md)

    def test_oral_script_generation_and_anti_ai_audit(self) -> None:
        dirty = "总而言之，这套底层逻辑能够赋能我们的日常创作。不仅如此，家人们一定要抓住这个抓手。"
        cleaned, report = sanitize_and_audit_oral_text(dirty)
        self.assertNotIn("总而言之", cleaned)
        self.assertNotIn("赋能", cleaned)
        self.assertNotIn("抓手", cleaned)
        self.assertGreaterEqual(len(report.banned_hits_removed), 4)

        writer = OralScriptWriter(self.vault)
        bundle = writer.generate_script("为什么搭个人助手别先搞向量数据库", duration_minutes=2.0)
        self.assertTrue(bundle.output_path.exists())
        self.assertIn("说白了", bundle.full_script)
        self.assertIn("[换气]", bundle.teleprompter_script)
        self.assertTrue(len(bundle.short_hook_script) > 30)

    def test_diff_evolution_promotes_to_validated_after_three_confirmations(self) -> None:
        evolver = OralStyleEvolver(self.vault)
        draft = "其实这件事一点都不复杂，只需要两步就能跑通。"
        final = "老实说这件事真不复杂，两步就能跑通。"

        r1 = evolver.evolve_from_diff(draft, final)
        self.assertEqual(r1.observations_updated[0].tier, "emerging")
        r2 = evolver.evolve_from_diff(draft, final)
        self.assertEqual(r2.observations_updated[0].tier, "established")
        r3 = evolver.evolve_from_diff(draft, final)
        self.assertEqual(r3.observations_updated[0].tier, "validated")
        self.assertGreaterEqual(len(r3.newly_validated), 1)

        style_md = (self.vault / "craft" / "voice" / "my-oral-style.md").read_text(encoding="utf-8")
        self.assertIn("[validated · 命中 3 次]", style_md)

    def test_ideas_human_purity_and_sources_immutability_guards(self) -> None:
        guard = VaultAccessGuard(self.vault)
        with self.assertRaises(HumanPurityError):
            guard.check_write(self.vault / "ideas" / "topics.md", actor="agent")

        existing_source = self.vault / "sources" / "oral-samples" / "sample-01-starter.md"
        with self.assertRaises(ImmutableSourceError):
            guard.check_write(existing_source, actor="agent")

    def test_superagent_fast_path_and_subscription_passthrough(self) -> None:
        runtime = PersonalSuperAgentRuntime(self.vault, proactive_mode="observe")

        # 1. Fast-Path /idea capture uses 0 Router evaluations
        notices = runtime.receive_batch(
            [Trigger("t1", "feishu", "th-capture", "owner", "/idea 聊聊周末独处充电的小习惯")]
        )
        self.assertEqual(len(notices), 1)
        self.assertEqual(runtime.router_eval_count, 0)
        self.assertIn("周末独处充电", (self.vault / "ideas" / "topics.md").read_text(encoding="utf-8"))

        # 2. Opening an oral script ticket uses Router once and subscribes to thread
        n2 = runtime.receive_batch(
            [Trigger("t2", "feishu", "th-oral-1", "owner", "写口播：为什么效率工具越囤越焦虑")]
        )
        self.assertEqual(runtime.router_eval_count, 1)
        self.assertEqual(n2[0].purpose, "result")

        # 3. Follow-up on the same thread bypasses Router via Subscription direct pass-through!
        n3 = runtime.receive_batch(
            [Trigger("t3", "feishu", "th-oral-1", "owner", "把结尾改得更克制一点")]
        )
        self.assertEqual(runtime.router_eval_count, 1)
        self.assertEqual(runtime.direct_passthrough_count, 1)
        self.assertIn("直通续办", n3[0].message)

        # 4. IM budget hard limit check
        overlong = "这是一段非常长的即时通讯回复内容，" * 20
        capped = enforce_im_reply_budget(overlong, max_units=100)
        self.assertTrue(capped.endswith("…（详情见仓库文档）"))

    def test_wiki_ingest_and_lint_detects_broken_wikilinks(self) -> None:
        wiki = WikiEngine(self.vault)
        art_path = wiki.ingest_article(
            title="注意力管理笔记",
            raw_content="这篇文章提到了 [[不存在的概念节点]] 以及日常低摩擦记录的重要性。",
            source_url="https://example.com/attention",
        )
        self.assertTrue(art_path.exists())
        report = wiki.lint_vault()
        broken_targets = [target for _, target in report.broken_wikilinks]
        self.assertIn("不存在的概念节点", broken_targets)
        self.assertGreaterEqual(len(report.unread_articles), 1)


if __name__ == "__main__":
    unittest.main()
