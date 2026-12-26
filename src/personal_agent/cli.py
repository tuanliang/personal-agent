"""Command-line interface (`pagent`) for local Web Workbench, Oral Studio, and LLM-Wiki."""

from __future__ import annotations

import argparse
import sys
from pathlib import Path

from .llm import LLMClient, LLMConfig
from .oral.evolver import OralStyleEvolver
from .oral.profiler import OralVoiceProfiler
from .oral.writer import OralScriptWriter
from .runtime.engine import PersonalSuperAgentRuntime
from .settings import SettingsStore
from .trends import fetch_and_categorize_trends, save_trends_digest
from .web.server import run_web_server
from .wiki.ops import WikiEngine


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="pagent",
        description="全场景个人 AI 助手命令行与本地可视化工作台（LLM-Wiki + 个人风格口播生成 + Super-agent 双层路由）",
    )
    parser.add_argument(
        "--vault",
        default="./vault",
        help="个人 LLM-Wiki 知识库目录路径（默认 ./vault）",
    )
    sub = parser.add_subparsers(dest="command", required=True)

    # 0. web / serve (Local Frontend Workbench)
    for cmd_name in ("web", "serve"):
        p_web = sub.add_parser(cmd_name, help="启动本地可视化前端工作台（口播工作台 + 对话工单台 + 双链知识库）")
        p_web.add_argument("--host", default="127.0.0.1", help="监听地址（默认 127.0.0.1 仅本机安全访问）")
        p_web.add_argument("--port", type=int, default=8765, help="监听端口（默认 8765）")
        p_web.add_argument("--open", action="store_true", help="启动后自动打开系统默认浏览器")

    # 1. oral-ingest
    p_ingest_oral = sub.add_parser("oral-ingest", help="上传历史口播稿/参考文档并更新个人表达声纹档案")
    p_ingest_oral.add_argument("file", help="口播文稿或转写文本路径（.md / .txt）")
    p_ingest_oral.add_argument("--title", default="", help="样本标题（默认取文件名）")
    p_ingest_oral.add_argument(
        "--role",
        choices=["self", "reference"],
        default="self",
        help="self=本人原稿（提炼语言声纹与黄金句对），reference=外部参考稿（仅借鉴结构）",
    )

    # 2. oral-draft
    p_draft = sub.add_parser("oral-draft", help="给定主题，按你的个人风格与知识库生成专属口播稿")
    p_draft.add_argument("topic", help="本期口播主题")
    p_draft.add_argument("--minutes", type=float, default=2.5, help="目标口播时长（分钟，默认 2.5）")
    p_draft.add_argument("--cpm", type=int, default=0, help="每分钟口播字数（默认读取设置或 220 字/分）")

    # 3. oral-evolve
    p_evolve = sub.add_parser("oral-evolve", help="对比 AI 初稿与你录制前的修改定稿，自动进化风格规则")
    p_evolve.add_argument("draft_file", help="AI 生成的初稿文件路径")
    p_evolve.add_argument("final_file", help="你人工润色定稿后的文件路径")

    # 4. capture
    p_cap = sub.add_parser("capture", help="零摩擦捕获日常待办、选题灵感或个人原则")
    p_cap.add_argument("kind", choices=["todo", "idea-topic", "idea-life", "principle"])
    p_cap.add_argument("text", help="一句话记录内容")

    # 5. ingest-article
    p_art = sub.add_parser("ingest-article", help="外部文章四步深加工入库（打分/找漏洞/查事实/出洞察）")
    p_art.add_argument("file", help="文章文本或 Markdown 路径")
    p_art.add_argument("--title", default="", help="文章标题")
    p_art.add_argument("--url", default="", help="原始链接")

    # 6. lint
    sub.add_parser("lint", help="运行 Wiki 月度体检与注意力盲区镜像报告")

    # 7. nudge
    p_nudge = sub.add_parser("nudge", help="触发主动唤醒卡片（未读收藏带回 / 用自己的话劝自己）")
    p_nudge.add_argument("mode", choices=["unread", "principle"])

    # 8. trends
    p_trends = sub.add_parser("trends", help="抓取全网实时热榜（微博/抖音/B站/知乎/牛客/V2EX等）并按6大分类筛选各10条")
    p_trends.add_argument("--per-category", type=int, default=10, help="每个分类筛选条数（默认 10）")

    return parser


def main(argv: list[str] | None = None) -> int:
    args = build_parser().parse_args(argv)
    vault_root = Path(args.vault).resolve()

    if args.command in ("web", "serve"):
        run_web_server(vault_root=vault_root, host=args.host, port=args.port, open_browser=args.open)
        return 0

    settings = SettingsStore.default_for_vault(vault_root).load()
    worker_llm = LLMClient(LLMConfig.from_settings(settings, role="worker"))

    if args.command == "oral-ingest":
        src = Path(args.file)
        text = src.read_text(encoding="utf-8")
        title = args.title or src.stem
        profiler = OralVoiceProfiler(vault_root, llm=worker_llm)
        saved_path, metrics = profiler.ingest_sample(title=title, raw_text=text, source_role=args.role)
        print(f"[已归档样本] {saved_path.relative_to(vault_root)}")
        print(
            f"[声纹指标] 平均句长 {metrics.avg_clause_chars} 字 | 短句占比 {int(metrics.short_clause_ratio * 100)}% "
            f"| 高频连接词: {', '.join(metrics.top_connectors) or '无'}"
        )
        print("[已更新] craft/voice/my-oral-style.md" + (" & golden-pairs.md" if args.role == "self" else ""))
        return 0

    if args.command == "oral-draft":
        cpm = args.cpm if args.cpm > 0 else settings.speaking_cpm
        writer = OralScriptWriter(vault_root, llm=worker_llm)
        bundle = writer.generate_script(topic=args.topic, duration_minutes=args.minutes, chars_per_minute=cpm)
        print(f"[IM 100词预览卡] {bundle.outline_card}\n")
        print(f"[已生成多版本口播稿] {bundle.output_path.relative_to(vault_root)}")
        print(f"[自检结果] 约 {bundle.audit.estimated_seconds} 秒（{bundle.audit.char_count} 字）| 通过上口度检查: {bundle.audit.passed}")
        return 0

    if args.command == "oral-evolve":
        draft_txt = Path(args.draft_file).read_text(encoding="utf-8")
        final_txt = Path(args.final_file).read_text(encoding="utf-8")
        evolver = OralStyleEvolver(vault_root)
        res = evolver.evolve_from_diff(draft_txt, final_txt)
        print(f"[Diff 分析完成] 平均单句字数变化: {res.avg_clause_delta:+.1f} 字 | 更新观察项: {len(res.observations_updated)} 条")
        for item in res.newly_validated:
            print(f"[自动晋升 Validated] {item.description}")
        return 0

    if args.command == "capture":
        wiki = WikiEngine(vault_root, llm=worker_llm)
        saved = wiki.capture_fragment(args.kind, args.text, actor="human")
        print(f"[已记录] {saved.relative_to(vault_root)}")
        return 0

    if args.command == "ingest-article":
        src = Path(args.file)
        wiki = WikiEngine(vault_root, llm=worker_llm)
        saved = wiki.ingest_article(
            title=args.title or src.stem,
            raw_content=src.read_text(encoding="utf-8"),
            source_url=args.url,
        )
        print(f"[四步提炼已入库] {saved.relative_to(vault_root)}")
        return 0

    if args.command == "lint":
        wiki = WikiEngine(vault_root, llm=worker_llm)
        report = wiki.lint_vault()
        print(report.markdown_summary)
        return 0

    if args.command == "nudge":
        runtime = PersonalSuperAgentRuntime(vault_root, proactive_mode=settings.proactive_mode, llm=worker_llm)
        notice = runtime.build_daily_unread_nudge() if args.mode == "unread" else runtime.build_self_persuasion_nudge()
        print(notice.message if notice else "当前暂无待推送内容。")
        return 0

    if args.command == "trends":
        payload = fetch_and_categorize_trends(per_category=max(1, args.per_category))
        saved = save_trends_digest(vault_root, payload)
        print(f"[今日热榜已落盘] {saved.relative_to(vault_root)}（去重共 {payload['total_raw']} 条）")
        for cat in payload["categories"]:
            print(f"  - {cat['name']}: {cat['count']} 条")
        return 0

    return 1


if __name__ == "__main__":
    sys.exit(main())
