# RuiC-2D

[![License: MIT](https://img.shields.io/badge/License-MIT-blue.svg)](LICENSE)
[![Node.js](https://img.shields.io/badge/Node.js-20%2B-339933?logo=node.js&logoColor=white)](https://nodejs.org/)
[![Python](https://img.shields.io/badge/Python-3.10%2B-3776AB?logo=python&logoColor=white)](https://www.python.org/)
[![在线体验](https://img.shields.io/badge/Online_Demo-立即体验-7ea7ff?logo=googlechrome&logoColor=white)](https://hruiccc.github.io/RuiC-2D/demo/)

> 从一张图，到一个会眨眼、会说话、能上直播的 2D 角色。

> **这是上游 [HRuiCcc/RuiC-2D](https://github.com/HRuiCcc/RuiC-2D) 的 Windows 修补分支，原作者 HRuiCcc，MIT 协议。** 本分支只修了中文工程名的编码崩溃、让导出统一落盘，并加了一个双击启动脚本——详见文末[这个分支改了什么](#这个分支改了什么windows-修补)。

RuiC-2D 是一个**本地运行的 2D 虚拟形象编辑器**。导入一张正面立绘，它会尝试自动完成人像分割、五官分层与可动绑定；你也可以手动补点、改轮廓、加部件。接上配音就能对口型，打开摄像头就能做表情和转头，最后导出可编辑角色包、透明 PNG 或直接接入 OBS。

不需要 PSD，不需要建模，不需要把素材上传到云端。工程、模型推理和导出都在本机完成。

A local-first 2D avatar editor that turns one illustration into a riggable character — layered parts, mesh deformation, lip-sync, timeline animation and live tracking, all on your own machine.

> **在线体验**：不想安装环境？直接打开 [大肥鱼1号在线体验页](https://hruiccc.github.io/RuiC-2D/demo/)，听她做自我介绍，试试眨眼、转头和摆尾。

![RuiC-2D 编辑器](docs/editor.png)

## 它能做什么

- **虚拟主播 / 直播挂件**：摄像头驱动表情与转头，麦克风驱动口型；复制地址即可作为 OBS 浏览器源，透明背景直接叠在画面上。
- **口播短视频**：导入配音，按真实音量自动对口型；时间轴补眨眼、身体倾斜和摆尾，录制 1080 方形透明 WebM 进剪辑软件。
- **插画二创**：把一张立绘变成能动的角色，发丝、尾巴、袖子都能单独摆；工程可反复编辑，不用每次从零开始。
- **本地工具 / 教学演示**：Node + Python 全本地运行，没有账号体系和云依赖，代码结构简单，方便改成自己的流水线。

## 设计取向

- **单图起步**：不要求分层源文件。自动分层失败时，补点左眼、右眼和嘴巴就能继续。
- **本地优先**：服务只监听 `127.0.0.1`，摄像头与麦克风数据不出本机；只有主动使用 AI 生图时才会把原图发给生图服务。
- **可编辑**：`.yxavatar` 保留原图、分层、绑定、动作、配音和播放器，导出后还能重新打开继续改。
- **可降级**：没有 AI 生图也能用。闭眼、半闭眼、A / 半 A / I / O 嘴型可以本地绘制补齐。

## 赞赏支持

如果这个项目帮到了你，欢迎请我喝杯咖啡 ☕

<div align="center">
  <img src="assets/wechat-donate.png" width="300" alt="微信赞赏码" />
  <p><strong>微信扫码赞赏</strong></p>
  <p>微号：<strong>hrc_rch</strong>（说明来意）</p>
</div>

## 核心能力

- **单图成角色**：导入一张正面立绘，本地完成人像分割与五官分层；识别失败时可手动补点。
- **分层 PSD 导入**：拖入已经分好层的 PSD，每个可见图层都会变成可单独摆动的像素图层；图层顺序、显隐和透明度会保留。
- **可动部位**：头部、身体、双眼、嘴巴、尾巴、发束，以及沿轮廓新增的手、袖子等自定义部件。
- **网格绑定**：拖动眼白轮廓与切分范围，5–100px 坐标网格，滚轮缩放、空格（或 Alt）+ 左键拖动平移。
- **口型与时间轴**：导入配音，用真实音量驱动口型；双击时间轴添加眨眼、身体倾斜、摆尾。
- **实时驱动**：本地 MediaPipe 面部追踪，麦克风与摄像头画面不上传；复制地址即可接入 OBS 浏览器源。
- **导出**：可重新编辑的 `.yxavatar`、兼容 Mesh Avatar 的 `.mavatar`、透明 PNG、1080 方形 30fps 透明 WebM。
- **多工程管理**：首页与顶部切换器管理多个角色，示例工程开箱即用。

## 三步做出会说话的角色

1. **导入**：首页拖入 PNG / JPG / WebP，或选择分好层的 PSD，也可以直接打开「大肥鱼1号」示例。
2. **绑定**：等自动分层完成；识别不准就补点双眼和嘴巴，再按需改轮廓、加部件、调动作。
3. **开口**：在「配音 / 口型」导入音频，或在「直播」开麦；预览满意后导出角色包或录 WebM。

## 快速开始

需要 **Node.js 20+** 与 **Python 3.10+**。

```bash
git clone https://github.com/HRuiCcc/RuiC-2D.git
cd RuiC-2D
npm run setup   # 首次运行：在项目里创建 .venv 并安装 Python 依赖
npm start
```

打开 <http://127.0.0.1:8796>。macOS 也可以双击 `启动RuiC-2D.command`（缺少依赖时会自动补装）；其他桌面系统使用上面的命令行启动。

> **不要直接 `python3 -m pip install -r requirements.txt`。** Debian / Ubuntu / 新版 Homebrew 的 Python 受 PEP 668 保护，会报 `externally-managed-environment`。`npm run setup` 只装进项目内的 `.venv`，不碰系统 Python，也不会要求 `--break-system-packages`。

- 不需要 `npm install`，前端与运行库均已随仓库提供。
- 手动安装也行：`python3 -m venv .venv`，然后 `.venv/bin/pip install -r requirements.txt`（Windows 用 `.venv\Scripts\pip`）。
- Windows 需要 Python 3.10+，安装时勾选 **Add Python to PATH**；服务会依次尝试 `.venv\Scripts\python.exe`、`python`、`py -3`，找不到时会在页面里给出中文提示。
- 导入配音需要系统安装 **FFmpeg**。
- 推荐使用最新版 Chrome / Edge（Chromium 内核），需要 WebGL2 与 WebAssembly。
- AI 生图是可选能力：检测到本机已登录 [Codex CLI](https://github.com/openai/codex) 且启用 `image_generation` 时走 AI 路线，否则自动降级为本地绘制。没有配置任何 API Key。

## 让身体各部位动起来

1. 左边选择头部、身体、眼睛、嘴巴、尾巴或发束。
2. 右边直接调方向、开合、摆动幅度和周期；点击「试一试」持续预览，「停止 / 回正」结束。
3. 中间原图用于调绑定，右侧独立画布显示动作。蓝色为眼白轮廓，橙色为切分范围。
4. 修改轮廓后点击「更新分层与绑定」。普通保存也会检查是否需要重建。

新增手、袖子等可动部位：点「新增可动部位」→ 沿轮廓点击 → 命名并完成 → 点选固定端、末梢 → 拖动「手动试位置」→ 调整幅度和周期。勾选「保存为自动摆动」后保存。部件名称和移除操作在动作页的管理区域。

单张图没有提供的背面或遮挡内容不会凭空出现。大幅移动可能露出缺失区域，需要补绘。

## 网格与精细参数

支持原图、独立图层、动效视图；5/10/25/50/100px 坐标网格；滚轮缩放，空格（或 Alt）+ 左键拖动平移，定位部件及网格 PNG 导出。

高级页保留头部、身体、双眼、嘴部、脸部细节、腮红、发丝、耳饰/尾巴、网格及视图参数。参数保存前校验，失败重建会恢复最后的有效工程和图层。

![5px 坐标网格](docs/grid.png)

## 从新图制作

首页导入 PNG/JPG/WebP。最大边长 4096，工作图限制到 2048。正面人像尝试本地面部定位与人像分割，生成头发、皮肤、服装和五官层。插画识别失败时补点左眼、右眼和嘴巴三处。

**导入分层 PSD**：点首页「导入分层 PSD」，或把 `.psd` 直接拖进上传卡。可见图层会按从下到上的顺序导入为独立像素图层，铺满画布的底图并入底图，隐藏图层不导入。导入后同样需要定位双眼和嘴巴：能识别面部就自动完成，识别不到就点三下。

PSD 支持 8 位 RGB / 灰度、RAW 与 RLE 压缩，最多 100 个图层（可切分 60 个）。图层组会展开、图层样式与混合模式不会保留，文字层请先在 Photoshop 里栅格化；PSB、16/32 位、CMYK 与 ZIP 压缩图层暂不支持。

人像分割不是完整的前后遮挡理解；复杂插画、道具和发束需要继续修正。界面区分独立像素层与网格形变区。

## 生图与本地补绘

左侧「绘制」先检查 Codex 登录与 `image_generation` 功能。可生成整套或单项目标。

- AI 路线使用已登录的 Codex 内置生图，原图与局部蒙版会发送到生图服务。
- 生成后统一配准，只导入目标蒙版，其余像素保持原图。
- 没有生图入口或目标未完成时，自动以本地绘制补齐闭眼、半闭眼及 A / 半 A / I / O 嘴型。
- 无生图时尾巴使用原轮廓变形或已有独立素材，不会假称补齐看不见的尾根。
- 可复制任务给当前助手，或导入外部生成的 PNG。

## 配音与实时驱动

右侧「配音 / 口型」可导入配音，以真实音量驱动口型。时间轴双击添加一次眨眼、身体倾斜或摆尾，前后回到自然状态。

顶部「直播」可开启麦克风和摄像头，校准正面并复制 OBS 地址。面部追踪使用本地 CPU，实时摄像头画面和口型音频不上传。后台使用 Worker 时钟发送动作。

## 导出

- `.yxavatar`：原图、分层、绑定、动作、配音和独立播放器，可重新编辑。
- `.mavatar`：兼容 Mesh Avatar。新增精细层合并回底图；新增独立部件动作需用 yxavatar 保留。
- PNG：当前姿态透明快照。
- WebM：1080 方形 / 30fps，带配音，透明背景保留 Alpha。目标剪辑软件的格式支持需另行确认。

角色包解压后运行 `python3 -m http.server 8080`，打开 `/player/player.html?portable=1` 独立播放。

## LivLiv 角色库（21 位精选角色 + 本机工程）

首页「角色案例库」把 21 位 LivLiv 精选角色和本机工程铺在一起，点开就能演：

- 地址：<http://127.0.0.1:8796/livliv.html>（首页区块也能直接进）
- **表情**：自然 / 笑 / 害羞 / 生气 / 难过……按角色实际拥有的表情生成
- **动作**：点头、摇头、歪头、跳一下、害羞
- **口型**：点「麦克风」按真实音量驱动，画面与声音都不出本机
- **面部追踪**：点「摄像头」用 MediaPipe 在本地跟随转头与表情（首次需联网下载约 8 MB 运行时，模型走本机 `public/mediapipe/`）
- **OBS**：点「OBS」复制地址，`&chrome=0&bg=transparent` 只留角色、不要界面
- **截图**：导出带水印的当前姿态 PNG
- **大肥鱼三个本机工程**也在同一个列表里，点开走 RuiC-2D 自己的播放器

角色素材的许可见 [`characters/LICENSE.md`](characters/LICENSE.md)：**仅供非商业使用、须署名「角色：LivLiv（livliv.ai）」、禁止单独分发**。Kujira / Kujira Q 为 CC BY-NC-SA 4.0，Pen 的权利不在 LivLiv 手中（见 [`characters/CREDITS.md`](characters/CREDITS.md)）。播放器按模型包里的 `meta.watermark` 绘制水印，没有隐藏开关。

播放器运行时（`public/vendor/livliv/`）来自 [@livliv-dev/player](https://github.com/livliv-dev/player)，Apache-2.0；角色本体不适用该许可。

## 示例工程：大肥鱼1号

仓库内置三个可直接打开的示例，启动后在顶部工程切换器中切换：

- `da-fei-yu-1`：原有资料迁移，增加五个独立发丝像素层。
- `da-fei-yu-1-generation-test`：原图重新生成尾巴、无尾巴身体、闭眼、半闭眼及四种嘴型，接入动作和口播。
- `da-fei-yu-1-local-test`：本地补绘眼睛和嘴型的案例。尾巴沿用既有素材，来源单独记录。

示例口播为项目自制的自我介绍（剪映「曼波讲故事」音色，1.1 倍速，12.9 秒）。配准报告在各案例 `generated/import-report.json`。

## 技术栈

| 层 | 实现 |
| --- | --- |
| 本地服务 | Node.js 20+ 原生 `http`，无框架、无 npm 依赖 |
| 编辑器界面 | 原生 JavaScript、Canvas 2D、WebGL2 |
| 图像流水线 | Python 3、OpenCV、Pillow、NumPy |
| 人脸与人像 | MediaPipe Tasks Vision（WASM，本地 CPU） |
| 实时输出 | BroadcastChannel + Worker 时钟 + OBS 浏览器源 |
| 数据 | 本地 JSON / PNG / WAV，无数据库、无账号 |

## 隐私与数据

- 本地服务只绑定 `127.0.0.1`，默认不对局域网或公网开放。
- 摄像头画面、麦克风音频和口型分析都在浏览器本地完成，不上传。
- AI 生图是唯一会外发素材的可选功能，且只在主动点击生成时触发；不用 AI 时全部本地处理。
- 所有工程、配音和导出文件都保存在项目目录内，删除目录即可清理。

## 目录结构

```text
server.mjs          本地 HTTP 服务、工程与导出接口
art-service.mjs     AI 生图 / 本地补绘任务调度
validation.mjs      动作参数校验
lib/                Python 解释器解析与子进程容错
scripts/setup.mjs   npm run setup：创建 .venv 并安装依赖
tests/              Node 回归测试（子进程崩溃、客户端断开、PSD 报错）
tools/              Python 分层、绑定、补绘与导出流水线
tools/psd_import.py PSD 分层读取（无额外依赖）
public/             编辑器、播放器、MediaPipe 运行库与品牌资源
public/vendor/livliv/  LivLiv 播放器运行时（Apache-2.0）
characters/         LivLiv 精选角色包（.livliv + 封面 + 许可）
projects/           角色工程（含三个示例，可直接打开）
qa-evidence/        自动化流程与功能验证记录
docs/               README 截图
assets/             品牌与赞赏素材
```

## 验证与限制

功能测试记录见 [TEST-REPORT.md](TEST-REPORT.md)。摄像头与麦克风的自动化测试使用虚拟设备；实际硬件的权限、曝光、噪声和追踪观感仍需本人确认。人像分割无法补齐图片缺失的遮挡，复杂插画、道具和细发束仍需修正。WebM 已在浏览器验证播放、Alpha 与音频，其他剪辑软件尚未逐一验证。

## 常见问题

**需要 `npm install` 吗？**
不需要。前端、MediaPipe 运行库和字体都已放在仓库里；只需要安装 Python 图像依赖。

**没有 Codex / 不想用 AI 能跑吗？**
能。AI 生图只是可选路线，没有时会自动降级为本地补绘，口型和表情仍然可用。

**安装依赖时报 `externally-managed-environment` / PEP 668 怎么办？**
这是系统 Python 的保护机制，不是项目坏了。运行 `npm run setup`，它会在项目内建 `.venv` 并安装依赖；之后 `npm start` 会自动优先使用这个 `.venv`。不要用 `--break-system-packages` 去改系统 Python。

**Windows 上新建角色时报错、服务直接退出？**
已修复：子进程提前退出时不会再拖垮 Node 服务，缺少 Python 或依赖时页面会显示中文原因。请先更新到最新代码，运行 `npm run setup`，确认 `python --version` 可用；仍然失败请把页面提示和终端最后几行发到 Issue。

**支持导入分好层的 PSD 吗？**
支持。见上文「导入分层 PSD」。每个图层都会成为可单独摆动的部件，但图层组、图层样式、混合模式、未栅格化的文字层不会保留。

**支持哪些素材格式？**
图片支持 PNG / JPG / WebP，最大边长 4096（工作图限制 2048）；音频支持 WAV / MP3 / M4A，导入时用 FFmpeg 统一转成 24kHz 单声道。

**换了配音，为什么口型还是旧的？**
浏览器可能缓存了旧的 `voice.wav`。刷新页面，或在「配音 / 口型」重新导入一次音频即可。口型灵敏度也可以在现场调高。

**怎么接到 OBS？**
在「直播」页开启摄像头/麦克风并校准，复制 OBS 地址；在 OBS 添加「浏览器」来源，尺寸建议 1080 × 1080，保持工作台页面开启。

**单张图为什么补不出侧面和背面？**
原图没有提供被遮挡区域的信息。大幅转头、抬手或摆尾时可能露出缺失像素，需要先用「绘制」补绘对应素材。

**可以商用吗？**
代码是 MIT。示例角色「大肥鱼1号」的立绘、差分和配音由作者保留，二次开发请替换成自己的素材；商用或再分发角色素材请先取得授权。

## 这个分支改了什么（Windows 修补）

本仓库是 [HRuiCcc/RuiC-2D](https://github.com/HRuiCcc/RuiC-2D) 的分支。**原作者是 HRuiCcc，项目以 MIT 协议发布**；上游仓库与上游文档仍是唯一的权威来源，本分支只做下面四处修补，产品形态不变。

| 改动 | 为什么 |
| --- | --- |
| `tools/pipeline.py`、`tools/art.py`、`tools/extend-runtime.py` 显式使用 UTF-8 | Windows 默认 cp936，工程名含中文时 `'gbk' codec can't decode byte`，导出与保存直接失败 |
| 子进程的 `stdin/stdout/stderr` 钉死为 UTF-8 | 否则回传的中文错误信息在管道里变成乱码 |
| 新增 `POST /api/projects/:id/save-image` | 透明 PNG 快照与坐标网格图原本只走浏览器下载，换个宿主（例如嵌在 DSH 侧栏 iframe 里）就静默丢失；现在由本机服务写进 `exports/` |
| `启动RuiC-2D.cmd` | 双击启动，首次自动创建 `.venv` 并装依赖 |

与上游的完整差异见 [`dsh-sidebar-fixes.patch`](dsh-sidebar-fixes.patch)（5 个文件，13 增 7 删）。只想取这几个修补、不要整份代码的话，在上游克隆里 `git apply` 它即可。

### 顺带：`dsh/` 里的侧栏插件

`dsh/` 是一个 DSH（DeepSeek Harness）插件子包，把本仓库的编辑器嵌进 DSH 的右侧栏做成常驻标签页：

```bash
dsh plugin add github:ChenAnci/RuiC-2D#path:/dsh
```

它不含任何 RuiC-2D 代码，只是注册一个标签类型 + 一个指向 `http://127.0.0.1:8796` 的 iframe，所以能跟着应用仓库一起走。细节见 [`dsh/README.md`](dsh/README.md)。

## 开源协议

本项目代码以 **MIT License** 开源，见 [LICENSE](LICENSE)。

第三方资源与各自的许可：

| 资源 | 许可 | 说明 |
| --- | --- | --- |
| `public/vendor/mesh-avatar.js` | MIT | 基础运行时与切层代码参考 Mesh Avatar Studio，© Yuki Shindo，许可见 `public/vendor/LICENSE-mesh-avatar.txt` |
| `public/mediapipe/` | Apache-2.0 | MediaPipe 模型、JS 与 WASM，© The MediaPipe Authors，来源、版本与 SHA-256 见 `public/mediapipe/README.md` |
| `public/vendor/HarmonyOS.ttf` | HarmonyOS Sans Fonts License | © 2021 Huawei Device Co., Ltd.，仅用于界面显示；完整许可见 `public/vendor/LICENSE-HarmonyOS-Sans.txt` |
| `projects/` 中的示例角色 | 作者保留 | 「大肥鱼1号」立绘、差分与配音由项目作者提供，仅作示例随仓库分发；商用或再分发角色素材请先取得授权 |

Logo 与 `public/brand/` 下的 SVG 为本项目新绘制。
