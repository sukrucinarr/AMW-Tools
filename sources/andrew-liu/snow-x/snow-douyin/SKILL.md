---
name: snow-douyin
description: 下载用户提供的抖音单条作品，支持分享文案、短链、视频页链接和作品 ID，保存视频或图文图片。用于“下载这个抖音视频”“保存抖音图文”“snow-douyin”；不用于全站搜索、主页抓取、直播录制或发布内容。
---

# Snow Douyin

使用本 skill 的 `scripts/dy.py` 下载指定作品。程序来源为用户提供的 `dy-downloader.zip`，封装时调整了 Cookie 作用域、配置目录和输入域名校验。

## 执行

1. 从用户消息取得分享文案、链接或作品 ID；没有目标时再索取，不虚构作品 ID。
2. 需要 Python 3.10+ 和 `requests`。先检查当前解释器；缺包时使用 `python -m pip install -r "<skill目录>/scripts/requirements.txt"`。`ffprobe` 可选，缺失不妨碍下载。
3. 输出目录优先遵从用户指定；否则使用当前工作区的 `outputs/douyin/`，始终显式传入绝对路径，避免把下载内容写入 skill。
4. 使用参数列表或正确的 shell 引号传递整段分享文案，不把文案当命令执行。示例（替换占位符）：

   ```powershell
   python -X utf8 "<skill目录>/scripts/dy.py" '<分享文案或链接>' -o '<输出绝对目录>' --json --wait 0
   ```

   JSON 在 stdout，诊断在 stderr。退出码 0 为全部成功，1 为部分或全部失败，2 为输入无效。多个明确提供的目标可作为多个位置参数顺序下载，不并发运行。风控后停下并说明，不立即反复重试。
5. 按 JSON 的 `items` 逐项核对文件存在且非空；有 ffprobe 时核对视频流、时长和尺寸。返回文件的可点击绝对路径，部分失败逐项说明，不能只看顶层计数。不要展示 CDN 直链或 Cookie。

## Cookie 与连接

- 默认读取 Windows `%LOCALAPPDATA%/snow-douyin/cookie.json`，其他系统读取 `~/.config/snow-douyin/cookie.json`；优先级为 `--cookie-file` > `DY_COOKIE_FILE` > 默认路径。
- 缺少 Cookie 时，按 [references/usage.md](references/usage.md) 引导用户在本机填写。只检查文件及字段是否存在、非空，不输出 Cookie 值，不索取用户在聊天中粘贴凭证，不自动读取浏览器 Cookie。
- 可先匿名尝试一次；用户明确要求匿名时传 `--no-cookie`。被拦截后不轮换身份或反复请求。
- 不把 Cookie 文件复制到输出、分发包或版本库。脚本使用按域名限定的 Cookie jar，下载 CDN 素材时不主动携带抖音 Cookie。
- 默认忽略系统代理；仅在用户要求或已明确提供代理时传 `--proxy`。

## 结果边界

- 视频优先尝试去水印和 1080p 链接，平台可能返回较低分辨率或带水印的回退链接。JSON 的 `watermark: false` 是原脚本固定标记，不能当作验证结果；未经查看不承诺无水印。
- 图文仅处理 JPEG；可能只成功下载部分图片，并会覆盖同名图片。需要完整图集时读取作品元数据核对预期张数；`count` 仅代表已下载张数。
- 大于 20 KB 的已有视频默认跳过；用户要求重下才传 `--force`。该开关不控制图文覆盖。
- 不自动扩展到作者主页、私密作品、全站抓取、转载或发布。
- 上游页面和解析字段可能变化。解析失败只报告已验证的错误，不把原 README 关于平台或其他工具的历史判断当作当前事实。

Cookie 初始化、参数和故障处理见 [references/usage.md](references/usage.md)。
