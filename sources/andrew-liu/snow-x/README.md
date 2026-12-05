<div align="center">

<img src="docs/images/logo.svg" alt="戴蓝帽、系橙围巾的像素雪人" width="64" height="64" />

# snow-x

**面向自媒体与创作者的个人 Agent Skill 套件：素材采集、X 爆款短帖与深度长文、雪人 IP 视觉与动态表情包。**

[技能一览](#技能一览) | [快速上手](#快速上手) | [安装与接入](#安装与接入) | [安全与边界](#安全与成本边界) | [仓库结构](#仓库结构) | [License](#开源协议)

[![Release](https://img.shields.io/badge/release-v2.0.0-0078D4?style=flat-square)](#)
[![License: MIT](https://img.shields.io/badge/License-MIT-green.svg?style=flat-square)](LICENSE)
[![Skills CLI](https://img.shields.io/badge/Skills-7%20included-B7410E?style=flat-square)](#技能一览)
[![Agent Native](https://img.shields.io/badge/Agent-Claude%20Code%20%7C%20Codex%20%7C%20Antigravity%20%7C%20Cursor-8A2BE2?style=flat-square)](#安装与接入)
[![Author: X](https://img.shields.io/badge/X-%40xueyu1125-1DA1F2?style=flat-square&logo=x&logoColor=white)](https://x.com/xueyu1125)

</div>

**What it is:** 一套为 Claude Code、Codex CLI、Antigravity、Cursor 等 AI Agent 深度定制的内容生产全流程 Skill 套件。围绕「素材采集 → 文本创作 → 视觉包装」三大环节封装了 7 个独立子技能，内置 189 条短帖与 358 篇中文长文实证规律、卡兹克式叙事推进引擎、固定像素雪人母版资产，以及多路径视频字幕和动态 GIF 合成脚本。

**What it is not:** 既不是一个批量制造劣质营销号内容的自动化爬虫外挂，也不是泛滥的 AI 套话生成器。所有文本技能强制执行材料门禁与去 AI 味审校；视频与表情包脚本均采用本地隔离存储；生图与第三方模型遵循严格的人工授权与预算确认闸门。

---

## Features

- **X 短长双引擎创作.** `snow-x-boom` 拆解 189 条爆款推文，按单一核心指标（浏览/收藏/回复）交付 3 版不同主钩子的短帖，强制正文无句号、无冗余 emoji 并支持 Quote Tweet 与拼图规范；`snow-x-article` 规范 Hexo Markdown 输出，保护 X 卡片 `preview_text` 黄金位，在正文中就地放置提示词与决策表。
- **卡兹克式实证叙事与去 AI 味.** 长文写作内置「开题五问」材料先行门禁，严禁无经历虚构伤口；多案例编排引入喜剧「升三番」（常规预期 → 实战翻车 → 脑洞极限）；正文 70% 处价值升维并以慢镜头断裂收束；全面封杀翻案腔（`不是…而是…`）、路标词（`说白了`、`这意味着`）与破折号 `——`。
- **固定像素雪人 IP 母版打包.** `snow-show` 与 `snow-image` 内置权威母版 `snowman-master.png` 与 `snowman-model-sheet.png`。封面采用方块世界风格（5:2 文章横幅 / 16:9 视频封面），雪人固定右侧站位；正文配图采用纯白底稀疏手绘，单图解释单一核心观点。
- **单参考图做独立循环表情包.** `snow-meme` 仅需一张人物/宠物/卡通参考图，规划 16 张不同动作的中文动态 GIF（支持先试产 3 张预览确认）；内置中文字体、色键去背与多帧循环合成脚本，并导出微信表情平台提交规格（240×240 GIF + 120×120 PNG）。
- **B站 5 路径字幕提取与笔记.** `snow-bilibili-summary` 包含 WBI 签名，按 `wbi/v2` → `player/v2` → `dm/view` 弹幕接口 → `yt-dlp` → `Faster Whisper` 本地 ASR 顺序逐层兜底提取字幕与热门评论，支持按播放、最新、弹幕多维度关键词批量检索分析。
- **抖音分享链接单作品隔离下载.** `snow-douyin` 接收包含 19 位 ID 的混合分享文案，自动解析无水印视频流或原图集。Cookie 保存于本地用户目录并做域名限定隔离，遇到风控壳页即时熔断。
- **单技能独立自包含.** 每个目录均带有标准 `SKILL.md`，可作为独立 Skill 随装随用；大型知识库在 `references/` 中按需渐进式加载，不污染上下文。

---

## 技能一览

| 技能 | 类别 | 能帮你做什么 | 运行依赖 |
| :--- | :--- | :--- | :--- |
| [`snow-x-boom`](snow-x-boom/) | 文本创作 | X 爆款短帖 3 版本生成、推文反向拆解、Quote Tweet 规范与 1080p 拼图 | 纯文档，按需读取 5 份参考库；链接抓取可选 `api.fxtwitter.com` |
| [`snow-x-article`](snow-x-article/) | 文本创作 | 深度长文写作、开题五问、升三番递进、50分制去 AI 味与 Hexo Markdown 输出 | 完全自包含单文件 Skill，零外部依赖 |
| [`snow-show`](snow-show/) | 视觉生产 | 方块世界风格文章封面（5:2）与视频封面（16:9），固定右侧像素雪人 | 纯文档 + 随包母版 PNG；生图调用宿主环境图像工具 |
| [`snow-image`](snow-image/) | 视觉生产 | 纯白手绘风雪人正文配图、shot list 规划与单图生成 | 纯文档 + 随包母版 PNG；生图调用宿主环境图像工具 |
| [`snow-meme`](snow-meme/README.md) | 视觉生产 | 一张参考图制作 16 张同角色中文动态 GIF 表情包（先试产 3 张，支持微信规格） | Python 3.10+、Pillow、NumPy；支持本地直出、精灵图与补动路线 |
| [`snow-bilibili-summary`](snow-bilibili-summary/README.md) | 素材采集 | B站视频关键词检索、5 路径字幕/ASR 提取、热门评论抓取与结构化笔记总结 | Python 3.8+、`requests`、`yt-dlp`；本地转写可选 `ffmpeg` / `faster-whisper` |
| [`snow-douyin`](snow-douyin/) | 素材采集 | 抖音分享文案提取作品链接/ID，单条视频与 JPEG 图集隔离下载 | Python 3.10+、`requests`（可选 `ffprobe`）；自备本机登录 Cookie |

---

## 快速上手

安装完成后，在任意支持 Skill 的客户端对话框中直接用自然语言或显式指令唤起：

```text
# 1. 撰写冲收藏的 X 短推
@command://snow-x-boom 我整理了 5 个最近实测好用的开源终端 AI 工具（附 GitHub 地址与场景），写 3 版冲收藏的推文。

# 2. 撰写去 AI 味的深度长文
@command://snow-x-article 把这份排查 Docker 内存泄漏的零散笔记整理成一篇去 AI 味的 Hexo 规范 X 长文，先给我大纲确认。

# 3. 设计方块世界雪人封面
/snow-show 根据这篇长文帮我画一张 5:2 横向方块世界雪人封面，保留原标题不要改字。

# 4. 参考图生成动态 GIF 表情包
/snow-meme 根据 /path/cat.png 做一套 16 张同角色中文动态 GIF 表情包，先给我试产前 3 张预览。

# 5. 抓取并拆解视频素材
请用 snow-bilibili-summary 提取并总结这个 B站视频的核心要点：https://www.bilibili.com/video/BVxxxxxx/
```

---

## 安装与接入

### 方式一：Skills CLI 一键安装（推荐）

在支持 `npx skills` 的环境中，一键全局安装仓库内全部 7 个技能，或按需挑选指定子集：

```bash
# 全量安装全部 7 个技能
npx skills add Andrew-liu/snow-x -g

# 或按需安装单个技能
npx skills add Andrew-liu/snow-x -s snow-x-boom -g
npx skills add Andrew-liu/snow-x -s snow-x-article -g
npx skills add Andrew-liu/snow-x -s snow-show -g
npx skills add Andrew-liu/snow-x -s snow-image -g
npx skills add Andrew-liu/snow-x -s snow-meme -g
npx skills add Andrew-liu/snow-x -s snow-bilibili-summary -g
npx skills add Andrew-liu/snow-x -s snow-douyin -g
```

### 方式二：手动克隆与软链接

克隆本仓库后，将需要的技能子目录复制或软链接至对应 Agent 的技能目录：
- **Claude Code**: `~/.claude/skills/`
- **Codex CLI / 通用 Agent**: `~/.agents/skills/` 或 `~/.codex/skills/`
- **Antigravity**: `~/.gemini/config/skills/`

```bash
git clone https://github.com/Andrew-liu/snow-x.git
```

### 脚本技能环境依赖

仓库内 3 个带有 Python 本地处理脚本的技能，首次使用前需安装轻量依赖：
- `snow-meme`: `pip install -r snow-meme/requirements.txt`（Pillow, NumPy）
- `snow-douyin`: `pip install -r snow-douyin/scripts/requirements.txt`（`requests`）
- `snow-bilibili-summary`: 执行 `bash snow-bilibili-summary/scripts/setup.sh`（`requests`, `yt-dlp`，可选 `faster-whisper`）

---

## 安全与成本边界

- **Cookie 与敏感凭据隔离**：`snow-bilibili-summary` 的 `cookies.txt` 与 `snow-douyin` 的 `cookie.json` 均保存在本机用户数据目录（Windows: `%LOCALAPPDATA%/snow-douyin/`，其余系统: `~/.config/snow-douyin/`），`.gitignore` 已全局排除，严禁将个人鉴权凭据带入仓库或对话日志。
- **生图与付费 API 授权闸门**：`snow-meme` 调用外部商业生图模型前，强制先执行 `generate --dry-run` 显示预估费用与调用批次，未带 `--allow-paid` 或未经用户明确确认前坚决不发起扣费调用。
- **公开性门禁与真实性**：`snow-x-article` 输出前逐行扫描，拦截 `C:\`、`D:/`、`G:/` 等本机盘符及未公开文件路径；`snow-x-boom` 严禁凭空编造第一人称收益或账单；所有长文结论均遵循材料真实原则。
- **无官方附属声明**：本项目由个人独立维护，与 X Corp.、Bilibili、抖音及腾讯官方无任何商业附属或背书关系。

---

## 仓库结构

```text
snow-x/
├── snow-x-boom/                 # X/Twitter 中文短帖爆款生成、Quote Tweet 规范与反向拆解
│   ├── SKILL.md
│   └── references/              # post-types / hooks / endings / sentence-bank / source-notes
├── snow-x-article/              # X 长文写作、开题五问、升三番递进、50分去 AI 味与 Hexo 输出
│   └── SKILL.md
├── snow-show/                   # 方块世界风格雪人 IP 系列封面（5:2 文章 / 16:9 视频）
│   ├── SKILL.md
│   ├── assets/                  # snowman-master.png、snowman-model-sheet.png
│   └── references/              # character-guide、cover-blueprint、block-world/
├── snow-image/                  # 纯白手绘风格雪人 IP 正文观点配图（16:9）
│   ├── SKILL.md
│   ├── assets/                  # snowman-master.png、snowman-model-sheet.png
│   └── references/              # visual-dna、character-guide、prompt-template、qa-checklist
├── snow-meme/                   # 参考图制作 16 张同角色中文动态 GIF 表情包
│   ├── SKILL.md / README.md
│   ├── assets/                  # 示例动图集、ZCOOLKuaiLe-Regular 字体
│   ├── references/              # commands、providers、quality
│   └── scripts/                 # snow_meme.py、meme_pack.py、dense_frames.py
├── snow-bilibili-summary/       # B站视频关键词搜索、5 路径字幕/ASR 提取与结构化笔记
│   ├── SKILL.md / README.md
│   └── scripts/                 # video_extractor.py、asr_bilibili.py、setup.sh
├── snow-douyin/                 # 抖音单条视频/图文下载（域名隔离 Cookie jar）
│   ├── SKILL.md
│   ├── references/usage.md
│   └── scripts/                 # dy.py、dy.cmd、requirements.txt
├── docs/images/                 # README 像素雪人图标（logo.svg）
├── .gitattributes               # 跨平台换行符规范
├── .gitignore                   # 忽略临时输出、Cookie、凭证与依赖缓存
├── LICENSE                      # MIT 开源协议
└── README.md                    # 套件总览文档（参考 colab-playground 风格重构）
```

---

## 开源协议

本项目主体采用 [MIT License](LICENSE) 开源；其中子模块附带的字体及外部组件声明分别参见 [`snow-meme/THIRD_PARTY_NOTICES.md`](snow-meme/THIRD_PARTY_NOTICES.md) 与 [`snow-douyin/references/usage.md`](snow-douyin/references/usage.md)。
