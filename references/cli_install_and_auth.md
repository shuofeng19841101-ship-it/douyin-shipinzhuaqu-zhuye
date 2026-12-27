# douyin-open-cli 安装、导入与认证

> 适用时机：本 Skill 流程第 1 步；用户明确要求安装抖音 CLI、导入配套 Skill、检查登录态或扫码授权时。

## 目录
- [1. 快速检测：已有则跳过安装](#1-快速检测已有则跳过安装)
- [2. 未安装时：官方安装与 Skill 导入](#2-未安装时官方安装与-skill-导入)
- [3. 认证状态与扫码登录（Agent 非阻塞流程）](#3-认证状态与扫码登录agent-非阻塞流程)
- [4. 能力边界与常见坑](#4-能力边界与常见坑)

## 1. 快速检测：已有则跳过安装

先运行本 Skill 自带的引导脚本（跨 Windows/macOS/Linux，纯标准库，不会误输出 open_id 或 token）：

```powershell
python "<本skill目录>/scripts/cli_bootstrap.py" --skills-dir "<当前智能体的用户skills目录>" --check-only
```

参数说明：
- `--skills-dir`：当前运行智能体的用户技能目录。例如豆包办公 Windows 环境通常是 `<workspace>/.user_skills`（由宿主注入的 `skill-roots` 中 `scope="user"` 的路径决定）；通用 Agent 常为 `~/.agents/skills`。不确定时先检查宿主声明的 skill roots，不要盲猜固定目录。
- 脚本判断逻辑：
  - 在 PATH、`%LOCALAPPDATA%\douyin-open-cli\bin\douyin-open-cli.exe`（Windows）或 `~/.local/bin/douyin-open-cli`（macOS/Linux）找到二进制且 `--version` 可执行 → **跳过安装**（`skipped_install: true`），绝不因票据过期而重装。
  - 已有二进制但 `--skills-dir/douyin-open-cli/SKILL.md` 不存在 → 自动从默认 Skill 位置（如 `~/.agents/skills/douyin-open-cli`）复制导入配套 Skill，不重装二进制；找不到来源时只报告 `companion_skill_path`，不覆盖宿主自维护的同名 Skill。
  - 找不到二进制 → 去掉 `--check-only` 再执行脚本完成安装（见下节）。

全程固定使用脚本返回的 `cli_path`（完整可执行文件路径），不因为当前终端 PATH 未刷新而切换到另一份安装。Windows PowerShell 调用完整路径用 `& "<cli_path>" ...`；在 Python 脚本中用 `subprocess.run([cli_path, ...], shell=False)` 数组传参。

## 2. 未安装时：官方安装与 Skill 导入

### 自动安装（推荐）
去掉 `--check-only` 运行脚本：
```powershell
python "<本skill目录>/scripts/cli_bootstrap.py" --skills-dir "<当前智能体的用户skills目录>"
```
脚本内部行为：
- Windows：下载 `https://lf-aihub.douyinpic.com/obj/developer/douyin-open-cli/install.ps1`，执行
  `powershell -NoProfile -ExecutionPolicy Bypass -File install.ps1 -AddToPath -SkillsDir <skills_dir>`。
- macOS / Linux：下载同前缀 `install.sh`，执行 `sh install.sh --skills-dir <skills_dir>`。
- 官方默认位置：二进制 `%LOCALAPPDATA%\douyin-open-cli\bin`（Win）或 `~/.local/bin`（mac/Linux）；配套 Skill 默认 `%USERPROFILE%\.agents\skills\douyin-open-cli`，用 `-SkillsDir`（Win）或 `--skills-dir`（mac/Linux）导入到当前智能体实际使用的 skills 目录。

### 手动兜底（脚本被拦截或策略禁用时）
1. 查最新版本：`GET https://open.douyin.com/api/douyin/v1/cli/version/`。
2. 从可信 CDN 前缀 `https://lf-aihub.douyinpic.com/obj/developer/douyin-open-cli/` 下载对应版本、架构的 ZIP 与 `SHA256SUMS-<version>`，核对 SHA256 一致后再解压（校验不过绝不运行）。
3. 验证解压出的可执行文件 `--version` 正常，放入默认 bin 目录。
4. 把压缩包内 `skills/douyin-open-cli/` 整个目录复制到当前智能体的用户 skills 目录下（若目标已有用户自维护的同名 Skill，先确认来源再决定，不静默覆盖）。
5. 官方安装指南原文：`https://lf-aihub.douyinpic.com/obj/developer/douyin-open-cli/douyin-open-cli-installation-guide.md`（网络可用时用 web_fetch 重读最新版）。

## 3. 认证状态与扫码登录（Agent 非阻塞流程）

先用导入后的 `douyin-open-cli` Skill 说明为准（若已导入，读取 `<skills_dir>/douyin-open-cli/SKILL.md` 与 `references/auth.md`），核心规则：

1. **票据过期 ≠ 未安装，也不直接重登**：`auth status` 仅查本地票据不发起续期。若返回 `token_expired: true` 或 `credential_status: "expired"`，且所需 scope 已覆盖，先运行一次业务命令（如查询本人作品列表 `video list`），CLI 会在请求前自动续期一次。只有业务返回 `AUTH_REQUIRED`（或本地完全无票据 `token_missing`）才进入扫码登录。`AUTH_REFRESH_FAILED` 多为网络临时故障，稍后重试。本 Skill 下载他人公开视频不依赖 CLI 业务票据，可告知用户稍后需要查本人作品时再扫码，不阻塞下载主线。
2. **非阻塞发码**（固定同一 `cli_path`）：
   `& "<cli_path>" auth login --begin`
   - `data.status == "success"`：复用了已有有效票据，无需展示二维码，直接完成。
   - `data.status == "pending"`：记下 `data.qr_image_path`、`data.expires_at`、`data.retry_after_seconds`。
3. **展示二维码 + 使用说明**：在**同一条发给用户的消息正文**中：
   - 附上官方提示文案（或自然等效表述）：“请用抖音「扫一扫」扫描下方二维码，完成登录。在使用前请阅读 [CLI使用说明](https://lf3-cdn-tos.draftstatic.com/obj/ies-hotsoon-draft/microapp/86028a46-aa98-44d8-96eb-7b6add11cbe9.html) 并知悉可能风险，完成后回复「已确认」，我会核对登录结果。”
   - 立即展示本次 `qr_image_path` 指向的 PNG：**优先遵循当前宿主 system 的媒体交付规则**（如宿主规定图片必须走 `<RichMediaCard>{"refs":["<PNG绝对路径>"]}</RichMediaCard>` 且禁止普通 Markdown 图片语法，则严格用 `<RichMediaCard>`；若宿主明确按 `douyin-open-cli` skill 原 Markdown 本地图规则渲染则用该格式）。切勿只输出本地路径文字或只自己 Read 图片而不发给用户——那等于没展示。
   - 若宿主无法渲染本地图片：不要重复发码；可给出返回中的 `verification_url`（如有）并说明二维码图片未能展示，或提供真实本地路径请同机用户双击打开。用户也可选择打开路径后用系统看图工具扫码。
4. **等待确认后检查完成**：必须等用户回复“已确认”（或明确表示已扫码授权）后，再串行调用：
   `& "<cli_path>" auth login --complete`
   - 间隔参考返回的 `retry_after_seconds`，不并发轮询、不重复 `--begin` 请码、不因用户催一下就连刷多次。
   - 返回仍 `pending`：如实告知“还没查到授权完成”，请用户确认是否已在手机端点击「确认授权」；二维码过期（超 `expires_at`）才用 `--begin --force` 重新发码并重新走展示流程。
   - 返回成功后才宣布登录成功。成功后旧二维码路径可能已清理，不再引用。
5. **严禁**：
   - 未经用户明确要求执行 `auth logout`、清空凭据或删除密钥。
   - 打印、记录或分享 token、私钥、完整认证请求或 `open_id`。
   - 调用 `--debug-unsafe`。

## 4. 能力边界与常见坑

- **只能查“自己”的作品**：`video list`、`video text`、`user favorites` 等 OpenAPI 依赖用户本人授权 scope。查询**他人**作品文本会返回 `err_no=28001007`（无权限），这是服务端业务限制，**不要重试或换参数硬查**。他人作品一律走本 Skill 的公开分享页解析下载 + MediaKit 本地音频 ASR 流程。
- **Windows PowerShell 传参**：
  - 复杂 JSON 不要内联在 PowerShell 双引号里（引号会被剥掉）；用 Python 写无 BOM UTF-8 文件后传 `--data "@C:/path/req.json"` 或 `--data @C:\path\req.json`（用 Python `subprocess` 数组传参最稳）。
  - 命令默认输出 JSON，按返回 JSON 的真实字段判断业务状态；升级提示出现在 stderr 不算业务失败。
- **更多子命令**：以当前安装版本的 `& "<cli_path>" --help` 和 `& "<cli_path>" help <子命令>` 实时输出为准。
