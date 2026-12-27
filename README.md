# douyin-shipinzhuaqu-zhuye

抖音主页作品抓取与声画拆解全流程 Skill（WorkBuddy 版）：从主播主页分享链接或作品清单出发，建立并持续刷新带拆解状态标注的作品清单；按用户选择下载真实 `.mp4` 原视频，拆解逐字稿、动画分镜与语音风格并生成 Word，自动归集到「主播名/视频」「主播名/逐字稿」子文件夹，文件名带「-由XXX生成」智能体后缀。内含 `douyin-open-cli` 检测、安装与导入步骤（已有则自动跳过）。

## 主要能力

- **douyin-open-cli 自动就绪**：`scripts/setup_cli.py` 检测已有 CLI/技能则 `SKIP`；缺失时运行官方安装器并导入到当前宿主技能目录，再检查授权状态。
- **作品清单与状态标注**：从抖音 App、内置浏览器 DOM 采集或第三方工具导出作品清单，自动扫描 `视频/`、`逐字稿/` 得出「已拆解 / 未拆解 / 图文(跳过)」，生成 CSV 清单与未拆解链接 TXT；每个任务后均自动刷新。
- **真实视频下载**：分享短链 / 数字 ID 解析播放源，500 KB 分片 + 16 线程断点续传，ffmpeg 完整解码校验，直接落地为可播放 `.mp4`。
- **逐字稿 / 动画分镜 / 语音风格**：SenseVoice 转写 + 原片内嵌字幕 OCR 去重校对、三帧一组分镜图与描述、语速/音量/基频/停顿量化。
- **Word 与自动归集**：导读页、动画分镜、语音风格、带时间戳逐字稿，按目标目录已有子文件夹自动归集；智能体后缀由 `--agent` 自动传入（`-workbuddy生成`、`-豆包生成`、`-codex生成` 等），匹配已有文件时忽略大小写以防重复下载。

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

- WorkBuddy：`~/.workbuddy/skills/douyin-shipinzhuaqu-zhuye`
- 其他 Agent：`<agents_skills_dir>/douyin-shipinzhuaqu-zhuye`

首次运行准备 Python 依赖与 SenseVoice 模型：

```bash
python -m pip install sherpa-onnx python-docx imageio-ffmpeg rapidocr-onnxruntime numpy pillow
```

模型需 `model.int8.onnx` + `tokens.txt`（约 233 MB），通过 `--model-dir` 或环境变量 `SENSEVOICE_MODEL_DIR` 指定；详见 [references/cli_setup.md](references/cli_setup.md)。

## 快速使用

```bash
# 0. 环境（已装自动跳过）
python <skill_dir>/scripts/setup_cli.py --agent workbuddy

# 1. 由主页采集结果生成清单
python <skill_dir>/scripts/catalog.py --folder "<桌面/主播名>" --agent workbuddy --source-json "<catalog.json路径>"

# 2. 单条作品全流程（下载 + 拆解 + Word + 刷新清单）
python <skill_dir>/scripts/run_one.py --id <作品ID或分享链接> --folder "<桌面/主播名>" --agent workbuddy

# 3. 仅刷新清单
python <skill_dir>/scripts/catalog.py --folder "<桌面/主播名>" --agent workbuddy
```

## 触发示例

> 从抖音主播主页分享链接建立作品清单，标注拆解状态，我要下载其中第 1 条，逐字稿、动画分镜、语音风格都拆解出来，整理成 Word 放到桌面的「秋芝2046」里，视频和逐字稿按子文件夹自动归集，后缀加 `-workbuddy生成`，完成后刷新清单。

完整流程与参考文档见 [SKILL.md](SKILL.md)、[references/catalog_from_app.md](references/catalog_from_app.md)、[references/naming_and_layout.md](references/naming_and_layout.md)、[references/cli_setup.md](references/cli_setup.md)。
