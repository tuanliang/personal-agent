# 写作与个人口播子域规范（writing/AGENTS.md）

本规则遵循「规则跟数据走」原则，所有落在 `writing/` 下的口播逐字稿与多平台内容均按以下四步执行：

1. **先精读本地素材正文再动笔（Read Source Body First · 硬性红线）**：围绕给定主题检索 `ideas/topics.md`、`reflections/principles.md`、`craft/` 与 `sources/articles/`，**严禁只看文件名凭空硬写！必须真正读取 2~3 篇最相关本地逐字稿/参考文章的正文片段**，挑出至少 2 个有锋芒、不烂大街的真实洞察或细节，彻底内化成主人自己的第一人称口语体验（正文绝不报播客或文章名字，仅在 frontmatter `wiki_refs` 留档），禁止编造虚假人设经历。
2. **轻量大纲先行（<=100 词确认）**：在聊天渠道先给出「切入钩子 + 核心三段 + 预计字数/时长」，确认方向后再铺开全文。
3. **声纹对齐与反 AI 味自检（Voice & Read-Aloud Audit）**：
   - 严格加载 `../craft/voice/my-oral-style.md` 与 `../craft/voice/golden-pairs.md`。
   - 逐句朗读自检：单句原则上不超过 24~28 字，剔除书面长定语与一切黑名单 AI 套话。
   - 同一份文稿在 `writing/scripts/{slug}.md` 内同步生成：**自然原声逐字稿**、**提词器气口重音版**、**30 秒短视频浓缩钩子版**。
4. **定稿 Diff 反哺（Evolution）**：主人人工改顺口并定稿后，运行 `pagent oral-evolve <初稿> <定稿>`，按 `emerging -> established -> validated` 三级置信度沉淀真实改稿偏好。
