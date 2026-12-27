---
name: douyin-shipinzhuaqu
description: 抖音视频抓取与声画拆解全流程：内置 douyin-open-cli 检测/按需安装/配套 Skill 导入与扫码登录引导（已有 CLI 自动跳过安装），下载抖音公开作品原视频（分享口令/短链解析、HTTP Range 分片断点续传与解码校验），提取语音逐字稿并用画面硬字幕校对合并，拆解动画分镜（高清三联图+逐张目视核对）与语音风格（听音+语速停顿+响度实测），最终生成排版规范的 Word 并按目标文件夹（如桌面「秋芝2046」）内已有子文件夹自动归集视频和逐字稿文档。当用户说“下载抖音视频”“抖音视频抓取/提取逐字稿”“拆解抖音视频的分镜/语音风格/逐字稿”“把抖音视频下载下来整理成 Word 放到指定文件夹并自动归集”，或要求安装/登录/导入 douyin-open-cli 时使用。
---

# 抖音视频抓取与声画拆解（douyin-shipinzhuaqu）

把一条抖音分享口令/链接变成「原视频 MP4 + 校对版逐字稿/分镜/语音风格 Word」，并按目标根目录现有子文件夹自动归集。

## 开始前确认三件事

1. **分享来源**：用户粘贴的抖音口令或链接（如 `https://v.douyin.com/...` 或 `https://www.douyin.com/video/<id>`）。
2. **目标根目录 `root_dir`**：用户指定的文件夹（如桌面 `秋芝2046`）。若用户未指定，先确认目标文件夹；有明确历史上下文指定过的沿用该目录。不要擅自覆盖该目录里已有的视频或正在打开的 Word。
3. **工作目录 `work_dir`**：使用本机临时目录（如 `C:\Users\<用户>\AppData\Local\Temp\douyin_job_<id>`）存放分片缓存、音频、抽帧图、中间 JSON 和 `outline.md`，避免污染用户目标文件夹。

依赖环境：本 Skill 脚本使用 Python（`requests`、`cv2`（opencv-python）、`Pillow`、`python-docx`）与 `ffmpeg`（可选 `ffprobe`）；MediaKit 转写与听音需要当前环境有 `mediakit-cli`。Windows 一律用 PowerShell 语法，Bash 不可用时不要执行 bash 命令。

---

## 第 1 步：确保 douyin-open-cli 已安装并导入配套 Skill（已有自动跳过）

先读参考文件 [references/cli_install_and_auth.md](references/cli_install_and_auth.md)（含安装参数、手动 ZIP 兜底、认证细节），运行：

```powershell
python "<本skill目录>/scripts/cli_bootstrap.py" --skills-dir "<当前智能体的用户skills目录>"
```

- **脚本行为**：检测到可执行的 `douyin-open-cli` 二进制（`--version` 正常）→ **自动跳过安装**，不重装二进制；若指定 `--skills-dir` 下缺配套 `douyin-open-cli` Skill，则自动从默认技能目录复制导入。仅当找不到 CLI 二进制时才下载官方安装器（Windows `install.ps1`、macOS/Linux `install.sh`）并指定 `-SkillsDir`/`--skills-dir` 安装二进制+导入 Skill。
- **登录态处理**：看输出 JSON 的 `next_action` 与 `auth`：
  - 若 `logged_in` 为 false 或票据过期（`credential_status: expired`）：本 Skill 抓取**他人公开视频**不依赖 CLI 票据，可**不阻塞下载主线**，告知用户“已检测到 CLI 但登录票据已过期，抓取公开视频不受影响；如需查询您本人的抖音作品列表/文本或收藏，我再引导扫码登录”。
  - 若用户**明确要求登录/扫码**或业务查询需要授权：严格按 `references/cli_install_and_auth.md` 第 3 节执行 `auth login --begin` → 同一条消息展示二维码 PNG 与 CLI 使用说明链接 → 等用户回复「已确认」→ 串行 `auth login --complete`（固定同一 `cli_path`，不并发轮询、不重复请码、不擅自 logout）。
  - 若用户已有有效登录态且要查本人作品，可直接调用解析到的 `cli_path` 的 `video list` / `video text`；**查他人作品 `video text` 会报 `err_no=28001007`（仅限本人作品），遇到不要重试**，直接进入第 2 步公开视频下载流程。
- 安装或导入完成后，建议读取 `<skills_dir>/douyin-open-cli/SKILL.md` 核对最新命令约定。

---

## 第 2 步：解析口令并下载原视频 + 本地音频/声学指标

先读 [references/download_and_asr.md](references/download_and_asr.md) 第 1–3 节。

```powershell
python "<本skill目录>/scripts/fetch_douyin_video.py" "<用户完整分享口令或链接>" `
  --root-dir "<目标根目录 root_dir>" `
  --work-dir "<临时工作目录 work_dir>" --workers 20 --chunk-mb 4
```

- 脚本自动提取抖音链接 → 解析 `item_id` → 抓公开分享页 `_ROUTER_DATA`（作者昵称、完整文案、时长、播放地址）→ Range 分块并发下载（带 `.done.json` 断点续传与退避重试）→ `ffmpeg` 全片解码校验 → 保存到探测出的视频子目录（优先含「视频」字样或含 `.mp4` 的子文件夹，否则新建 `视频`）并写出 `work_dir/video_meta.json`。
- 若只解析元数据不下载可加 `--skip-download`。若代理慢/SSL 抖动可降 `--workers 10` 或试 `--no-proxy`；若页面解析失败/遇到登录墙验证码，按 `references/download_and_asr.md` 第 2 节用宿主浏览器（重读 `browser-operator` skill 后用 `omni_device_use`）兜底获取播放地址。
- 下载完成后运行本地音频与响度分析（自动提取 16kHz 单声道 `audio.mp3`、EBU R128 响度与 silencedetect）：
  ```powershell
  python "<本skill目录>/scripts/prep_analysis.py" probe --video "<视频路径>" --work-dir "<work_dir>"
  ```

---

## 第 3 步：语音逐字稿提取与硬字幕校对

先读 [references/download_and_asr.md](references/download_and_asr.md) 第 4 节与 [references/analysis_and_word.md](references/analysis_and_word.md) 第 1 节。

1. **调用 MediaKit 前先读技能规范**：完整读取 `byted-mediakit-shared/SKILL.md`、`byted-mediakit-video/SKILL.md` 和 `reference/asr-subtitles.md`（遵守白名单，禁止全量/领域 `--help`）。然后运行：
   ```powershell
   python "<本skill目录>/scripts/prep_analysis.py" asr --work-dir "<work_dir>"
   ```
   （传本地 `audio.mp3`、`content_type=speech`、中英混读省略 `language`。网络层超时原参数重试一次；已有 `task_id` 只查原任务不重提交。）
2. **抽硬字幕条校对**（不要用限 10 分钟的 `video-ocr`）：
   - 从 `subtitles_clean.json` 挑含英文/数字/专名和语义可疑片段的 `start_time`，运行 `prep_analysis.py subs --video ... --work-dir ... --times "t1,t2,..." --crop ...`，先确认字幕裁剪框覆盖完整文字。
   - 批量 `Read` 生成的 `subs_check/check_XX.jpg`，把同音字/专名修正写入 `fixes.json`（用精确 `start_time` 键 `by_time` 或唯一子串 `by_substr`；断字用 `sep_override`；长无口播段补充 `gap_notes` 画面描述）。
   - 运行 `prep_analysis.py merge --work-dir "<work_dir>" --fixes "<work_dir>/fixes.json"`，确认无 WARN 未命中、`conservation_ok: true`，得到 `transcript_timeline.json` 与 `transcript_stats.json`。
   - 同时抽总览帧：`prep_analysis.py sheets --video "<视频路径>" --work-dir "<work_dir>" --step 6.0`（默认 3×4 网格），并 `Read` 所有 `sheets/sheet_XX.jpg` 了解全片画面。

---

## 第 4 步：语音听音分析（音色、BGM、音效）

按 [references/download_and_asr.md](references/download_and_asr.md) 第 5 节执行（调用前读 `reference/video-understand-router.md`）：
- 用 ffmpeg 从原片截取 4–6 段覆盖开场、案例高潮、吐槽和结尾的有效语音拼成约 3–4 分钟、7–10MB 的 `voice_sample.mp4`（文件名不可含英文逗号）。
- 调 `mediakit-cli video video-understand-router`，`--manual-option` 必须设 `"need_audio": true`（PowerShell 用 `--%` 后转义 JSON 或用 Python `subprocess` 数组传参）。拿到 `task_id` 后用 `mediakit-cli shared query-task --task-id <id> --poll-complete` 轮询。
- 把听音报告存到 `work_dir`，与第 3 步的语速/停顿统计、`probe` 的响度/静音数据、清洗后词频结合（听音模型估算的字数不作精确语速，正文统一用时间戳统计口径）。

---

## 第 5 步：动画分镜拆解与 Word 生成、自动归集、交付

先读 [references/analysis_and_word.md](references/analysis_and_word.md) 第 2–5 节（含 `spec.json` 全部字段模板）。

1. **写 `spec.json` 草稿**到 `work_dir/spec.json`（UTF-8 无 BOM）：
   - 先只读查看目标根目录下已有文件的命名风格（如 `Get-ChildItem "<root_dir>" -Recurse -File | Select-Object -First 20 FullName`），若已有统一尾标（如 `-豆包生成`）用 `spec['file_tag']` 对齐，Word 短主题与视频不同时可用 `spec['docx_slug']`。
   - 填好 `root_dir`、`video_source`、`author`、`slug`、`work_dir`、`title_main`、`takeaway`、`overview_paras`、`chapter_rows`、`visual_rules`、`story_sections`、`voice_sections`、`transcript_intro`、`transcript_sections` 等。
   - 分镜按叙事分为若干小节（如 8–12 小节共 20–30 组），每组 `times` 选 3 个能体现变化的时间点（秒）。
2. **强制先出三联图再逐张看图定稿**（不可省略）：
   ```powershell
   python "<本skill目录>/scripts/build_report_docx.py" --spec "<work_dir>/spec.json" --strips-only --regenerate-strips
   ```
   生成后**逐张 `Read` 全部 `work_dir/strips/strip_XX.jpg`**，逐组核对 `caption`、`desc`（时间点、大字文字、角标位置、真人全屏/圆窗小窗状态）与真实图片完全一致，把修正写回 `spec.json`（如改了 `times` 需重新 `--strips-only` 出图并复查改动的图）。
3. **正式生成 Word 并归集**：
   - 若宿主 `word` skill 有额外流程要求，先读其 `SKILL.md` 确认；本脚本内部已写好 `outline.md`。
   - 运行（不加 `--strips-only`）：
     ```powershell
     python "<本skill目录>/scripts/build_report_docx.py" --spec "<work_dir>/spec.json"
     ```
   - 脚本自动完成：
     - 在 `root_dir` 下探测含「视频」或 `.mp4` 的子文件夹放 `<作者>_<slug><file_tag>.mp4`（默认不覆盖同名不同大小文件，自动加 `_1`）；
     - 在 `root_dir` 下探测含「逐字稿」或 `.docx` 的子文件夹放 `<作者>_<docx_slug>逐字稿与声画拆解<file_tag>.docx`；
     - 生成封面、动态目录、正文页码从 1 起、黑体纯黑标题、表格跨页重复表头、分镜整组防跨页撕裂、逐字稿悬挂缩进的 `.docx`。
   - 若返回 `FileExistsError`（目标 Word 已存在或正被用户打开），**不要强杀 Office 或硬删用户文件**：询问用户是覆盖更新（设 `"overwrite_existing": true`）还是换 `slug` 另存一份。
4. **立即交付，不做画蛇添足的回读/渲染检查**：
   - 拿到脚本输出的 `docx_path` 后，立刻调用 `present_files`（`source` 为脚本返回的 `docx_path` 绝对路径，`name` 必须带 `.docx` 后缀）。
   - 成功后不要再写 python-docx 回读、LibreOffice 转 PDF、截图或 win32com 检查脚本。
   - 面向用户用自然中文汇报：视频放进了哪个子文件夹、Word 放进了哪个子文件夹、文件命名、时长/分镜组数/校对修正处数与 Word 文件大小；CLI 安装/跳过与登录状态如用户关心可一句话带过，不展示 open_id、token 或原始 JSON。

## 资源索引

- `scripts/cli_bootstrap.py`：跨平台检测/按需安装/导入 `douyin-open-cli` 二进制与配套 Skill，输出脱敏登录状态。
- `scripts/fetch_douyin_video.py`：口令/短链解析、公开元数据提取、HTTP Range 分片断点续传下载、`ffmpeg` 解码校验与视频子目录归集。
- `scripts/prep_analysis.py`：`probe`（音频与响度静音）、`sheets`（总览抽帧网格）、`subs`（硬字幕校对条）、`asr`（MediaKit 转写与语速/停顿统计）、`merge`（校对合并与字符守恒校验）。
- `scripts/build_report_docx.py`：`--strips-only` 出三联分镜核对图；正式模式生成规范 Word、写 `outline.md` 并按 `root_dir` 子文件夹自动归集。
- `references/cli_install_and_auth.md`：`douyin-open-cli` 安装/导入/手动兜底/扫码登录完整规则。
- `references/download_and_asr.md`：下载与代理避坑、浏览器兜底、MediaKit ASR 与多模态听音调用细节。
- `references/analysis_and_word.md`：字幕校对合并、分镜看图核对方法论、语音风格四层证据、`spec.json` 字段与 Word 交付规范。
