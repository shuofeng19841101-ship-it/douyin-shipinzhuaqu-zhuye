# 从抖音 App / 网页导出主播主页作品清单

抖音 App 没有「一键导出他人作品清单」的官方按钮。按场景选择以下路径，产出的链接（整段分享文案、`v.douyin.com` 短链、`douyin.com/video/<数字ID>` 均可）交给 `run_one.py` 即可。

## macOS / 苹果电脑：自定义协议弹窗处理

若在 Mac 上看到「未设定用来打开 URL bytedance[:]//dispatch_message/ 的应用程序」：

- 点「**取消**」即可，**不要**点「选取应用程序」去绑定任何 App。这是字节系 App 内嵌 WebView 的 JSBridge 协议，与视频地址无关。
- 不要在聊天、文档或清单里裸写或点击 bytedance[:]//、douyin[:]//、snssdk*::// 等非 HTTP(S) 协议。
- 把抖音 App 复制的整段分享文案直接发给智能体即可：`common.strip_custom_schemes()` 会自动剔除这些片段，只保留 HTTPS 链接与数字作品 ID，无需手动清理。
- Mac 上的作品采集与播放源解析只走 `curl` / Python 的标准 HTTPS 请求，或用 Safari / Chrome 打开抖音网页，避免由字节系客户端 WebView 唤起该协议。

## A · App 内逐条复制（零门槛）

1. 打开主播主页 → 点进某条作品 → 右下角「分享」→「复制链接」。
2. 粘贴到手机备忘录或微信「文件传输助手」，继续下一条。
3. 主页按时间倒序，从最新往下滑，对照主页「作品总数」核对条数，注意置顶与图文。
4. 全部粘贴完一次性发给智能体，自动提取链接并生成清单。

## B · 电脑浏览器登录 + 控制台提取（推荐，免费）

1. 电脑浏览器打开 `https://www.douyin.com` 并**扫码登录**；不登录会被弹窗挡住、作品加载不全。
2. 进入主播主页（App「分享主页 → 复制链接」发到电脑打开，或搜索主播昵称）。
3. 一直向下滚动到「没有更多作品」。若默认「全部」视图只加载约 66 条，用页面右上角「日期筛选」按年份分别切换并逐屏滚动，可补全历史作品。
4. 按 `Ctrl + Shift + I` 打开开发者工具 → 点「Console / 控制台」→ 点击下方 `>` 输入行，粘贴并回车：

```js
const ids = new Set();
document.querySelectorAll('a[href]').forEach(a => {
  const m = a.href.match(/douyin\.com\/(?:video|note)\/(\d{15,})/);
  if (m) ids.add(m[1]);
});
const list = [...ids].map(id => 'https://www.douyin.com/video/' + id);
console.log('找到', list.length, '条');
copy(list.join('\n'));
```

5. 控制台打印条数，清单已复制到剪贴板，粘贴进 TXT 即可。

**F12 打不开的常见原因与替代**
- 笔记本通常需 `Fn + F12`；直接改用 `Ctrl + Shift + I`（开发者工具）或 `Ctrl + Shift + J`（控制台），不受功能键影响。
- macOS 用 `Command + Option + I`（开发者工具）或 `Command + Option + J`（控制台）；若控制台禁止粘贴，先输入 `allow pasting` 回车再粘贴。
- 鼠标：网页空白处右键 →「检查」；或浏览器右上角「…」→「更多工具」→「开发者工具」。
- 确认焦点在网页内容区，而不是聊天输入框；公司/家长控制策略可能禁用开发者工具，换 Chrome/Edge 窗口再试。
- Chrome 提示 `Don't paste code into the DevTools Console...` 时，先手动输入 `allow pasting` 回车，再重新粘贴脚本。

**若脚本返回 0 条**：改走「Network / 网络 → 筛选 `aweme/post` → 滚动几屏 → 右键该请求『保存响应为 JSON』」，把 JSON 发给智能体解析。

## C · 内置浏览器代操作（用户无需 F12）

有浏览器控制能力时，直接打开 `https://www.douyin.com/user/<sec_uid>`，逐屏读取可见 DOM 中的作品卡片链接与标题。遇到身份验证弹窗时，短信验证码涉及账号安全，必须由用户本人输入，智能体不代填。验证完成后按年份分段滚动收集，并调用 `catalog.py` 生成清单。

## D · 第三方主页解析工具（最省事，注意安全）

把主页分享文字粘进现成的抖音作品导出工具或浏览器插件，可导出 CSV / 链接表。此类工具常需扫码登录或传 Cookie，注意账号安全与费用，智能体不代替登录。

## 已知限制

- 开放平台 `douyin-open-cli video list` 只能查询登录账号自己的作品，无法枚举他人主页。
- 主页公开列表可能少于「作品总数」（差额多为私密/仅自己可见），以网页端实际枚举结果为准，并在清单中如实说明。
- 图文 note 与视频在链接路径上分别为 `/note/<ID>` 与 `/video/<ID>`；视频拆解流水线只处理视频，图文在清单中标注「图文(跳过)」。
