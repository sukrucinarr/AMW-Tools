---
name: snow-meme
description: 根据人物、宠物或卡通参考图规划并制作独立的中文动态 GIF 表情。用于“照片做表情包”“同一个角色做一套动图”“微信表情包”等请求。默认一套 16 张，先试产 3 张。支持带参考图直出 GIF，也支持带参考图生成帧图后合成。
---

# Snow Meme · 参考图变动态表情包

**每个表情单独导出一张 GIF，默认播一遍，每遍至少 2.4 秒。** 保留用户上传的角色，从起势演到表情最能传达意思的姿势，并停在那个姿势上。例如点赞时，让笑容和竖起的拇指一起留在最后一帧。

## 使用前

1. 定位本 Skill 的绝对路径，以下用 `<SKILL_DIR>` 表示。所有脚本、字体和许可证均在本目录内，不依赖仓库中的其他 Skill；工作产物写到用户指定的新目录，不写入 Skill 安装目录。
2. Python 3.10+；在独立环境安装 `python -m pip install -r "<SKILL_DIR>/requirements.txt"`。已有环境可先检测 Pillow、NumPy；不要擅改系统 Python。
3. Claude Code / Codex **不保证有生图工具**。先看宿主实际提供了什么，再读 [宿主与生图接入](references/providers.md)。有视觉理解不等于有生图能力；不要编造工具名或假装已生成。
4. 生图／重生前说明提供商、会发送的素材、最多请求数和费用，取得授权再调用。密钥仅走环境变量。没有生图能力时交付计划、逐张提示词和导入命令，注明生成状态。

## 强制流程

### 1. 读图，锁定角色与用途

- 获取可读的本地参考图。只有上传附件而脚本拿不到路径时，先用宿主支持的附件保存机制落盘；拿不到图片就索要，不用文字冒充参考图。
- 看清头型／脸型、毛发、服装、主色、配件、线条、比例和禁止变化项。把这些写成简短角色卡，传给 `--subject`。视觉能力不可用时请用户补充特征；不要声称看过图。
- 默认用内置的 16 张通用表情做自用包。微信投稿套装用 16 或 24 张，超出通用套装的动作和文案先与用户确认。自用也可设 `--mode self_use --count N`（N ≥ 3）。
- 肖像与角色须有使用权；不要保证微信上架通过。参考图中若有纯洋红 `#FF00FF` 的主体细节，先告知色键会误删，应更换角色配色／采用可清理背景再试。

### 2. 规划独立动作，不调用付费 API

- 先列出名称、中文配文、使用场景、具体动作和最后要保留的姿势。通用套装按内置顺序使用，用户另有指定时按用户清单。相同动作的不同文案也分别生成。
- 文案短、易读，可换行。需要无字时将 `text` 设为空字符串。中文由本地字体排版，所有生图提示词都要求不画字。
- 提供商和模型已开放带参考图的 GIF 编辑时，选 `--source-mode native_gif`。每个动作都用同一张参考图直出一个无字 GIF。外部工具已根据参考图生成的无字 GIF 也可导入。
- 否则用 `dense_frames`。每个动作都带同一张参考图生成一张 2×4 PNG，用 8 帧演完一个动作，最后两帧保持动作结果；明确要求无缝循环时才设计回程。也可显式选 `--source-mode keyposes` 生成 2×2 四个关键姿势，再本地补动。每个计划使用一种素材格式。
- 使用通用套装可直接初始化。定制时将规划写成 JSON 数组传 `--entries`，字段见 [命令手册](references/commands.md)。初始化只复制参考图并写计划，不联网。
- 用户指定播放次数或节奏时，用 `init --play-count` 和 `--min-duration-ms` 写入计划。已有素材可直接修改计划中的播放参数并重建预览，无需重新生图。

```bash
python "<SKILL_DIR>/scripts/snow_meme.py" init --reference "/path/reference.png" --output "/path/my-pack" --name "我的表情包" --subject "角色特征与不可变项"
```

检查产出的 `plan.json`：`items` 和一一对应的 `image_prompts`。若修改文案或动作，也同步调整该条 prompt；脚本会将旧素材标记为过期。不要把命令输出里的路径当成已生成图片。

### 3. 只试产前 3 张

- 两条路线每次实际附带工作目录的 `reference.png`，加对应的 `image_prompts[i]`。宿主缺少带图生成能力时，使用支持图像输入的提供商或导入外部素材。
- 宿主／外部工具的素材逐张用 `accept` 登记。API 先用 `generate --dry-run` 检查请求数、接口和参考图发送情况，授权后再用 `generate --allow-paid`。默认只处理前 3 项，有效素材会跳过。
- 本地构建预览：

```bash
python "<SKILL_DIR>/scripts/snow_meme.py" build --plan "/path/my-pack/plan.json" --preview
```

- 向用户展示输出目录的 `preview.html` 和 **3 个独立 GIF**，按 [质量清单](references/quality.md) 目视检查角色、连续性、透明边缘、中文和可发送性。自动 QC 不会识别人脸／角色身份，不能代替目视检查。
- 逐张查看解码后的最后一帧。默认导出会对比实际帧，裁去明显返回起始姿势的尾段。自动选帧有偏差时，在计划的 `end_frames` 中指定要保留到哪一帧，再重建预览。失败时修对应素材。原生 GIF 不可用，或预览角色偏离参考图时，新建帧图计划并重新试产。诊断可用 `--relaxed-preview`，但草稿不能批准量产。**展示三张后等用户确认，再做整套。**

### 4. 用户确认后扩展

只有用户明确认可预览并同意后续生成后，执行：

```bash
python "<SKILL_DIR>/scripts/snow_meme.py" approve-preview --plan "/path/my-pack/plan.json"
python "<SKILL_DIR>/scripts/snow_meme.py" generate --plan "/path/my-pack/plan.json" --all --dry-run
# 再次确认请求预算／额度授权；只有 API 路线需要下行：
python "<SKILL_DIR>/scripts/snow_meme.py" generate --plan "/path/my-pack/plan.json" --all --allow-paid
python "<SKILL_DIR>/scripts/snow_meme.py" build --plan "/path/my-pack/plan.json"
```

宿主生图／手工路线同样先确认，再逐张 `accept` 剩余素材，最后 `build`。每个动作有独立素材。只重试用户授权的失败编号。

### 5. 交付与边界

- 交付构建命令返回的新目录：`named-gifs/`、`wechat-submit/`、`preview.html`、`manifest.json`、`manifest.csv`、`qc_report.json`；既有构建和原始帧图不会被覆盖。微信模式默认输出 240×240 GIF、120×120 缩略图以及封面／图标／横幅，详见质量清单。
- 明确哪些已生成／已通过本地 QC，哪些只完成规划，哪些仍需用户确认／重新生成。不把 QC 通过说成角色一致或平台审核通过。
- 不自动上传微信、不提交审核、不自动发布、不替用户确认权利归属。微信规格和平台规范可能变化，投稿前人工复核最新要求。
- 故障与续跑：先 `status`，再按缺失／过期编号生成或导入；参考图／提示词／素材变化会使对应记录过期，计划变化会使批量批准过期。详见 [命令手册](references/commands.md)。

## 参考

- [命令、计划与恢复](references/commands.md)
- [Claude Code / Codex 与 API 配置](references/providers.md)
- [质量检查与微信素材](references/quality.md)
- [第三方来源与许可证](THIRD_PARTY_NOTICES.md)
