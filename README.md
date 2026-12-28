# douyin-shipinzhuaqu-zhuye

抖音主页作品抓取与声画拆解全流程 Skill（WorkBuddy / Codex）：从主播主页分享链接或作品清单出发，建立并持续刷新带拆解状态标注的作品清单；按用户选择下载真实 `.mp4` 原视频，拆解逐字稿、动画分镜与语音风格并生成 Word，自动归集到「主播名/视频」「主播名/逐字稿」子文件夹，文件名带「-由XXX生成」智能体后缀。内含 `douyin-open-cli` 检测、安装与导入步骤（已有则自动跳过）。

## 主要能力

- **douyin-open-cli 自动就绪**：`scripts/setup_cli.py` 检测已有 CLI/技能则 `SKIP`；缺失时运行官方安装器并导入到当前宿主技能目录，再检查授权状态。
- **作品清单与状态标注**：从抖音 App、内置浏览器 DOM 采集或第三方工具导出作品清单，自动扫描 `视频/`、`逐字稿/` 得出「已拆解 / 未拆解 / 图文(跳过)」，生成 CSV 清单与未拆解链接 TXT；每个任务后均自动刷新。
- **真实视频下载**：分享短链 / 数字 ID 解析播放源，500 KB 分片 + 16 线程断点续传，ffmpeg 完整解码校验，直接落地为可播放 `.mp4`。
- **逐字稿 / 动画分镜 / 语音风格**：SenseVoice 转写 + 原片内嵌字幕 OCR 去重校对、三帧一组分镜图与描述、语速/音量/基频/停顿量化。
- **Word 与自动归集**：导读页、动画分镜、语音风格、带时间戳逐字稿，按目标目录已有子文件夹自动归集；智能体后缀由 `--agent` 自动传入（`-workbuddy生成`、`-豆包生成`、`-codex生成` 等），匹配已有文件时忽略大小写以防重复下载。
- **自然语言调用**。分享博主主页或说“导出这个抖音号的所有视频链接”。有清单后可以说“继续拆第 3 条”。实际触发取决于宿主对技能的支持。
- **Mac 分享链接处理**。后台检查短链跳转，拒绝外部应用协议，仅返回抖音 HTTPS 网页地址。整理公开清单无需安装 CLI 或登录开放平台。

## 目录结构

```
桌面/<主播名>/
├── <主播名>_作品清单-<后缀>.csv
├── <主播名>_未拆解作品链接-<后缀>.txt
├── 视频/
│   └── <主播名>_<短标题>-<后缀>.mp4
└── 逐字稿/
    └── <主播名>_<短标题>_逐字稿与声画拆解-<后缀>.docx
```

## 安装方法

将本仓库（含 `SKILL.md`）复制到所用 Agent 的用户技能目录，**目录名保持 `douyin-shipinzhuaqu-zhuye`**：

- Codex：`~/.codex/skills/douyin-shipinzhuaqu-zhuye`
- WorkBuddy：`~/.workbuddy/skills/douyin-shipinzhuaqu-zhuye`
- 其他 Agent：`<agents_skills_dir>/douyin-shipinzhuaqu-zhuye`

仅在拆解视频时准备 Python 依赖与 SenseVoice 模型：

```bash
python -m pip install sherpa-onnx python-docx imageio-ffmpeg rapidocr-onnxruntime numpy pillow
```

模型需 `model.int8.onnx` + `tokens.txt`（约 233 MB），通过 `--model-dir` 或环境变量 `SENSEVOICE_MODEL_DIR` 指定；详见 [references/cli_setup.md](references/cli_setup.md)。

## 快速使用

```bash
# 可选，仅本人账号开放平台功能需要 CLI
python <skill_dir>/scripts/setup_cli.py --agent workbuddy

# 1. 由主页采集结果生成清单
python <skill_dir>/scripts/catalog.py --folder "<桌面/主播名>" --agent workbuddy --source-json "<catalog.json路径>"

# 2. 单条作品全流程（下载 + 拆解 + Word + 刷新清单）
python <skill_dir>/scripts/run_one.py --id <作品ID或分享链接> --folder "<桌面/主播名>" --agent workbuddy

# 3. 仅刷新清单
python <skill_dir>/scripts/catalog.py --folder "<桌面/主播名>" --agent workbuddy
```

## 自然语言触发示例（无需输入指令）

> 「这是秋芝2046的主页，帮我列一下哪些还没拆，把第 1 条下载下来，逐字稿、动画分镜、语音风格都拆出来整理成 Word，按原来的文件夹放，完成后刷新清单。」

> 「把这个抖音博主清单里的前三条拆解成 Word。」

> 「更新清单，只抓新增作品。」

完整流程与参考文档见 [SKILL.md](SKILL.md)、[references/catalog_from_app.md](references/catalog_from_app.md)、[references/naming_and_layout.md](references/naming_and_layout.md)、[references/cli_setup.md](references/cli_setup.md)。

## 版本管理与回退

每次功能更新只新增版本标签与 Release，**不覆盖、不删除旧版本**；`main` 始终指向最新版本，历史版本可随时回退或下载。

| 版本 | 说明 | 标签 |
|---|---|---|
| v0.1 | 初始完整版：主页作品清单与状态标注、真实 mp4 分段下载、逐字稿/动画分镜/语音风格 Word、自动归集与智能体后缀、douyin-open-cli 自动检测安装导入 | `v0.1` |
| v0.2 | macOS 自定义协议弹窗修复（整段分享口令清洗、只走 HTTPS、短链重定向跟随）+ 关键词自动触发（免指令） | `v0.2` |
| v0.3 | 自然语言跟进、分享短链逐跳检查、按需准备环境、修复清单计数与拆解入口 | `v0.3` |
| v0.4 | 当前稳定版：在 v0.3 基础上验证并固化 `analyze.run()` 统一拆解入口（修复 `run_one.py` 与 `analyze.py` 参数不匹配、支持各阶段缓存断点续跑），同步本机技能与发布包 | `v0.4` |

回退旧版本：

```bash
git fetch --tags
git checkout v0.1          # 或直接在 GitHub 的 Releases 下载对应版本 zip
```

后续上传规则：在本仓库先提交改动，再递增打更高版本标签并发布对应 Release；保留所有旧标签与 Release，不做 force push。
