# 命令、计划与恢复

以下 `<PYTHON>` 是安装了 requirements 的 Python 3.10+，`<SKILL_DIR>` 是 Skill 的绝对路径。均可从任意工作目录执行，不要求仓库根目录。

## 1. 初始化（纯离线）

先由 Agent 按参考图和用途规划 entries JSON 数组，完整数量等于 `--count`；每项字段：

```json
[
  {"name":"收到", "text":"收到！", "keyword":"收到", "scene":"确认消息", "motion":"the same character raises a clear thumbs-up and holds it"},
  {"name":"笑死", "text":"笑不活了", "keyword":"开心", "scene":"回应笑话", "motion":"the same character laughs with shoulders moving and finishes with a broad grin"},
  {"name":"困了", "text":"我先睡了", "keyword":"晚安", "scene":"结束聊天", "motion":"the same character yawns and finishes with eyes closed"}
]
```

此三项示例可用 `--mode self_use --count 3`。默认自用包使用 16 项内置通用表情。微信投稿套装可指定 `--mode wechat`，数量为 16 或 24，也可用 `--entries` 提供完整清单。`name` 必须唯一，无字表情用 `"text": ""`。`--subject` 写从图片观察到的不可变特征。

```bash
<PYTHON> "<SKILL_DIR>/scripts/snow_meme.py" init --reference "/path/cat.jpg" --output "/path/cat-pack" --name "猫猫日常" --subject "白猫、蓝眼、红围巾，保留头身比例和线条"
```

会保存无 EXIF 的 RGBA `reference.png` 和 `plan.json`。目标目录必须为空。默认 `dense_frames` / `2x4`，也可选择 `--source-mode keyposes` / `2x2`。提供商已开放带参考图直出 GIF，或已有按参考图生成的无字动图可导入时，初始化加 `--source-mode native_gif`。

| 播放设置 | 默认值 | 用法 |
| --- | --- | --- |
| `--play-count` | `1` | 总播放遍数。`2` 表示播两遍，`0` 表示无限循环。 |
| `--min-duration-ms` | `2400` | 每遍的最短毫秒数。原本更长的动作保留原速。`0` 表示使用素材或动作模板本身的节奏。 |

已有计划可直接改顶层的 `play_count` 和 `min_duration_ms`。旧计划缺少这两个字段时使用默认值。已登记素材可以复用，修改后重新 `build --preview` 检查节奏，再确认整套。导出清单中 `gif_total_duration_ms` 记录实际每遍时长，`gif_play_count` 记录总播放遍数。

新计划把有限次播放的动作设计成停在结果姿势（`ending_pose` 为 `result`）。初始化选择无限循环时会设计首尾衔接的姿势。播放遍数可在之后单独调整。导出器对实际画面检查明显的回程，裁在动作幅度接近峰值的最后一段。它按像素变化估计，具体手势仍需看末帧。要覆盖自动选帧，在计划顶层填入例如 `"end_frames": {"11": 5}`，再次构建即可。这里的 11 是表情编号，5 是最后保留的帧，均从 1 开始计数。关键姿势模式按本地渲染帧计数。旧计划仍可复用已登记素材。缺少 `ending_pose` 时按播放遍数决定是否修剪，显式 `loop` 保留回程。更新后重新构建预览即可得到新版 GIF。

## 2. 生图与导入

```bash
<PYTHON> "<SKILL_DIR>/scripts/snow_meme.py" generate --plan "/path/cat-pack/plan.json" --dry-run
# 用户同意发送相应素材并授权前 3 次请求费用后：
<PYTHON> "<SKILL_DIR>/scripts/snow_meme.py" generate --plan "/path/cat-pack/plan.json" --allow-paid
```

使用宿主或手工生成时，每次传入参考图与对应提示词。用 `accept` 导入，编号从 1 开始：

```bash
<PYTHON> "<SKILL_DIR>/scripts/snow_meme.py" accept --plan "/path/cat-pack/plan.json" --index 1 --image "/path/received-sheet.png"
```

帧图计划导入单张静态 PNG，`native_gif` 计划则把 `--image` 指向单个无字、多帧 GIF。登记之后还需构建和 QC。替换有效项需加 `--replace`，旧素材仍保留。每个表情须使用独立素材。

## 3. 预览和批准

```bash
<PYTHON> "<SKILL_DIR>/scripts/snow_meme.py" build --plan "/path/cat-pack/plan.json" --preview
```

只构建前 3 个。打开输出 `preview.html` 并逐一看 GIF，交给用户确认。按 QC 信息修对应素材再导入。诊断可用 `--preview --relaxed-preview`，草稿不能批准量产。

```bash
# 仅在用户认可 3 个动图并同意继续后：
<PYTHON> "<SKILL_DIR>/scripts/snow_meme.py" approve-preview --plan "/path/cat-pack/plan.json"
<PYTHON> "<SKILL_DIR>/scripts/snow_meme.py" generate --plan "/path/cat-pack/plan.json" --all --dry-run
<PYTHON> "<SKILL_DIR>/scripts/snow_meme.py" generate --plan "/path/cat-pack/plan.json" --all --allow-paid
<PYTHON> "<SKILL_DIR>/scripts/snow_meme.py" build --plan "/path/cat-pack/plan.json"
```

宿主路线在批准后逐张 `accept` 剩余图片，再构建整套。最终构建要求计划中的每项都有对应素材并通过 QC。

## 4. 续跑与返工

```bash
<PYTHON> "<SKILL_DIR>/scripts/snow_meme.py" status --plan "/path/cat-pack/plan.json"
# 只处理第 2 项；有效项会跳过，明确重生才加 --force（再次产生费用）
<PYTHON> "<SKILL_DIR>/scripts/snow_meme.py" generate --plan "/path/cat-pack/plan.json" --index 2 --allow-paid
```

- `--limit N` 选择前 N 项，不是“再生成 N 项”；默认 N=3。`--index` 可重复；不能与 `--all` / `--limit` 同用。
- `--force` 会重新计费。要返工整套时，先单独返工前 3 张、重建预览并重新批准，再选择余下编号；禁止同一批强制重生前 3 张并直接量产余下表情。
- `accepted.json` 记录每项计划签名和源图 SHA-256；参考图、角色卡、画风、动作、文案或该项 prompt 变化会使相应素材过期。不要手工改登记文件以绕过确认。
- 直接编辑 `plan.json` 时保留 schema 和列表长度，确保 `items[i]` 与 `image_prompts[i]` 同步；改整个画风／角色建议新建工作目录。
- 计划变更或前 3 张素材变化会让整套批准失效；涉及预览变化时重新构建、目视检查、请用户确认，再 `approve-preview`。
- API 中途失败不会自动重试；成功项已经落盘。下一次执行只请求缺失／过期项。断电恰好发生在服务器计费后但登记前仍可能重复付费，不承诺“零重复计费”。
- 不要并发对同一个工作目录运行多个写命令。不同工作目录可以独立处理。
- 每次 `build` 写到新 `builds/preview-<id>` 或 `builds/pack-<id>`，不删除之前的构建。`latest-preview.json` / `latest-pack.json` 指向最后一次成功构建；失败目录带 `FAILED.json`，不能当作成品交付。

## 开发检查

在 `snow-meme/` 内：

```bash
python -m pip install -r requirements-dev.txt
python -m pytest -q
python -m ruff check .
python -m mypy
```

测试使用合成帧图、合成 GIF 和本地模拟 HTTP 服务，无需 API key。Lint/type check 针对 Snow 入口，图像引擎由回归测试覆盖。
