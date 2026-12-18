---
name: oral-script-writer
description: 提取个人口播/文章的内容风格与呼吸节奏，并在用户给出任意主题时产出符合本人声纹的口播逐字稿、提词器版与短视频钩子版。
---

# 个人风格口播生成与进化技能（Oral Script Writer）

当用户上传口播参考文档/逐字稿，或给出主题要求撰写口播内容时调用本技能。

## 场景 A：用户上传口播范文或历史逐字稿

1. 询问或判断该文档属于 `self`（用户本人原稿，提取语言指纹 + 真实立场）还是 `reference`（喜欢的外部对标稿，仅提取结构节奏，不抄口头禅）。
2. 执行 `pagent --vault <vault> oral-ingest <file> --role <self|reference>`（或按同等逻辑写入 `sources/oral-samples/` 只读存档，更新 `craft/voice/my-oral-style.md` 与 `craft/voice/golden-pairs.md`）。
3. 汇报提取到的平均气口句长、短句比例、高频自然连接词与开场钩子方式。

## 场景 B：用户给出主题要求写口播内容

1. **先查本人记忆库**：读取 `writing/AGENTS.md`，并在 `ideas/topics.md`、`reflections/principles.md`、`craft/`、`sources/` 中检索与主题相关的用户既有观点和经历。
2. **加载声纹与黄金句对**：读取 `craft/voice/my-oral-style.md` 与 `craft/voice/golden-pairs.md`。
3. **100 词以内大纲卡点**：若在即时聊天窗口交互，先简短汇报切入钩子与三段论点；确认后生成完整稿件至 `writing/scripts/{slug}.md`（或直接运行 `pagent --vault <vault> oral-draft "<主题>" --minutes <时长>`）。
4. **强制反 AI 味自检**：
   - 严禁出现 `my-oral-style.md` 黑名单中的词汇（如「总而言之」「赋能」「抓手」「底层逻辑」「不仅如此」「家人们」）。
   - 单句控制在自然换气长度（12~24 字为主，不超 28 字），同步输出「自然逐字稿」「提词器气口重音版」「30 秒短视频钩子版」。

## 场景 C：用户修改定稿后反哺进化

运行 `pagent --vault <vault> oral-evolve <初稿路径> <定稿路径>`，按 `emerging -> established -> validated` 三级晋升自动将高频改稿习惯固化进 `my-oral-style.md`。
