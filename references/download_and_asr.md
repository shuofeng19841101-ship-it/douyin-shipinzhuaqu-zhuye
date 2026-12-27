# 视频解析下载、语音识别与多模态听音

## 目录
- [1. 解析口令与下载原视频](#1-解析口令与下载原视频)
- [2. 解析/下载失败时的浏览器兜底](#2-解析下载失败时的浏览器兜底)
- [3. 本地音频提取与基础声学指标](#3-本地音频提取与基础声学指标)
- [4. MediaKit ASR 转写与硬字幕校对](#4-mediakit-asr-转写与硬字幕校对)
- [5. MediaKit 多模态听音（音色/配乐/音效）](#5-mediakit-多模态听音音色配乐音效)

## 1. 解析口令与下载原视频

用户发来的文本常混有分享码、话题标签、短链，例如 `6.46 g@O.kc ... https://v.douyin.com/xxxx/ 复制此链接...`。直接把整段文本传给下载脚本即可，脚本会自动提取其中的抖音 URL。

```powershell
python "<本skill目录>/scripts/fetch_douyin_video.py" "<用户粘贴的完整分享口令>" `
  --root-dir "<用户指定的目标根目录，如桌面/秋芝2046>" `
  --work-dir "<临时工作目录，如 C:/Users/.../Temp/douyin_job_xxx>" `
  --workers 20 --chunk-mb 4
```

参数与原理：
- 解析链路：短链跟随重定向拿到 `item_id` → 带 iPhone UA 请求 `https://www.iesdouyin.com/share/video/<item_id>/` → 从 HTML 中解析 `window._ROUTER_DATA` 提取作者昵称 `author.nickname`、文案 `desc`、时长、`play_addr.url_list` → 按顺序对 `url_list` 与 `play_uri` 拼出的 `https://www.douyin.com/aweme/v1/play/?video_id=<uri>&ratio=1080p` 候选地址做 `Range: bytes=0-0` 故障转移探测（12 秒超时），收集可达且总字节数一致的 CDN 池 `cdn_pool` 与精确大小 `total_size`。
- 下载链路：HTTP Range 分块并发下载（默认 4MB 一块），分块失败时**在不同候选 CDN 之间轮换重试**，已完成块号实时写入 `.done.json` 状态文件，中断后重跑同一命令自动断点续传；下载完先用 `ffmpeg -v error -i ... -f null -` 全片解码校验完好再落盘。
- **ffmpeg 找不到时的兜底**：脚本会自动查找 PATH、`imageio_ffmpeg` 内置二进制（`pip install imageio-ffmpeg` 即得，无需管理员）和 WinGet Links 目录；当前环境若缺 ffmpeg 优先执行 `python -m pip install imageio-ffmpeg`。依赖 Python 包：`requests`、`opencv-python`（或 `opencv-python-headless`）、`Pillow`、`python-docx`。
- `--root-dir` 模式下脚本会自动探测其下含「视频」字样或含 `.mp4` 的子文件夹作为视频目录（找不到才创建 `视频`），输出文件名 `<作者>_<清洗后标题>.mp4`；也可显式传 `--out-dir` 覆盖。若目标已有同名且同大小且解码完好的视频，直接复用。
- 网络代理注意（实测经验）：本机若走 Clash 等代理（系统代理如 `127.0.0.1:7890`），抖音播放 CDN 可能被重定向到境外节点导致单连接慢或频繁 `SSLEOFError`；**Range 多连接并发 + 小块重试**通常能稳定跑通。若代理网络整体极不稳定，可降 `--workers 10`，或尝试加 `--no-proxy` 直连对比；也可先跑 `--skip-download` 仅测元数据解析是否通畅。
- 先只验证解析可加 `--skip-download`（秒级完成，不下大文件）。下载产物包括 `work_dir/video_meta.json`（作者、标题、canonical_url、时长毫秒数、item_id 等），后续写 Word 直接读它，不用手敲。

## 2. 解析/下载失败时的浏览器兜底

出现以下情况时改用宿主浏览器自动化（不要死循环重试爬虫请求）：
- `_ROUTER_DATA` 解析为空、页面返回登录墙/验证码/滑块、视频地址返回 403 或仅返回试看几秒的低码率流。
- 做法：先完整阅读宿主浏览器 Skill（如豆包内置浏览器的 `browser-operator/SKILL.md`）并用其规定的入口工具打开 `https://www.douyin.com/video/<item_id>`（或分享短链），在页面上下文里读取 `<video>` 元素的 `src`（blob 地址则拦截 performance resource entries 或 fetch 详情接口）与作品标题/作者信息；再用下载脚本的网络能力或浏览器 fetch 分块下载。
- 抖音默认在 PC 端弹登录框时，关闭弹窗后部分公开作品仍可读取播放地址；若用户主动在已登录浏览器会话中操作，复用该会话 cookies 时注意安全，不把 cookies 落盘到共享目录或打印到回复里。

## 3. 本地音频提取与基础声学指标

先确认已安装 `ffmpeg`（及可选 `ffprobe`）和 Python 依赖：`requests`、`opencv-python`（或 `cv2`）、`Pillow`、`python-docx`。缺失时用 `python -m pip install ...` 安装到当前环境。

运行 `prep_analysis.py probe`：
```powershell
python "<本skill目录>/scripts/prep_analysis.py" probe `
  --video "<刚下载的mp4路径>" --work-dir "<临时工作目录>"
```
产出：
- `probe.json`：时长（秒）、宽高、帧率、是否有音轨。
- `audio.mp3`：16kHz 单声道 64kbps 语音轨（约每分钟 0.5MB，16 分钟仅 ~8MB，上传 ASR 快且稳；独立音频输入也避开了部分 ASR 前置要求必须先 `probe-video-metadata` 验证视频音轨的限制）。
- `audio_metrics.json`：EBU R128 综合响度（LUFS）、响度范围 LRA（LU）、True Peak（dBFS），以及 `silencedetect`（默认 -38dB 持续 ≥0.6s）的静音段列表与次数。若静音事件极少（例如全片只有结尾 0.9 秒低于阈值），是“配乐/BGM 全程铺底、人声压在音乐上”的有力客观证据。
- 脚本会自动为 Windows 非 ASCII 路径视频创建同卷 ASCII 硬链接供 OpenCV/ffmpeg 使用，调用方无需手动复制改名。

## 4. MediaKit ASR 转写与硬字幕校对

**前置硬规则**：调用 MediaKit 前，必须先完整读取宿主的 `byted-mediakit-shared/SKILL.md` 和 `byted-mediakit-video/SKILL.md` 以及 `reference/asr-subtitles.md`，遵守其 26 项封闭白名单、禁止全量/领域 `--help` 探测、异步任务轮询规则。MediaKit 产出的字幕 JSON 是内部中间分析材料，**不要**把中间字幕媒体文件用 RichMediaCard 发给用户（本 Skill 只向用户交付最终 Word，且用户要的是本地归集文件）。

运行方式（推荐直接让脚本提交+轮询）：
```powershell
python "<本skill目录>/scripts/prep_analysis.py" asr --work-dir "<临时工作目录>"
```
- 内部提交 `mediakit-cli video asr-subtitles --audio-url <work_dir>/audio.mp3 --content-type speech`。
- **中英混读不要传 `--language`**（官方枚举仅 `cmn-Hans-CN`/`eng-US`/`spa-ES`/`ind-ID`，留空由算法自动探测，指定中文反而容易把英文专名识别崩）。
- 若因 Clash 网络层超时（`dial tcp ...:443: connectex` 或 `EOF`）提交失败（rc≠0 且 stderr 显示网络连接错误），**原参数直接重试一次**通常即可成功；已有 `task_id` 时绝不重新提交新任务，只重跑 `mediakit-cli shared query-task --task-id <task_id> --poll-complete` 查原任务。脚本已内置按 `task_id` 多轮续轮询逻辑（单轮 `--poll-complete` 最长约 9–10 分钟）。
- 若智能体已自行拿到 ASR 结果 JSON，可离线归一化：`python .../prep_analysis.py asr --work-dir <wdir> --asr-json <结果.json>`。

产出文件：
- `subtitles_clean.json`：按 `start_time` 排序的标准列表 `[{start_time, end_time, subtitle_text}]`（单位秒，浮点）。**后续所有校对都以这里的精确 `start_time` 为准，绝不用 `asr_lines.txt` 的行号做索引**（文本文件多一行标题就会整体错位！）。
- `density_stats.json`：逐自然分钟的汉字数、英文/数字词组数、语速单位数、≥0.5s 停顿次数、最大停顿秒数。
- `top_gaps.json`：最长的无口播间隔 `[gap秒数, 起始秒, 结束秒]`。

**为什么不用 MediaKit `video-ocr` 跑全片**：实测 `video-ocr` 单文件限制 **≤10 分钟**，长视频（如 16 分钟）会直接超限被拒；分段切视频既慢又增加上传负担。推荐用本 Skill 的本地抽帧拼硬字幕条（见 `analysis_and_word.md` 第 1 节）又快又准。

## 5. MediaKit 多模态听音（音色/配乐/音效）

用途：ASR 只能给文字和时间戳，**音色、共鸣、口音、语调起伏、BGM 曲风与切换点、UI 音效、作品内合成语音**必须用支持音频的多模态模型听音。使用 `byted-mediakit-video` 白名单中的 `video-understand-router`（同样先读其完整 reference）。

实操要点（来自真实踩坑）：
1. **喂音频开启**：必须显式传 `--manual-option` 且包含 `"need_audio": true`（默认 false 会关音频分析！）。可同时设 `"fps": 0.2`（0.2–1 之间即可，省 token 又不漏音效事件）或按需设 `"max_snapshot_number"`。
2. **大文件上传慢就抽语音样本**：整片 200MB 在代理网络下上传容易超时或公网地址预检失败。用 ffmpeg 从原片挑 4–6 段**包含开场、高潮案例、情绪吐槽、结尾互动**的有效人声段（每段 30–60 秒，总长约 3–4 分钟），拼成一个小 mp4（约 7–10MB），再传给 `video-understand-router`。ffmpeg 拼接示例（用无 BOM UTF-8 list 文件）：
   ```powershell
   ffmpeg -y -ss 0 -t 45 -i "<video>" -c copy "<wdir>/seg1.mp4"
   # 依次截取 seg1..segN 后写 list.txt（每行 file 'C:/.../segN.mp4'），再：
   ffmpeg -y -f concat -safe 0 -i "<wdir>/list.txt" -c copy "<wdir>/voice_sample.mp4"
   ```
   注意文件名**不能包含英文逗号 `,`**（`--video-urls` 会按逗号拆数组）；解析后的临时文件名用 ASCII（如 `voice_sample.mp4`）。
3. **提示词要点**：明确要求分析 ①说话人音色与发声共鸣位置、性别年龄听感、口音/方言痕迹（如粤语腔普通话）；②语调起伏、重音习惯、句尾上扬/下坠、语速节奏感与情绪变化；③背景音乐风格、段落切换和铺底音量与人声关系；④可辨识的音效（打字音、叮声、冲击音、拟声口技、作品内广播/合成配音）及大致时间点；⑤口头禅与标志性句式。**提醒模型：不要逐字抄台词，专注声音表现分析**（它的台词估算字数误差大，正文语速一律用 ASR 时间戳统计口径）。
4. **Windows JSON 传参**：`--manual-option` 是对象 JSON，PowerShell 里务必按 `byted-mediakit-shared` 规范放在 `--%` 之后并转义内部双引号：
   ```powershell
   mediakit-cli video video-understand-router --video-urls "C:\path\voice_sample.mp4" --prompt "..." --% --manual-option "{\"need_audio\": true, \"fps\": 0.5}"
   ```
   更稳妥的方式是用 Python `subprocess.run(argv_list, shell=False)` 数组传参，彻底绕开 shell 引号剥离。
5. **轮询与重试**：提交返回 `task_id` 后只用 `mediakit-cli shared query-task --task-id <id> --poll-complete` 查询；网络层超时重试提交时保持原参数与 `client_token` 规则（原请求没传 token 就不传）；成功后结果在 `contents`（数组，每项对应输入视频的分析报告文本）。语音抽样未覆盖到的拟声词/口头惊叹，可在全片 ASR 逐字稿中搜索补充，并在文档里注明依据来源。
