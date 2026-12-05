<div align="center">

# Snow Meme

**给一张参考图，做一套会动的中文表情包。**

保留角色的发型、配色、服装和标志配件，每张表情都有独立动作。<br>
默认 16 张，先试产 3 张，确认后再完成整套。

<p>
  <img alt="Agent Skill" src="https://img.shields.io/badge/Agent-Skill-5366b3?style=flat-square">
  <img alt="Python 3.10+" src="https://img.shields.io/badge/Python-3.10%2B-3776ab?style=flat-square">
  <img alt="Claude Code and Codex" src="https://img.shields.io/badge/Claude%20Code%20%2F%20Codex-ready-00a67e?style=flat-square">
  <img alt="16 animated stickers" src="https://img.shields.io/badge/GIF-16%20stickers-e9a23b?style=flat-square">
  <img alt="MIT License" src="https://img.shields.io/badge/code-MIT-8b5cf6?style=flat-square">
</p>

<p>
  <a href="#效果展示">效果展示</a> ·
  <a href="#安装">安装</a> ·
  <a href="#使用">使用</a> ·
  <a href="#生成流程">生成流程</a> ·
  <a href="#常见问题">常见问题</a>
</p>

<img src="assets/demo/whale-maid-grid.gif" width="720" alt="同一蓝发小鲸女仆的九宫格动态展示，包括忠诚、大笑、躺平、痛哭、点赞、摇屁股、挠头、鼓掌和小丑">

<sub>实际生成的九宫格动图。完整 16 张见下方，每张均可单独发送。</sub>

</div>

## 能做什么

| 能力 | 结果 |
|---|---|
| 用参考图保持角色特征 | 人物、宠物和卡通角色均可作为参考，每次生成都实际附带同一张图片 |
| 每张独立完成一个动作 | 敬礼、鞠躬、大笑、躺平、鼓掌、闪身步等，文案和动作可单独修改 |
| 本地排中文 | 生成时不画字，导出时用随 Skill 附带的中文字体排版，也支持无字表情 |
| 三种生成路线 | 带参考图直出 GIF、8 帧图合成、4 个关键姿势补动 |
| 先预览再扩展 | 先做 3 张检查角色和动作，再继续完整套装 |
| 支持续跑与返工 | 按编号登记素材、跳过有效项，只替换需要重做的表情 |

## 效果展示

这套「小鲸女仆」来自同一张角色三视图。实际使用宿主生图工具生成连续帧，再由本地处理器去背、加字和合成。下方 16 张表情各播一遍，每张 2.4 秒。敬礼停在举手，鞠躬停在低头，「这是好事啊」停在笑着点赞。九宫格也保留各自的结束姿势。

<table>
  <tr>
    <td align="center"><img src="assets/demo/whale-maid/01-loyal.gif" width="160" alt="忠诚，认真敬礼"><br>01 忠诚</td>
    <td align="center"><img src="assets/demo/whale-maid/02-received.gif" width="160" alt="收到，敬礼眨眼"><br>02 收到</td>
    <td align="center"><img src="assets/demo/whale-maid/03-thank-you.gif" width="160" alt="谢谢你，鞠躬"><br>03 谢谢你</td>
    <td align="center"><img src="assets/demo/whale-maid/04-laugh.gif" width="160" alt="笑死我了，大笑"><br>04 笑死我了</td>
  </tr>
  <tr>
    <td align="center"><img src="assets/demo/whale-maid/05-lying-flat.gif" width="160" alt="已躺平"><br>05 已躺平</td>
    <td align="center"><img src="assets/demo/whale-maid/06-thanks-boss.gif" width="160" alt="谢谢老板，合掌鞠躬"><br>06 谢谢老板</td>
    <td align="center"><img src="assets/demo/whale-maid/07-crying.gif" width="160" alt="我已急哭，痛哭"><br>07 我已急哭</td>
    <td align="center"><img src="assets/demo/whale-maid/08-thumbs-up.gif" width="160" alt="你能成大事，竖大拇指"><br>08 你能成大事</td>
  </tr>
  <tr>
    <td align="center"><img src="assets/demo/whale-maid/09-hip-sway.gif" width="160" alt="摇屁股，无配文"><br>09 摇屁股 · 无字</td>
    <td align="center"><img src="assets/demo/whale-maid/10-confused.gif" width="160" alt="懵逼，配文三个问号"><br>10 ？？？</td>
    <td align="center"><img src="assets/demo/whale-maid/11-good-news.gif" width="160" alt="这是好事啊，竖大拇指"><br>11 这是好事啊</td>
    <td align="center"><img src="assets/demo/whale-maid/12-speechless.gif" width="160" alt="靓仔语塞"><br>12 靓仔语塞</td>
  </tr>
  <tr>
    <td align="center"><img src="assets/demo/whale-maid/13-head-scratch.gif" width="160" alt="挠头疑惑，无配文"><br>13 挠头疑惑 · 无字</td>
    <td align="center"><img src="assets/demo/whale-maid/14-applause.gif" width="160" alt="激烈鼓掌"><br>14 激烈鼓掌</td>
    <td align="center"><img src="assets/demo/whale-maid/15-clown.gif" width="160" alt="小丑打扮，无配文"><br>15 小丑打扮 · 无字</td>
    <td align="center"><img src="assets/demo/whale-maid/16-sidestep.gif" width="160" alt="闪身步，无配文"><br>16 闪身步 · 无字</td>
  </tr>
</table>

[查看单张 GIF 文件](assets/demo/whale-maid/)

## 安装

使用 Skills CLI 安装。

```bash
npx skills add Andrew-liu/snow-meme -s snow-meme -g
```

也可以复制完整的 `snow-meme/` 目录。

| 客户端 | 项目级目录 | 用户级目录 |
|---|---|---|
| Claude Code | `.claude/skills/snow-meme/` | `~/.claude/skills/snow-meme/` |
| Codex | `.agents/skills/snow-meme/` | `~/.agents/skills/snow-meme/` |

本地处理器需要 Python 3.10+、Pillow 和 NumPy。建议在独立环境安装。

```bash
python -m venv .venv
# macOS / Linux
source .venv/bin/activate
# Windows PowerShell
.\.venv\Scripts\Activate.ps1

python -m pip install -r "/path/to/snow-meme/requirements.txt"
```

安装后按客户端的 Skill 发现规则重新加载。可用的生图能力取决于宿主工具或已配置的提供商，具体见[接入说明](references/providers.md)。

## 使用

在 Codex 中上传参考图，然后发送。

```text
使用 $snow-meme，用这张参考图做默认 16 张中文动态表情包。
先给我 3 张预览，确认后再继续。
```

Claude Code 可用本地图片路径。

```text
/snow-meme 根据 /path/reference.png 做 16 张动态表情，
保留角色的发型、配色和服装，先试产 3 张。
```

也可以直接指定动作和配文。

```text
使用 snow-meme 做四个表情。
敬礼配“收到”，鞠躬配“谢谢你”，鼓掌配“激烈鼓掌”，
最后一张挠头疑惑，不加字。先让我看前三张。
```

已有满意的预览后，可以说「按这版补齐剩下的表情」。返工时给出编号和修改点，例如「第 14 张拍手幅度再大一点，配文保留」。

## 生成流程

1. **看参考图。** 记录角色的脸型、毛发、配色、服装和标志配件。
2. **确定动作和文案。** 默认使用上方 16 项通用表情，也可提供自定义清单。相同动作配不同文字时分别保留。
3. **试产前三张。** 每次实际传入同一张参考图，并为当前表情生成独立素材。
4. **本地合成和检查。** 去背、加字并导出 GIF。默认播一遍，每遍至少 2.4 秒。打开预览检查动作的起势、峰值和最后停住的姿势，以及边缘和配文。
5. **确认后完成整套。** 生成其余素材，导出单张 GIF、预览页和配套文件。

| 路线 | 参数 | 素材与条件 |
|---|---|---|
| 8 帧图合成，默认 | `dense_frames` | 带参考图生成一张 2 × 4 PNG，切成 8 个连续帧后合成 |
| 关键姿势补动 | `keyposes` | 带参考图生成一张 2 × 2 PNG，本地根据 4 个关键姿势补动 |
| 原生 GIF | `native_gif` | 在 `/images/edits` 中上传参考图并请求 GIF，需提供商和模型开放 GIF 编辑预览 |

可选画风包括 `clean-sticker`、`pixel-art`、`chibi`、`retro-msn`、`office-cartoon` 和 `hand-drawn`。如果要接近原图，在角色说明中写清楚需保留的线条、比例和上色方式。

## 离线命令

以下命令可从任意工作目录执行。所有作品写入新的输出目录。

```bash
# 生成默认 16 项计划，复制参考图
python "/path/to/snow-meme/scripts/snow_meme.py" init \
  --reference "/path/reference.png" \
  --output "/path/my-pack" \
  --name "我的表情包" \
  --subject "角色特征与不可变项"

# 登记宿主工具或外部工具生成的第一张素材
python "/path/to/snow-meme/scripts/snow_meme.py" accept \
  --plan "/path/my-pack/plan.json" --index 1 --image "/path/01-sheet.png"

# 前三项素材全部登记后构建预览
python "/path/to/snow-meme/scripts/snow_meme.py" build \
  --plan "/path/my-pack/plan.json" --preview

# 用户确认后登记批准，继续导入其余素材
python "/path/to/snow-meme/scripts/snow_meme.py" approve-preview \
  --plan "/path/my-pack/plan.json"

# 素材齐全后构建整套
python "/path/to/snow-meme/scripts/snow_meme.py" build \
  --plan "/path/my-pack/plan.json"
```

上面的换行写法适用于 Bash。Windows PowerShell 可把每条命令写成一行。

想让敬礼、鞠躬等动作多停一会儿，可以说「每张至少 3 秒，播一次」，或在 `init` 时加 `--min-duration-ms 3000 --play-count 1`。已有计划可修改 `plan.json` 顶层的 `min_duration_ms` 和 `play_count`，再用原素材构建预览。

定制表情时用 `--entries` 指定 JSON 数组，字段为 `name`、`text`、`keyword`、`scene`、`motion`。无字表情用 `"text": ""`。自用数量可设 `--mode self_use --count N`，微信投稿模式可设 `--mode wechat --count 16` 或 `24`。

API 配置、请求预演、断点恢复和单张返工见[完整命令手册](references/commands.md)及[提供商接入](references/providers.md)。

## 导出文件

```text
builds/pack-<id>/
├── named-gifs/            按表情名保存的独立 GIF
├── wechat-submit/
│   ├── main/              编号版主表情，240 × 240
│   ├── thumbs/            缩略图，120 × 120
│   ├── cover.png          封面，240 × 240
│   ├── icon.png           图标，50 × 50
│   └── banner.png         横幅，750 × 400
├── preview.html           离线动态预览
├── manifest.json
├── manifest.csv
└── qc_report.json
```

当前处理器将主 GIF 控制在 500,000 bytes 内。配套图片尺寸和大小是本地导出设置，投稿前需对照微信表情开放平台的当前要求检查。

## 常见问题

<details>
<summary><b>需要自己配置 API key 吗？</b></summary>

宿主已有生图工具时可直接使用。脚本 API 路线需要配置提供商地址、密钥和模型，并在生成前确认发送的图片与请求费用。也可以手工导入在外部生成的素材。

</details>

<details>
<summary><b>为什么中文要最后再加？</b></summary>

本地字体排版能固定文字内容和位置，也便于只改配文。空字符串会导出无字表情，并把画面空间留给角色。

</details>

<details>
<summary><b>能保持同一个角色吗？</b></summary>

每个表情都使用同一张参考图和角色说明，并检查发型、配色、五官和服装。模型仍可能画偏，前三张预览和后续逐张检查用来发现这些问题。

</details>

<details>
<summary><b>哪些地方会联网？</b></summary>

初始化、导入、字幕排版和 GIF 合成都在本地。调用生图工具或 API 时，会把参考图和提示词发送给相应提供商。API 密钥通过环境变量读取。

</details>

<details>
<summary><b>生成完可以直接上架微信吗？</b></summary>

导出目录提供主表情、缩略图和基础展示素材。正式上架还需要作者账号、专辑资料、角色及作品的权利材料，并通过平台审核。详细质量要求见[质量清单](references/quality.md)。

</details>

## 开发

```bash
python -m pip install -r requirements-dev.txt
python -m pytest -q
python -m ruff check .
python -m mypy
```

测试使用合成帧图、合成 GIF 和本机模拟 HTTP 服务。主入口是 [scripts/snow_meme.py](scripts/snow_meme.py)，Agent 执行规则见 [SKILL.md](SKILL.md)。

## 许可与来源

代码采用 [MIT](LICENSE)。图像处理引擎来自 agent-meme-forge，中文字体采用 SIL Open Font License，完整说明见 [THIRD_PARTY_NOTICES.md](THIRD_PARTY_NOTICES.md)。

演示 GIF 由用户提供的角色参考图生成，使用角色素材时需具备相应权利。
