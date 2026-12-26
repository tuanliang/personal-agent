"""Live Chinese hot-search & trending news radar across Weibo, Douyin, Bilibili, Zhihu, Nowcoder, V2EX, etc."""

from __future__ import annotations

import concurrent.futures
import json
import urllib.request
from dataclasses import asdict, dataclass
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from .frontmatter import dump_markdown_document

# 13 verified free, zero-API-key JSON sources (NewsNow + 60s API)
TREND_SOURCES: tuple[tuple[str, str, str, tuple[str, ...]], ...] = (
    ("weibo", "微博热搜", "https://newsnow.busiyi.world/api/s?id=weibo", ("生活", "感悟")),
    ("douyin", "抖音热榜", "https://newsnow.busiyi.world/api/s?id=douyin", ("生活", "感悟")),
    ("bilibili", "B站热搜", "https://newsnow.busiyi.world/api/s?id=bilibili-hot-search", ("生活", "成长")),
    ("zhihu", "知乎热榜", "https://newsnow.busiyi.world/api/s?id=zhihu", ("感悟", "成长", "工作")),
    ("nowcoder", "牛客热榜", "https://newsnow.busiyi.world/api/s?id=nowcoder", ("校招", "工作")),
    ("v2ex", "V2EX", "https://newsnow.busiyi.world/api/s?id=v2ex-share", ("AI", "工作")),
    ("juejin", "稀土掘金", "https://newsnow.busiyi.world/api/s?id=juejin", ("AI", "工作", "成长")),
    ("ithome", "IT之家", "https://newsnow.busiyi.world/api/s?id=ithome", ("AI",)),
    ("sspai", "少数派", "https://newsnow.busiyi.world/api/s?id=sspai", ("生活", "成长")),
    ("thepaper", "澎湃新闻", "https://newsnow.busiyi.world/api/s?id=thepaper", ("生活", "感悟")),
    ("toutiao", "今日头条", "https://newsnow.busiyi.world/api/s?id=toutiao", ("生活",)),
    ("ai_news", "60s AI资讯", "https://60s.viki.moe/v3/ai-news", ("AI",)),
    ("daily_60s", "60秒读世界", "https://60s.viki.moe/v3/60s", ("生活",)),
)

# 6 user-requested categories with weighted keyword signals + mapped vault theme tag
CATEGORY_CONFIG: list[tuple[str, str, tuple[str, ...]]] = [
    (
        "AI",
        "AI与时代",
        (
            "ai", "人工智能", "大模型", "agent", "llm", "gpt", "claude", "gemini", "deepseek",
            "豆包", "kimi", "千问", "通义", "智算", "算力", "芯片", "机器人", "具身智能",
            "自动驾驶", "anthropic", "openai", "模型", "开源", "prompt", "vibe", "算法", "codex",
        ),
    ),
    (
        "校招",
        "工作与职场",
        (
            "校招", "秋招", "春招", "应届", "实习", "简历", "面试", "offer", "牛客", "985",
            "211", "大专", "研究生", "硕士", "博士", "毕业", "考研", "考公", "入职", "新人",
            "大学", "学生", "校园", "刷题", "八股",
        ),
    ),
    (
        "工作",
        "工作与职场",
        (
            "工作", "职场", "大厂", "程序员", "开发", "前端", "后端", "工程师", "上班", "下班",
            "加班", "裁员", "离职", "跳槽", "公司", "员工", "老板", "同事", "薪资", "工资",
            "年薪", "打工", "绩效", "内卷", "35岁", "副业", "创业", "项目", "架构", "代码",
            "spacex", "华为", "字节", "腾讯", "阿里", "小米",
        ),
    ),
    (
        "成长",
        "个人成长",
        (
            "成长", "学习", "阅读", "深读", "读书", "教程", "指南", "经验", "复盘", "总结",
            "年度", "效率", "工具", "技能", "能力", "思考", "认知", "思维", "方法", "坚持",
            "自律", "习惯", "提升", "转型", "选择", "决策", "规划", "英语", "写作",
        ),
    ),
    (
        "感悟",
        "生活感悟",
        (
            "感悟", "人生", "意义", "焦虑", "迷茫", "内耗", "情绪", "心理", "治愈", "痛苦",
            "轻生", "病痛", "孤独", "独处", "爱情", "婚姻", "家庭", "父母", "朋友", "人际",
            "价值", "批评", "社会", "时代", "真假", "自由", "幸福", "压力", "边界", "尊重",
        ),
    ),
    (
        "生活",
        "生活感悟",
        (
            "生活", "日常", "就医", "医院", "健康", "睡眠", "饮食", "美食", "咖啡", "做饭",
            "旅行", "冬天", "雪", "天气", "手机", "iphone", "宜家", "租房", "买房", "电影",
            "动漫", "游戏", "运动", "跑步", "骑行", "消费", "理财", "省钱", "城市", "地铁",
        ),
    ),
]

CATEGORY_TO_THEME: dict[str, str] = {cat: theme for cat, theme, _ in CATEGORY_CONFIG}


@dataclass(frozen=True)
class TrendItem:
    title: str
    url: str
    source_id: str
    source_name: str
    category: str
    score: int


def _fetch_one_source(source_id: str, source_name: str, url: str) -> list[dict[str, str]]:
    req = urllib.request.Request(
        url,
        headers={
            "User-Agent": (
                "Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) "
                "AppleWebKit/537.36 (KHTML, like Gecko) Chrome/126.0 Safari/537.36"
            )
        },
    )
    try:
        with urllib.request.urlopen(req, timeout=10) as resp:
            raw = resp.read().decode("utf-8", errors="ignore")
            data = json.loads(raw)
    except Exception:
        return []

    rows: list[dict[str, str]] = []
    # NewsNow shape: {"items": [{"title": ..., "url": ...}]}
    if isinstance(data, dict) and isinstance(data.get("items"), list):
        for entry in data["items"]:
            if isinstance(entry, dict) and entry.get("title"):
                rows.append(
                    {
                        "title": str(entry["title"]).strip(),
                        "url": str(entry.get("url") or entry.get("mobileUrl") or "").strip(),
                        "source_id": source_id,
                        "source_name": source_name,
                    }
                )
        return rows

    # 60s v3 shape: {"news": [...]} or {"data": {"news": [...]}} or top-level list
    news_list: Any = None
    if isinstance(data, list):
        news_list = data
    elif isinstance(data, dict):
        if isinstance(data.get("news"), list):
            news_list = data["news"]
        elif isinstance(data.get("data"), dict) and isinstance(data["data"].get("news"), list):
            news_list = data["data"]["news"]
        elif isinstance(data.get("data"), list):
            news_list = data["data"]

    if isinstance(news_list, list):
        for entry in news_list:
            if isinstance(entry, str) and entry.strip():
                rows.append(
                    {
                        "title": entry.strip(),
                        "url": "",
                        "source_id": source_id,
                        "source_name": source_name,
                    }
                )
            elif isinstance(entry, dict):
                title = str(entry.get("title") or entry.get("name") or "").strip()
                if title:
                    rows.append(
                        {
                            "title": title,
                            "url": str(entry.get("link") or entry.get("url") or "").strip(),
                            "source_id": source_id,
                            "source_name": source_name,
                        }
                    )
    return rows


def fetch_and_categorize_trends(per_category: int = 10) -> dict[str, Any]:
    """Fetch all sources concurrently and select top `per_category` items per category."""
    source_affinities = {sid: aff for sid, _, _, aff in TREND_SOURCES}
    raw_items: list[dict[str, str]] = []
    source_stats: dict[str, int] = {}

    with concurrent.futures.ThreadPoolExecutor(max_workers=8) as pool:
        futs = {
            pool.submit(_fetch_one_source, sid, sname, url): (sid, sname)
            for sid, sname, url, _ in TREND_SOURCES
        }
        for fut in concurrent.futures.as_completed(futs):
            sid, sname = futs[fut]
            got = fut.result()
            source_stats[sname] = len(got)
            raw_items.extend(got)

    # Deduplicate by normalized title
    seen_titles: set[str] = set()
    unique_items: list[dict[str, str]] = []
    for item in raw_items:
        norm = item["title"].strip().lower()
        if len(norm) < 4 or norm in seen_titles:
            continue
        seen_titles.add(norm)
        unique_items.append(item)

    # Score each item against the 6 categories
    buckets: dict[str, list[TrendItem]] = {cat: [] for cat, _, _ in CATEGORY_CONFIG}
    for item in unique_items:
        title_lower = item["title"].lower()
        aff = source_affinities.get(item["source_id"], ())
        for cat, _, keywords in CATEGORY_CONFIG:
            kw_hits = sum(1 for kw in keywords if kw in title_lower)
            aff_bonus = 2 if cat in aff else 0
            # Require at least one keyword hit OR strong source affinity for specialized boards
            if kw_hits == 0 and aff_bonus == 0:
                continue
            score = kw_hits * 5 + aff_bonus
            buckets[cat].append(
                TrendItem(
                    title=item["title"],
                    url=item["url"],
                    source_id=item["source_id"],
                    source_name=item["source_name"],
                    category=cat,
                    score=score,
                )
            )

    categorized: dict[str, list[dict[str, Any]]] = {}
    used_across_cats: dict[str, int] = {}
    for cat, _, _ in CATEGORY_CONFIG:
        ranked = sorted(buckets[cat], key=lambda x: (-x.score, x.title))
        picked: list[dict[str, Any]] = []
        # Prefer keyword-matched items and avoid showing the exact same headline in >2 categories
        for entry in ranked:
            if used_across_cats.get(entry.title, 0) >= 2:
                continue
            picked.append(asdict(entry))
            used_across_cats[entry.title] = used_across_cats.get(entry.title, 0) + 1
            if len(picked) >= per_category:
                break
        categorized[cat] = picked

    now_iso = datetime.now(timezone.utc).strftime("%Y-%m-%d %H:%M UTC")
    return {
        "fetched_at": now_iso,
        "date": datetime.now(timezone.utc).strftime("%Y-%m-%d"),
        "total_raw": len(unique_items),
        "source_stats": source_stats,
        "categories": [
            {
                "name": cat,
                "theme_tag": theme,
                "count": len(categorized[cat]),
                "items": categorized[cat],
            }
            for cat, theme, _ in CATEGORY_CONFIG
        ],
    }


def save_trends_digest(vault_root: Path, payload: dict[str, Any]) -> Path:
    """Persist daily hot radar snapshot to vault/sources/trends/YYYYMMDD-daily-trends.md."""
    date_compact = str(payload.get("date") or datetime.now(timezone.utc).strftime("%Y-%m-%d")).replace("-", "")
    out_dir = vault_root / "sources" / "trends"
    out_dir.mkdir(parents=True, exist_ok=True)
    out_path = out_dir / f"{date_compact}-daily-trends.md"

    meta = {
        "type": "daily-trends",
        "title": f"全网热点与口播选题雷达（{payload.get('date', date_compact)}）",
        "fetched_at": payload.get("fetched_at", ""),
        "total_raw": payload.get("total_raw", 0),
        "themes": ["AI与时代", "工作与职场", "个人成长", "生活感悟"],
        "tags": ["每日热榜", "AI与时代", "工作与职场", "个人成长", "生活感悟"],
        "status": "unread",
    }

    lines = [
        f"# 全网热点与口播选题雷达（{payload.get('date', date_compact)}）",
        "",
        f"> 抓取时间：{payload.get('fetched_at', '')} ｜ 共聚合去重 **{payload.get('total_raw', 0)}** 条实时热点（微博 / 抖音 / B站 / 知乎 / 牛客 / V2EX / 掘金 / 少数派 / 澎湃 / 头条 / IT之家 / 60s）",
        "",
    ]
    for cat_block in payload.get("categories", []):
        cat_name = cat_block["name"]
        items = cat_block.get("items", [])
        lines.append(f"## {cat_name}（Top {len(items)}）")
        lines.append("")
        if not items:
            lines.append("- 今日暂无命中该分类的热榜条目。")
        else:
            for idx, it in enumerate(items, 1):
                title = it["title"]
                src = it["source_name"]
                url = it.get("url") or ""
                if url:
                    lines.append(f"{idx}. [{title}]({url}) · `{src}`")
                else:
                    lines.append(f"{idx}. {title} · `{src}`")
        lines.append("")

    out_path.write_text(dump_markdown_document(meta, "\n".join(lines)), encoding="utf-8")

    # Also save JSON cache under .runtime-state/ for instant Web UI loading
    cache_path = vault_root.resolve().parent / ".runtime-state" / "latest-trends.json"
    cache_path.parent.mkdir(parents=True, exist_ok=True)
    cache_path.write_text(json.dumps(payload, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    return out_path


def load_cached_trends(vault_root: Path) -> dict[str, Any] | None:
    cache_path = vault_root.resolve().parent / ".runtime-state" / "latest-trends.json"
    if not cache_path.exists():
        return None
    try:
        return json.loads(cache_path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError):
        return None
