# douyin-shipinzhuaqu

抖音视频抓取与声画拆解全流程 Skill：下载抖音公开作品原视频，提取并校对语音逐字稿，拆解动画分镜与语音风格，整理为规范 Word，并按目标文件夹（如桌面「秋芝2046」）内已有子文件夹自动归集视频与文档。

## 主要能力

- **douyin-open-cli 引导**：检测/按需安装/导入 `douyin-open-cli` 及配套 Skill（已有二进制自动跳过安装），支持扫码登录引导（`auth login --begin` / `--complete`）。
- **公开作品下载**：支持分享口令/短链解析，多候选 CDN 探测、HTTP Range 分片断点续传与 ffmpeg 解码校验（查他人作品无需 CLI 登录态；`douyin-open-cli video text` 仅适用于本人作品）。
- **逐字稿提取与校对**：MediaKit `asr-subtitles` 语音转写 + 本地 OpenCV 硬字幕裁剪条核对，按精确 `start_time` 修正、字符守恒校验并插入无口播说明。
- **分镜与语音风格拆解**：总览抽帧 + 三联分镜图（先出图核对再写定稿描述）；多模态听音（音色/BGM/音效）+ 语速停顿统计 + EBU R128 响度实测。
- **Word 与自动归集**：封面、动态 TOC、页码规范、表格跨页表头、分镜防撕裂、悬挂缩进逐字稿；自动探测目标根目录下的视频/逐字稿子目录并贴合已有命名规范，默认防覆盖。

## 安装方法

将整个仓库目录（含 `SKILL.md`）复制到所用 Agent 的用户技能目录，目录名保持 `douyin-shipinzhuaqu`：

- 豆包办公（Windows）：`<workspace>/.user_skills/douyin-shipinzhuaqu`
- 通用 Agent：`~/.agents/skills/douyin-shipinzhuaqu`

安装后脚本依赖会自动按需使用；也可手动准备：

```bash
python -m pip install requests pillow python-docx opencv-python-headless imageio-ffmpeg
```

可选工具：`ffmpeg`（自动查找 PATH 与 `imageio-ffmpeg`）、`douyin-open-cli`（Skill 内置自动检测与安装）、`mediakit-cli`（调用 MediaKit 时需先加载对应 `byted-mediakit-*` Skill 规则）。

## 触发示例

> 用 douyin-shipinzhuaqu 把这个抖音视频下载下来，逐字稿、动画分镜、语音风格都拆解出来，整理成 Word 放到桌面的「秋芝2046」里，视频和逐字稿按文件夹自动归集。
