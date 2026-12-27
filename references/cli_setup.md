# 环境与安装

## 1. douyin-open-cli 检测、安装与导入

`scripts/setup_cli.py` 实现幂等安装：先检测，已安装则输出 `SKIP` 并直接跳到授权状态检查；未安装才下载并安装。

- 官方 CDN 前缀：`https://lf-aihub.douyinpic.com/obj/developer/douyin-open-cli`
- Windows：`assets/install.ps1`（本机可信副本，亦可从 CDN 重新拉取 `install.ps1`），默认安装二进制到 `%LOCALAPPDATA%\douyin-open-cli\bin`，技能到 `%USERPROFILE%\.agents\skills\douyin-open-cli`。
- macOS/Linux：`assets/install.sh`，默认安装到 `~/.local/bin` 与 `~/.agents/skills/douyin-open-cli`。
- 版本接口：`https://open.douyin.com/api/douyin/v1/cli/version/`
- `--add-to-path` 可选更新用户级 PATH；不改系统 PATH、不需要管理员权限。

**导入到当前宿主技能目录**：安装器默认写入 `.agents/skills`（Codex 约定）。若当前宿主是 WorkBuddy，把 `<安装技能目录>/douyin-open-cli` 整个复制到 `~/.workbuddy/skills/douyin-open-cli`；Codex 则复制到 `~/.codex/skills/` 或 `$CODEX_HOME/skills/`。复制后逐文件校验一致，新会话技能栏即可调用。登录态与二进制共用同一份，不受复制影响。

**授权**：运行 `douyin-open-cli auth status`。未登录时按 `douyin-open-cli` 技能说明执行 `auth login`（Agent 场景 `auth login --begin` + `--complete` 并在同一条消息中嵌入二维码图片），由用户扫码/输入验证码，智能体不得代填。**macOS 注意**：只使用二维码或 HTTPS 回调，绝不打开 bytedance[:]//、douyin[:]// 等自定义协议深链，避免系统弹「未设定用来打开 URL 的应用程序」；他人主页采集与下载不依赖 CLI 登录态，可跳过授权。

**能力边界**：开放平台接口只覆盖登录账号自己的作品（`video list`）、作品文本（`video text`）、收藏（`user favorites`）；不能枚举他人主页作品。本技能的主页清单采集与播放源解析走网页端，不依赖 CLI 的开放平台权限。

## 2. Python 依赖

首次使用安装一次：

```bash
python -m pip install sherpa-onnx python-docx imageio-ffmpeg rapidocr-onnxruntime numpy pillow
```

- `sherpa-onnx`：SenseVoice 中文语音识别
- `rapidocr-onnxruntime`：内嵌字幕与全画幅 OCR
- `imageio-ffmpeg`：抽帧、抽音频、解码校验（自带 ffmpeg 可执行文件，无需单独装）
- `python-docx`：生成 Word
- `numpy` / `pillow`：音频量化与图像处理

## 3. SenseVoice 模型

逐字稿识别需要 `sherpa-onnx-sense-voice-zh-en-ja-ko-yue-int8-2025-09-09` 目录，含 `model.int8.onnx`（227 MB）与 `tokens.txt`（309 KB）。模型转载自 `https://huggingface.co/ASLP-lab/WSYue-ASR/tree/main/sensevoice_small_yue` 的 int8 转换版，可通过 `sherpa-onnx` 官方发布的 sense-voice int8 模型包获取。

查找顺序：`--model-dir` → 环境变量 `SENSEVOICE_MODEL_DIR` → `<skill_dir>/models/sense-voice-...` → 常见历史目录（如 `%USERPROFILE%/Documents/Codex/.../sherpa-onnx-sense-voice-...`）。缺失时脚本会明确报错并给出放置路径，不静默降级。

## 4. 常见故障

| 现象 | 处理 |
|---|---|
| `douyin-open-cli` 找不到 | 检查 `%LOCALAPPDATA%\douyin-open-cli\bin` 是否在 PATH；直接用完整路径调用或传 `--add-to-path` 重装 |
| 安装器提示「not installer-managed」 | 换 `-BinDir` / `-SkillsDir`，或用 `-Force` 仅覆盖安装器管理的文件 |
| 分享页没有 `_ROUTER_DATA` | 换移动端 UA 重试、稍后再试；不要改走 `www.douyin.com/video/<ID>` |
| 下载大量 `code 000` | 源站限流，降低并发线程数或改单进程续传，已下载分片保留 |
| Word 生成报错缺图 | 检查 `.workbuddy_cache/<ID>/shots/` 帧数是否与 meta 中的时间索引匹配 |
| 视频目录出现 `.miora` | 预览面板生成的媒体索引文件，移到 `.workbuddy_cache/`，交付时不要展示 `.mp4` |
| macOS 弹「未设定用来打开 URL bytedance[:]//dispatch_message/」 | 点「取消」不绑定 App；不要打开任何自定义协议，把纯数字 ID 或 `https://v.douyin.com/...` 短链发给智能体，脚本会自动清洗分享文案 |
