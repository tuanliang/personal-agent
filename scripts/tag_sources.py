#!/usr/bin/env python3
"""自动分析 vault/sources/ 下所有文稿主题，写入统一的中文主题标签（themes + tags）。

只更新 Markdown frontmatter 中的 themes / tags 字段，绝不修改原始正文一个字。

用法：
    python3 scripts/tag_sources.py           # 分析并写入全部文稿的 themes 标签
    python3 scripts/tag_sources.py --dry-run # 仅预览分布，不写文件
"""

from __future__ import annotations

import argparse
import re
from collections import Counter
from pathlib import Path

from personal_agent.frontmatter import dump_markdown_document, parse_markdown_document

SOURCES_ROOT = Path("vault/sources")

# 统一主题标签词典：(标签名, 高权重标题/来源词, 正文/关键词词)
THEME_RULES: list[tuple[str, tuple[str, ...], tuple[str, ...]]] = [
    (
        "工作与职场",
        (
            "职场", "大厂", "打工人", "牛马", "工作", "老板", "离职", "裁员", "简历", "找工作",
            "KPI", "35岁", "沟通", "人带人", "权力游戏", "拉磨", "战报", "留痕", "受气包",
            "谈钱", "复利", "公司茶水间", "职业离想", "局内人聊聊", "孤岛浪花", "加量不加价",
        ),
        (
            "老板", "同事", "职场", "公司", "大厂", "绩效", "晋升", "加班", "裁员", "辞职",
            "面试", "岗位", "组织", "上班", "打工", "领导", "下班", "跳槽",
        ),
    ),
    (
        "情绪与反内耗",
        (
            "内耗", "焦虑", "迷茫", "放过自己", "抑郁", "压力", "情绪", "痛苦", "挫折", "自救",
            "低谷", "疲惫", "累", "混乱", "秩序感", "边界", "讨好", "受气包", "不公平", "嫉妒",
            "山河四省", "窒息",
        ),
        (
            "内耗", "焦虑", "迷茫", "崩溃", "情绪", "痛苦", "抑郁", "压力", "委屈", "疲惫",
            "自责", "发脾气", "恐惧", "挣扎", "难受", "脆弱", "治愈",
        ),
    ),
    (
        "个人成长",
        (
            "成长", "选择", "二十多岁", "27岁", "30岁", "大学", "自我", "复利", "习惯", "独立",
            "成为自己", "白日梦想家", "阅读", "判断力", "底气", "剧本", "经历", "大结果",
            "高考", "学习", "天赋", "自我进化论", "年终总结",
        ),
        (
            "成长", "选择", "决策", "习惯", "自律", "能力", "思考", "读书", "学习", "经验",
            "目标", "改变", "人生", "方向", "坚持", "试错",
        ),
    ),
    (
        "生活感悟",
        (
            "活在当下", "时间", "生命", "死亡", "向死", "意义", "无常", "审美", "相由心生",
            "冬天", "旅行", "独处", "活过", "真正活过", "生活", "轻刀快马", "你超棒的",
            "斯多葛", "记录", "秩序", "慢下来",
        ),
        (
            "生活", "生命", "时间", "当下", "死亡", "哲学", "存在", "独处", "幸福", "日常",
            "体验", "感受", "世界", "冬天", "旅行", "阳光", "风景",
        ),
    ),
    (
        "AI与时代",
        (
            "AI", "人工智能", "算法", "效率", "技术", "Token", "信息社会化", "活人感", "塑料感",
            "工具", "西福高速", "预测机",
        ),
        (
            "AI", "人工智能", "大模型", "算法", "工具", "技术", "互联网", "信息环境", "流量",
            "效率", "取代", "自动化", "内容",
        ),
    ),
    (
        "亲密关系与社交",
        (
            "爱情", "感情", "分手", "断崖", "吸引力", "占有欲", "吵架", "矛盾", "解决问题",
            "朋友", "社交", "家人", "谢谢敏感", "别人过得好", "不高兴",
        ),
        (
            "爱情", "感情", "伴侣", "分手", "恋爱", "婚姻", "朋友", "社交", "人际关系",
            "冲突", "吵架", "父母", "亲密关系", "陪伴", "沟通",
        ),
    ),
    (
        "赚钱与财富",
        (
            "谈钱", "赚钱", "金钱", "财富", "资本", "收入", "阶级", "年薪", "商业", "发财",
            "不上班", "值不值", "给女孩的商业第一课",
        ),
        (
            "赚钱", "金钱", "财富", "收入", "薪资", "资本", "商业", "客户", "买房", "房租",
            "阶级", "投资", "花钱", "消费",
        ),
    ),
    (
        "人物与深度对谈",
        (
            "鲁豫", "岩中花述", "对话", "蒋方舟", "李翊云", "劳东燕", "黎紫书", "张诺",
            "蔡皋", "蒙曼", "庆山", "刘索拉", "女孩", "女性",
        ),
        (
            "女性", "写作", "文学", "作家", "艺术", "创作", "母亲", "采访", "对谈",
        ),
    ),
]


def classify_document(title: str, source: str, raw_tags: list[str], body: str) -> list[str]:
    header_text = f"{title} {source} {' '.join(raw_tags)}".lower()
    # Extract Keywords line if present (Feishu Minutes puts high-signal keywords near top)
    kw_match = re.search(r"Keywords:\s*\n([^\n]+)", body)
    kw_text = kw_match.group(1).lower() if kw_match else ""
    sample_body = body[:4500].lower()

    scores: list[tuple[int, str]] = []
    for theme, strong_words, body_words in THEME_RULES:
        score = 0
        for w in strong_words:
            wl = w.lower()
            if wl in header_text:
                score += 6
            if kw_text and wl in kw_text:
                score += 4
        for w in body_words:
            wl = w.lower()
            hits = sample_body.count(wl)
            if hits > 0:
                score += min(hits, 4)
        if score >= 5:
            scores.append((score, theme))

    scores.sort(key=lambda item: item[0], reverse=True)
    picked = [theme for _, theme in scores[:3]]
    if not picked:
        picked = ["个人成长", "生活感悟"]
    return picked


def main() -> None:
    ap = argparse.ArgumentParser(description="批量分析并给 vault/sources/ 文稿打主题标签")
    ap.add_argument("--dry-run", action="store_true", help="仅统计预览，不写回文件")
    args = ap.parse_args()

    md_files = sorted(SOURCES_ROOT.rglob("*.md"))
    theme_counter: Counter[str] = Counter()
    updated = 0

    for path in md_files:
        raw = path.read_text(encoding="utf-8")
        meta, body = parse_markdown_document(raw)
        title = str(meta.get("title") or path.parent.name if path.stem == "00-full-transcript" else meta.get("title") or path.stem)
        source = str(meta.get("source") or meta.get("author") or "")
        existing_tags = meta.get("tags") if isinstance(meta.get("tags"), list) else []
        existing_tags_str = [str(t) for t in existing_tags]

        themes = classify_document(title, source, existing_tags_str, body)
        for th in themes:
            theme_counter[th] += 1

        if not args.dry_run:
            meta["themes"] = themes
            # Put canonical theme tags at the front of tags while keeping existing tags
            merged_tags: list[str] = []
            for t in themes + existing_tags_str:
                if t and t not in merged_tags:
                    merged_tags.append(t)
            meta["tags"] = merged_tags
            path.write_text(dump_markdown_document(meta, body), encoding="utf-8")
            updated += 1

    print(f"共扫描 {len(md_files)} 篇素材文稿（更新 {updated} 篇）：")
    for theme, cnt in theme_counter.most_common():
        print(f"  - {theme}: {cnt} 篇")


if __name__ == "__main__":
    main()
