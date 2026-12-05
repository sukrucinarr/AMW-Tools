# 参数与凭证

## 本机填写 Cookie

用户以自己的账号在浏览器登录抖音，打开开发者工具 Network 面板，刷新页面，选择发往抖音的请求，复制 Request Headers 中 Cookie 字段的完整值。不要用 `document.cookie`，它无法取得 HttpOnly 字段。

生成空模板：

```powershell
python -X utf8 '<skill目录>/scripts/dy.py' --init-cookie
```

用户在本机打开命令返回的文件，将值填写为 JSON 的 `cookie` 字符串。也可指定其他路径：

```powershell
python -X utf8 '<skill目录>/scripts/dy.py' --init-cookie --cookie-file '<Cookie文件绝对路径>'
```

模板不会覆盖已有文件。验证时仅报告已配置、缺失、为空或格式错误，不把 Cookie 回显到工具输出。过期后由用户重新登录并在原文件更新。

## 命令

```powershell
python -X utf8 '<skill目录>/scripts/dy.py' '<用户输入>' -o '<输出目录>' --json --wait 0
python -X utf8 '<skill目录>/scripts/dy.py' '<目标1>' '<目标2>' -o '<输出目录>' --json --wait 0
```

| 参数 | 用途 |
|---|---|
| `-o, --out` | 输出目录；skill 调用时显式指定绝对路径 |
| `--json` | 输出结构化结果 |
| `--cookie-file` | 本地 Cookie JSON 路径 |
| `--no-cookie` | 匿名模式 |
| `--init-cookie` | 生成空 Cookie 模板并退出 |
| `--force` | 重新下载已存在的视频 |
| `--proxy` | 显式指定代理 |
| `--wait` | 退避等待预算，原程序默认 45 秒；skill 首次调用用 0，避免自动反复请求 |
| `--version` | 程序版本 |

`--wait 0` 关闭退避重试，但不限制单次网络超时。短链请求最长 30 秒，视频读取超时为 90 秒，失败还可能尝试候选链接。

结果含顶层 `ok`、成功数 `count`、逐条 `items`。视频条目含 `file`、`bytes`，ffprobe 可用时含尺寸和时长；图文条目含 `dir`、`files`、已下载张数 `count`；失败条目含 `input` 和 `error`。

## 失败处理

- 风控、Argus 壳页或验证码：停止本轮，告知用户可在 5–10 分钟后自行发起重试，检查本地 Cookie 是否过期；不自动安排重试。
- 私密、删除、仅粉丝可见：说明无法取得，不尝试绕过访问限制。
- 图片少于预期：说明当前程序仅识别 JPEG，图集可能不完整。
- 低于 1080p：按实际分辨率报告，链接参数不等于实际画质。
- JSON 格式错误或空 Cookie：让用户本机修正；不把凭证放进命令行。

## 来源

程序来自用户上传的 `dy-downloader.zip`，原程序标记 dy 1.3。未附授权文件，保持为用户本地使用，不据此宣称具有公开再分发许可。保留了 Windows `scripts/dy.cmd` 入口。封装没有验证当前抖音线上解析成功率。
