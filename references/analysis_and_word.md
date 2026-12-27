# 逐字稿校对、分镜拆解、语音风格与 Word 生成规范

## 目录
- [1. 硬字幕校对与零丢字合并](#1-硬字幕校对与零丢字合并)
- [2. 动画分镜拆解与强制看图核对](#2-动画分镜拆解与强制看图核对)
- [3. 语音风格拆解的四层证据](#3-语音风格拆解的四层证据)
- [4. 目录自动归集与 Word 交付规范](#4-目录自动归集与-word-交付规范)
- [5. spec.json 完整字段模板](#5-specjson-完整字段模板)

## 1. 硬字幕校对与零丢字合并

### 1.1 抽取硬字幕校对条
视频创作者通常把准确字幕烧录在画面底部（机器 ASR 常把专名、同音字识别错）。用本地 OpenCV 裁剪字幕区域拼图，用视觉模型读图校对，既绕过 `video-ocr` 10 分钟限制，又省费用：

1. **抽样疑点**：先用脚本读 `subtitles_clean.json`，挑出含英文词/数字/专有名词、语义不通顺或听感异常的片段 `start_time`；再叠加一些自然句中点。例如：
   ```powershell
   python "<本skill目录>/scripts/prep_analysis.py" subs `
     --video "<视频mp4>" --work-dir "<wdir>" `
     --times "38.7,42.0,60.6,83.5,96.4,108.2,240.0,261.1" `
     --crop "0.18,0.915,0.82,0.972" --max-per-image 12
   ```
   `--crop` 是底部字幕框比例 `x1,y1,x2,y2`。先用 1–2 帧全图确认该博主的字幕位置（竖屏字幕可能在 `y=0.75–0.85`，横屏视频常在 `y=0.91–0.97`），框不准就调 `--crop` 重抽，不要拿裁掉一半字的图硬猜。
2. **批量 Read 生成的 `subs_check/check_XX.jpg`**，对照画面上的硬字幕与原 ASR 文本列出修正清单。常见错法：
   - 英文工具/模型名：`Git 和 GitHub`、`Suno`、`MCP`、`Image 2`、`Blender`、`agent.md`、`Seed Audio`、`API`、`Computer Use`、`lark-cli`、`Gemini`。
   - 网络梗/谐音词：`列文虎克`、`震惊瘫坐`、`闹麻了`、`咔咔就是干`、`噔噔噔噔`。
   - 口误原貌与画面花字：博主口误时画面角标常自行标注「（口误）」，逐字稿保留真实口播，必要时在旁注里说明角标信息，不偷偷改原话。

### 1.2 写 `fixes.json` 并运行 merge
格式示例（存为 `<wdir>/fixes.json`）：
```json
{
  "by_time": {
    "38.68": "帮我把这个口播视频剪成成片",
    "41.96": "Git 和 GitHub 零基础终极教程"
  },
  "by_substr": [
    {"contains": "唯一能在全片定位到某一句的子串", "text": "修正后的完整该段文本"}
  ],
  "sep_override": {
    "130.44": "",
    "937.80": ""
  },
  "pronoun_rules": [["给他", "给它"], ["他的", "它的"]],
  "prefix_by_time": {
    "699.72": "【作品内合成语音】"
  },
  "gap_notes": {
    "329": "城市夜景展示，配乐推进",
    "514": "场景漫游展示，无口播"
  },
  "gap_threshold": 5.0,
  "max_line_dur": 15.5,
  "max_line_chars": 66
}
```
- `by_time` 的键是 `start_time` 四舍五入到 2 位小数（脚本内部用 `round(t,2)` 匹配，建议先在 `subtitles_clean.json` 里打印精确 `start_time` 再填）。
- 被拆碎的词/句：如上一段尾是“第一个案”、下一段头是“例是”，或“它代”+“码”，在 `sep_override` 中把**下一段的 `start_time`** 设为 `""`（不加逗号直接连）。若两段都是英文单词碎片（如 `"Computer "` + `"Use"`），脚本会自动补一个空格避免粘成 `ComputerUse`。`sep_override` 也可直接写 `" "` 显式指定空格。
- `pronoun_rules` 只在主体是非人对象（如 AI 模型、机器）时使用；访谈真人、情侣或职场人物千万别全局替换“他/她”。
- `prefix_by_time` 用来给非博主本人的声音（列车广播、AI 配音演示等）加前缀标注。
- `gap_notes` 键为无口播间隙起点的整数秒（`int(last_end)`），描述看 `sheets` 总览或补抽该区间画面后填写，没填的用默认文案“无口播停顿，画面与配乐推进”。

运行合并：
```powershell
python "<本skill目录>/scripts/prep_analysis.py" merge --work-dir "<wdir>" --fixes "<wdir>/fixes.json"
```
- 脚本会自动在相邻口播间隔 ≥ `gap_threshold`（默认 5 秒）处插入灰字说明行 `【MM:SS–MM:SS 无口播：...】`，并按约 15.5 秒或 66 字合并碎段、清理重复标点。
- **字符守恒校验**：对比源 ASR 字符数与合并后正文（不含说明行）的汉字/字母数字数，比值超出 0.90–1.12 直接报错中止，防止规则写错导致大段丢字。同时检查打印的 `applied_fixes` 数量是否等于你预期的修正条数（若少很多，多半是 `by_time` 时间戳没对上或 `by_substr` 匹配到 0 段，看 WARN 输出修正）。
- 产出 `transcript_timeline.json` 和 `transcript_stats.json`（含清洗后高频口语词计数，供 Word 自动词频表使用）。

## 2. 动画分镜拆解与强制看图核对

### 2.1 先看总览 contact sheets 定主题
```powershell
python "<本skill目录>/scripts/prep_analysis.py" sheets `
  --video "<视频mp4>" --work-dir "<wdir>" --step 6.0 --cols 3 --rows 4
```
- 默认每 6 秒抽一帧，拼成 3×4 网格图存到 `<wdir>/sheets/sheet_XX.jpg`，每格顶部有精确时间码。
- **逐张 Read 所有总览图**，结合 `transcript_timeline.json` 梳理叙事结构（开场钩子→背书→卖点→各案例→优缺点→互动收尾），归纳 15–30 组有代表性的分镜主题（短片 10–20 组即可，长片 20–30 组）。每组选 **3 个时间点**（单位秒，数字），要求这 3 帧能体现该组的画面变化（如“标题卡→操作界面→成果对比”），不要把 3 个点挤在同一秒级的静止画面上。

### 2.2 强制两步法：先出三联图，逐张看图再写最终描述
**绝对不要**只凭总览缩略图或记忆就写三联图的精确画面描述（小字、角标位置、按钮文字、前景遮挡物很容易看错！）。必须执行：

第 1 步：先写好 `spec.json` 的主体框架和 `story_sections`（每组的 `num`、`times`、`title` 可先写，`caption/desc/value` 先填草稿），运行：
```powershell
python "<本skill目录>/scripts/build_report_docx.py" --spec "<wdir>/spec.json" --strips-only --regenerate-strips
```
脚本会从原片按 `times` 精确抽出高清帧，拼成带深紫顶栏（荧光绿方块 + MM:SS 时间码）的三联图，输出到 `<wdir>/strips/strip_01.jpg` …（宽 16:9 等比缩放，嵌入 Word 宽 16cm）。脚本界面上显示的时间码**永远由 `times` 数字生成**，不会出现“文字写 12:42 图里却是 12:36”的错位——所以正文时间点区间 `time_label` 也建议让脚本自动生成（不传 `time_label` 字段即可）。

第 2 步：**逐张 `Read` 所有生成的 `strip_XX.jpg`**，核对草稿 `caption/desc/value` 是否真实准确：
- 左上角/左下角的年份或标签小字位置对不对？大字文案逐字念对不对？
- 这一帧到底是纯真人出镜、圆头像小窗、UI 录屏还是 AI 生成画面？切换发生在选点之前还是之后？
- 如发现某组 3 帧没体现变化、某一帧落在了真人纯口播而你想展示旁边 3 秒前的特效卡，改 `spec.json` 里该组的 `times` 并对该组设 `"regenerate": true`（或重跑时加 `--regenerate-strips`），重出该图再次核对。

确认全部描述与图片一致后，才能进入第 4 步生成正式 Word。

## 3. 语音风格拆解的四层证据

写第 3 章「语音风格拆解」时，把四类证据分开陈述，不把估算混成精确测量：
1. **多模态听音报告**（来自 `download_and_asr.md` 第 5 节）：音色（清亮/沙哑/磁性/尖细）、共鸣位置（胸腔/鼻腔/头腔）、口音（如粤语腔普通话）、语调走向与句尾习惯、重音落点、分段 BGM 风格切换、打字/叮/冲击等 UI 音效、作品内合成语音。抽样听音没覆盖到的口头拟声词（如“噔噔噔噔”）从全片逐字稿检索补上。
2. **语速密度与停顿实测**（来自 `density_stats.json` + `top_gaps.json`）：在 spec 的 `voice_sections` 中用 `{"type":"auto_density_table"}` 和 `{"type":"auto_gaps_table","min_gap":7.0,"top_n":8}` 自动生成表格（表里的数字来自时间戳程序统计，口径统一）。文字分析点出：平均每分钟语速单位数、哪几分钟最密（几乎无 ≥0.5s 停顿）、哪几段留白最长（此时配画面展示与配乐）。**不要直接抄听音模型估算的“每分钟字数”当精确值**，可作主观听感形容并注明“听感约”。
3. **全片响度与静音实测**（来自 `audio_metrics.json`）：写明综合响度多少 LUFS（如 -16.6 LUFS 属于短视频常见偏响但不过载区间）、响度范围 LRA（数值小如 4–6 LU 说明人声压得很稳）、True Peak（是否接近 0 dBFS 削波）、低于 -38dB 超过 0.6 秒的静音段有几次——据此判断 BGM 是否全程铺底、段落间是否留干净气口。
4. **口头禅与高频词统计**（来自 `transcript_stats.json` 的 `filler_freq`）：用 `{"type":"auto_freq_table","top_n":10,"notes":{"这个":"...","其实":"..."}}` 自动出表；结合具体原句例子分析语气词（啊、呢、吧）、承接词（那、其实）、收束信号（好、下一个）如何营造“聊天感”和“测评可信度”。

## 4. 目录自动归集与 Word 交付规范

### 4.1 自动归集规则（已实现于脚本）
- 目标根目录 `root_dir`：用户指定（例如 `C:\Users\<用户>\Desktop\秋芝2046`）。
- **视频子文件夹**：优先选根目录下名字含「视频」的现有子文件夹；没有则选其中包含 `.mp4` 最多的现有子文件夹；都没有才新建 `视频`。
- **逐字稿/Word 子文件夹**：优先选名字含「逐字稿」的现有子文件夹（其次「文案」「报告」）；没有则选含 `.docx` 最多的现有子文件夹；都没有才新建 `逐字稿`。
- **命名风格对齐现有文件夹**：先用 `Get-ChildItem "<root_dir>" -Recurse -File | Select-Object -First 20 FullName` 只读看看目标文件夹里已有文件怎么命名。本 Skill 支持：
  - 视频：`<视频子目录>/<作者>_<slug><file_tag>.mp4`
  - 文档：`<逐字稿子目录>/<作者>_<docx_slug><docx_suffix><file_tag>.docx`
  - 例如秋芝2046 文件夹若采用 `秋芝2046_GPT-6.3 Astra到底有多离谱-豆包生成.mp4` 和 `秋芝2046_GPT-6.3 Astra逐字稿与声画拆解-豆包生成.docx` 这种命名，可在 spec 中设 `"slug": "GPT-6.3 Astra到底有多离谱"`, `"docx_slug": "GPT-6.3 Astra"`, `"file_tag": "-豆包生成"` 即可完全贴合现有风格（`file_tag` 默认空字符串，`docx_suffix` 默认 `"逐字稿与声画拆解"`，`docx_slug` 默认等于 `slug`）。
- **防覆盖保护**：目标视频已存在且大小不同、或目标 Word 已存在时，默认不直接覆盖（视频自动加 `_1` 后缀另存；Word 直接报 `FileExistsError` 提示当前文件正被打开或已存在）。只有用户明确要更新同一文档时才在 spec 设 `"overwrite_existing": true`，并先确认该 docx 没被 Office 锁定。若报错因文件占用，提醒用户关闭文档或换 `slug` 另存新版本。

### 4.2 Word 排版与交付硬规则
- 本 Skill 的 `build_report_docx.py` 已按规范内置好排版，不要改动成花哨模板：
  - A4，四边 2.5cm；封面 + 动态 TOC（`updateFields=true`）+ 正文三个 Section，封面目录无页码，正文页码从 1 起。
  - 标题黑体纯黑、去主题蓝与边框；正文宋体 12pt、1.5 倍行距、首行缩进 2 字符；显式设置 `w:eastAsia`。
  - 表格表头浅灰 `F2F2F2`、`tblHeader` 跨页重复、`cantSplit`、单元格首行缩进清零、固定列宽。
  - 每组分镜（H3 + 时间点标签 + 16cm 三联图 + 图注 + 画面与动效 + 表达作用与复用）用 `keep_with_next`/`keep_together` 串联，避免标题或图片跨页撕裂。
  - 逐字稿采用 `MM:SS<TAB>正文` 悬挂缩进（左缩进 1.6cm、首行 -1.6cm），无口播说明行用灰色楷体方括号。
- **流程约束（对齐 `word` skill）**：
  1. 若宿主有 `word` skill 且要求使用，先读其 `SKILL.md` 确认当前环境约束；本 Skill 的 python-docx 路径与本地 `.docx` 交付兼容。
  2. 脚本写 Word 前已自动在 `work_dir/outline.md` 落盘大纲。
  3. 脚本运行成功拿到 `docx_path` 后，**立即**调用 `present_files` 交付（`name` 必须带 `.docx` 后缀，例如 `"秋芝2046_GPT-6.3 Astra逐字稿与声画拆解.docx"`；`source` 用脚本返回的真实 `docx_path`；多环境宿主若脚本输出所在环境非默认 env，带上对应 `env_id`）。
  4. `present_files` 成功后，**不要再写回读、LibreOffice 渲染、转 PDF 截图或 win32com 检查脚本去折腾刚生成的 docx**（容易破坏已打开文件或卡死 Office）。直接向用户用中文概括：视频存到了哪个子文件夹、Word 存到了哪个子文件夹、多少组分镜、逐字稿校对了多少处、文件大小即可。
  5. 若 `root_dir` 不在项目主目录下（如桌面），`present_files` 依然用该绝对路径交付；如需要可在主项目目录另存一份副本，但用户指定归集目录的那份为主交付物，不要重复 `present_files` 两次同一文件。
  6. 若文档含听音模型生成的文字报告而非新媒体文件，无需给报告发 `<RichMediaCard>`；本 Skill 交付的最终产物是 Word（走 `present_files`），如用户也想直接看视频文件可用 `<RichMediaCard>` 引用本地视频绝对路径（遵循当前宿主规则，视频与图片分开发卡）。

## 5. spec.json 完整字段模板

`spec.json` 用 Python `json.dump(..., ensure_ascii=False)` 写为 **UTF-8 无 BOM** 文件。字段说明（必填项标 `*`）：

- `root_dir` *：目标根目录绝对路径（如 `C:\Users\DELL\Desktop\秋芝2046`）。
- `video_source` *：已下载并校验好的本地 mp4 路径（脚本会复制归集到检测出的视频子目录，不移动原临时文件）。
- `author` *：作者昵称（如 `"秋芝2046"`）。
- `slug` *：用于视频文件名的短主题（如 `"GPT-6.3 Astra到底有多离谱"`，脚本自动去非法字符并截断 40 字）。
- `docx_slug`：用于 Word 文件名的短主题（默认等于 `slug`；若想让 Word 名比视频名稍短可单独指定）。
- `file_tag`：可选文件名尾标（默认 `""`；例如已有文件统一带 `-豆包生成` 后缀时设为 `"-豆包生成"`，会同时追加到视频与 Word 扩展名前）。
- `work_dir` *：临时工作目录绝对路径（存 `outline.md`、`strips/`、读取 `subtitles_clean.json` / `transcript_timeline.json` 等）。
- `title_main` *：封面主标题（如 `"GPT-6.3 Astra 到底有多离谱？"`）。
- `title_sub`：封面副标题，默认 `"逐字稿与声画拆解"`。
- `subtitle_line`：封面标题下一行楷体简介（不填则按作者、时长、分镜数自动生成）。
- `kicker`：封面最顶部小标签（默认 `01 / <author> / 作品声画拆解`）。
- `video_title_full`：原视频完整标题（默认用 `video_meta.json` 里的 `desc` 填入）。
- `source_line` / `source_url`：来源 URL 说明（默认用 canonical 链接）。
- `cover_rows`：可选，自定义封面信息表二维数组 `[[项目, 说明], ...]`（不填自动生成 6 行，含真实本地视频/文档路径、原片技术规格与响度）。
- `takeaway` *：核心结论段落文字（一句话点透这个作品最值得拆解的方法论）。
- `how_to_read`：字符串数组，封面底部「怎么读这份文档」的 3–4 条指引。
- `overview_paras`：`[["加粗引导句", "正文展开"], ...]`，1.1 节整体叙事结构与声画分工方法论。
- `chapter_rows`：章节定位表行 `[["00:00–02:09", "段落任务", "画面与声画看点", "分镜 01–05"], ...]`；配 `chapter_intro`（表前导语）。
- `visual_rules`：`[["1. 配色与视觉锤。", "正文"], ...]`；配 `visual_heading`（默认 `1.3 视觉系统与标志性组件`）。
- `story_intro`：第 2 章导语。
- `story_sections` *：按主题小节组织的数组：
  ```json
  [
    {
      "heading": "2.1 开场包装与核心案例（分镜 01–03）",
      "groups": [
        {
          "num": 1,
          "title": "分镜 01｜概括这组三帧的一句话标题",
          "times": [6, 18, 24],
          "caption": "图注短句（不含句号也可）",
          "desc": "画面与动效：逐帧精确描述 00:06…；00:18…；00:24…（必须先核对三联图再定稿）",
          "value": "表达作用与复用：这组设计为什么有效、其他创作者可以怎么借鉴。"
        }
      ]
    }
  ]
  ```
  `num` 可省略，脚本按顺序编号；建议全片连续递增（01..N）以便章节表引用「分镜 XX」。
- `voice_sections` *：语音风格小节数组，每项 `{"heading": "3.1 ...", "blocks": [...]}`；`blocks` 元素支持：
  - `{"type": "paras", "items": [["引导句", "正文"], ...]}`
  - `{"type": "text", "text": "普通正文段"}`
  - `{"type": "note", "text": "楷体灰字补充说明段"}`
  - `{"type": "table", "headers": [...], "rows": [[...]], "widths": [列宽cm之和约16]}`（正文宽度 16cm，各列宽之和请保持约 16）
  - `{"type": "auto_density_table", "sample_indices": [0,1,2,3,4,5,8,9,10,14,15,16]}`（`sample_indices` 可省略）
  - `{"type": "auto_gaps_table", "min_gap": 7.0, "top_n": 8}`
  - `{"type": "auto_freq_table", "top_n": 10, "notes": {"这个": "指示/填充词"}}`
- `gap_notes`：供 `auto_gaps_table` 使用的画面任务描述字典（键为间隙开始整数秒字符串）。
- `transcript_intro`：第 4 章开头整理原则说明段落字符串数组（说明 ASR 底稿段数、硬字幕校对处数、保留口语与口误原则、无口播标注规则——用 `transcript_stats.json` 里的真实数字写，别编数）。
- `transcript_sections`：`[{"min_start": 0.0, "heading": "4.1 开场与卖点（00:00–02:09）"}, ...]`，`min_start` 为数值秒，脚本自动按时间线把标题插到对应位置。
- `ch1_title` / `ch2_title` / `ch3_title` / `ch4_title`：可选自定义章标题（默认分别为 `1 作品概览与全片结构`、`2 动画分镜拆解（N 组原片截帧）`、`3 语音风格拆解`、`4 全片逐字稿（硬字幕校对版）`）。
- `docx_suffix`：默认 `"逐字稿与声画拆解"`。
- `overwrite_existing`：默认 `false`；仅在确认要覆盖同名旧文档时设 `true`。
