---
name: douyin-shipinzhuaqu-zhuye
description: 从抖音主播主页分享链接或作品清单出发，建立并持续刷新带拆解状态标注的主页作品清单；按用户选择下载视频，拆解逐字稿、动画分镜与语音风格并生成 Word，自动归集到「主播名/视频」「主播名/逐字稿」子文件夹，文件名带「-由XXX生成」智能体后缀；内含 douyin-open-cli 检测、安装与导入步骤。当用户给出抖音主页链接、作品清单或要求抓取/拆解某主播视频时使用。
agent_created: true
---

# 抖音主页作品抓取与声画拆解

将「主播主页分享链接 → 作品清单（含拆解状态）→ 选择下载 → 逐字稿/动画分镜/语音风格 Word → 自动归集 → 刷新清单」固化为一条可重复执行的流水线。每个任务完成后都必须重新生成清单，让用户随时看到下载与拆解进度。

## 目录与命名约定

为每位主播在桌面建立独立文件夹（默认 `桌面/<主播名>/`），结构固定：

```
桌面/<主播名>/
├── <主播名>_作品清单-<后缀>.csv            # 全量作品清单，含状态与对应文件名
├── <主播名>_未拆解作品链接-<后缀>.txt      # 待办链接，一条一行
├── 视频/
│   └── <主播名>_<短标题>-<后缀>.mp4
└── 逐字稿/
    └── <主播名>_<短标题>_逐字稿与声画拆解-<后缀>.docx
```

**智能体后缀规则**：统一为 `-<智能体名称>生成`，即「-由XXX生成」的简写。在 WorkBuddy 中运行用 `-workbuddy生成`，在豆包中用 `-豆包生成`，在 Codex 中用 `-codex生成`，其余智能体按自身名称替换。智能体须根据自己所处的运行平台自动把名称传给 `--agent`（如 `--agent workbuddy`、`--agent 豆包`），无需每次询问用户；匹配已有文件时忽略大小写，避免把 `-WorkBuddy生成` 与 `-workbuddy生成` 当成两条不同作品重复下载。

## 第 0 步：环境准备（含 douyin-open-cli 安装与导入）

每次任务开始前先执行：

```bash
python <skill_dir>/scripts/setup_cli.py --agent <当前智能体名>
```

脚本行为：
1. **已有则跳过**：检测 `douyin-open-cli --version`（含 PATH 与 `%LOCALAPPDATA%\douyin-open-cli\bin\douyin-open-cli.exe` 等常见位置）。可用时输出 `SKIP`，不重复安装、不改动登录态。
2. **没有则安装**：Windows 用 `assets/install.ps1`（macOS/Linux 用 `assets/install.sh`），从官方 CDN `https://lf-aihub.douyinpic.com/obj/developer/douyin-open-cli` 获取发行包；也可联网重新拉取安装脚本。
3. **导入技能**：安装器把 `douyin-open-cli` 技能写入宿主默认技能目录；再把它复制到当前宿主技能目录（WorkBuddy 为 `~/.workbuddy/skills/`，Codex 为 `~/.codex/skills/` 或 `$CODEX_HOME/skills`），使新会话技能栏可见。`--add-to-path` 可选，不强制。
4. **授权检查**：运行 `douyin-open-cli auth status`，未登录时按 `douyin-open-cli` 技能的认证流程请用户扫码；不要代填验证码。

**能力边界说明**：`douyin-open-cli` 的开放平台接口只支持查询登录账号自己的作品与文本，无法枚举他人主页作品。因此他人主页清单由网页端 DOM 采集（见第 1 步），单条视频播放源由分享页解析；CLI 仍按第 0 步完成安装、导入与授权准备。

Python 依赖（首次运行安装一次）：`pip install sherpa-onnx python-docx imageio-ffmpeg rapidocr-onnxruntime numpy pillow`。SenseVoice 中文识别模型需 `model.int8.onnx` 与 `tokens.txt`（约 233 MB），通过 `--model-dir` 或环境变量 `SENSEVOICE_MODEL_DIR` 指定；脚本会自动搜索常见位置，缺失时给出下载指引。详见 [环境与安装](references/cli_setup.md)。

## 第 1 步：从主页链接建立作品清单

用户给出 `https://v.douyin.com/xxxx/` 或主页链接时：
1. 解析短链中的 `sec_uid`，确认主播昵称，确定桌面目标文件夹 `<主播名>`。
2. 优先用内置浏览器打开 `https://www.douyin.com/user/<sec_uid>`，读取 DOM 中的作品卡片链接与标题。若出现身份验证，请用户自己完成，不代填验证码。
3. 默认「全部」视图常只加载约 66 条；用页面右上角「日期筛选」逐年份（2026 / 2025 / 2024…）切换并逐屏向下滚动，直到提示「没有更多作品」，收集全部唯一作品 ID（含置顶）。
4. 若用户无法在浏览器登录，按 [从抖音 App 导出作品清单](references/catalog_from_app.md) 给出 App 内复制、浏览器控制台脚本或第三方工具三种办法，由用户提供链接清单。
5. 把采集结果写入 `<folder>/.workbuddy_cache/catalog.json`（格式见 [清单与归集规范](references/naming_and_layout.md)），调用：

```bash
python <skill_dir>/scripts/catalog.py --folder "<桌面/主播名>" --agent <智能体名> --source-json "<folder>/.workbuddy_cache/catalog.json"
```

生成 CSV（序号、作品ID、作品链接、标记、标题、状态、已有拆解文件）和 TXT（未拆解链接）。状态由脚本自动扫描 `视频/`、`逐字稿/` 两个子目录得出：`已拆解(<后缀>)`、`未拆解`、`图文(跳过)`，并在「已有拆解文件」列写出对应文件名。

## 第 2 步：从清单中选择作品下载并拆解

用户可指定序号、作品 ID、链接或标题；一次可给多条。对每条调用一键脚本：

```bash
python <skill_dir>/scripts/run_one.py \
  --id <作品ID或分享链接> \
  --folder "<桌面/主播名>" \
  --agent <智能体名> \
  [--title "<作品标题>"] [--model-dir "<SenseVoice模型目录>"]
```

脚本自动完成：
1. **解析播放源**：凭作品数字 ID 构造 `https://www.iesdouyin.com/share/video/<ID>/`，从 `_ROUTER_DATA` 取 `play_addr`；也支持 `v.douyin.com` 短链自动跳转。
2. **下载视频**：500 KB 分段 + 16 线程断点续传，保存到 `视频/<主播名>_<短标题>-<后缀>.mp4`，完成后用 ffmpeg 完整解码校验。源站限速时自动重试，必要时降低并发为单进程。
3. **抽帧与音频**：每秒 1 帧（480px 宽）到 `shots/`，16 kHz 单声道 PCM 到 `audio.pcm`。
4. **逐字稿**：SenseVoice 转写 + 原片内嵌字幕区 OCR 逐秒识别去重，以字幕为主体保留口语与章节标题，过滤右下角「抖音号」水印及各识别变体。
5. **动画分镜**：按时间轴（长片 30 秒、短片 20 秒）每组抽取三帧，结合全画幅 OCR 与同期口播生成分镜描述，同时产出镜头切换检测与联系表。
6. **语音风格**：量化语速（字/分钟）、音量分位（dBFS）、基频分位（Hz）、≥0.3 秒停顿与逐分钟口播密度。
7. **生成 Word**：导读页（一句话概括＋回看位置表）→ 三帧一组动画分镜 → 语音风格 → 带时间戳全片逐字稿，保存到 `逐字稿/<主播名>_<短标题>_逐字稿与声画拆解-<后缀>.docx`。
8. **刷新清单**：任务结束后自动重新生成 CSV 与 TXT，确保状态同步。

**重要**：不要把 `.mp4` 推送到媒体预览面板，否则 WorkBuddy 会在视频目录生成 525 字节的 `.miora` 索引文件；交付时只展示 Word 文档与清单即可。

## 第 3 步：每个任务后刷新清单

任何下载、拆解、补录完成后，都执行一次 `catalog.py`（`run_one.py` 已自动调用；批量任务在最后统一调用一次），向用户报告本次新增了哪些视频/Word、当前已完成数与剩余未拆解数。清单永远以磁盘实际文件为准，不手写状态。

## 快速命令速查

```bash
# 0. 环境（已装自动跳过）
python <skill_dir>/scripts/setup_cli.py --agent workbuddy

# 1. 由主页采集结果生成清单
python <skill_dir>/scripts/catalog.py --folder "C:/Users/DELL/Desktop/秋芝2046" --agent workbuddy --source-json "<catalog.json路径>"

# 2. 单条作品全流程（下载 + 拆解 + Word + 刷新清单）
python <skill_dir>/scripts/run_one.py --id 7685276904210894120 --folder "C:/Users/DELL/Desktop/秋芝2046" --agent workbuddy --title "为了让所有人都用好AI，我做了这个……"

# 3. 仅刷新清单
python <skill_dir>/scripts/catalog.py --folder "C:/Users/DELL/Desktop/秋芝2046" --agent workbuddy
```

## 参考文件

- [从抖音 App 导出作品清单](references/catalog_from_app.md) — App 内逐条复制、电脑浏览器控制台提取、第三方工具三种路径及 F12 打不开的解决办法。
- [清单与归集规范](references/naming_and_layout.md) — 目录结构、后缀规则、CSV 字段、catalog.json 格式、去重与排错。
- [环境与安装](references/cli_setup.md) — douyin-open-cli 安装/导入细节、Python 依赖、SenseVoice 模型获取、常见故障。
