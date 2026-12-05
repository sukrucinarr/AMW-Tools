# CHANGELOG

## 0.2.1 — 2026-10-26

一个 Windows 专有的拖动缺陷。只动了一处 CSS，没有功能变化。

### 修复：拖桌宠会把整个窗口拖走

**现象**：桌宠拖到窗口顶部时，拖它反而把整个窗口拖走了。

**根因**：桌面端在 Windows 下用一个 `::before` 伪元素铺满窗口顶部当作**系统拖动区**
（选择器是 `[data-windows-titlebar] .frame:before`，声明了 `-webkit-app-region: drag`）。
桌宠是 `document.body` 的直接子元素、`position: fixed`，拖到那块区域上方时，指针事件
被系统当成窗口拖动吞掉——`pointerdown` 根本到不了 JS，所以桌宠自己的拖动逻辑
（`setPointerCapture` + 改 `left`/`top`）一次都没跑。

macOS 侧宿主对 `body` 里不在 `#root` 内的元素统一兜底成 `no-drag`，**Windows 没有
这条兜底**，所以这是 Windows 专有的坑。同 profile 的 `dsh-theme-tarkov` 桌宠也没处理。

**修法**：

```css
#dsh-tu-pet,
#dsh-tu-pet * {
  -webkit-app-region: no-drag;
  app-region: no-drag;
}
```

子树必须单独声明：`-webkit-app-region` **不是继承属性**，Electron 的拖动区判定按
「指针下那个元素」自己的样式算——只写根上的话，落在标题栏文字或工作区 chip 上的
按下仍会被当成拖窗口。

**测试**：`client.smoke.mjs` 加三条源码级断言（根规则有 `-webkit-app-region: no-drag`、
有标准名 `app-region: no-drag`、子树规则存在）。

⚠️ 这三条只锁「声明存在」这个必要前提——无头环境没有真实的窗口拖动行为，拿不到
现象本身。真机验证仍要手工：把桌宠拖到窗口顶边再拖一次，窗口不应移动。

## 0.2.0 — 2026-10-24

桌宠从「只讲全时累计」变成「也讲这次对话」，并修掉一处统计口径分叉。五块改动。

### 1. 桌宠重构：移除三个统计读数

桌宠原先有「今日 / 速度 / 昨日」三个读数。它们都回答「过去怎么样」，而常驻在
角落的小面板该回答「现在有没有事」。

保留的两样：

- **池**（全时累计块数）——插件的身份读数，只增不减；
- **进度条**——先把 DOM/CSS 重构成可替换结构，语义后续再议（见第 5 条）。

顺带纠正一处口径混淆：早先「今日」既当仪表行主读数、又当大数字的备选 scope，
同一件事在两个位置各说一遍。`scope` 状态因此一并移除。

### 2. 修复：`/workspaces` 未使用运行时统计口径

`/workspaces` 读的是部署期 `config.includeSubagents` / `config.includeAuxiliary`，
而 `/today` 与 `/summary` 走运行时 prefs。后果是设置页关掉「含子会话」后，
方块墙/桌宠的累计（读 `/today`）立刻变小，而旁边的**工作区分布**纹丝不动——
同一块界面两个矛盾的数字。

这是 `/today` 当年那个 bug 的同款，只是漏在了第三条路径上。补 3 条回归测试，
并让它也接受 `includeSub` / `includeAux` 查询参数（桌宠与主面板轮询时会带上）。

### 3. 新增：桌宠显示当前会话用量

- **本会话**：大数字。数据来自宿主 `tokenUsage` 投影（权威），退到我们自己的
  增量折叠。
- **本轮**：实时在涨。**这是 harness 做不到的**——它只在轮次结束后才显示用量。
- **上一轮**：进「本轮」的 tooltip。它是「本轮这个数算大还是算小」的参照，
  属于按需信息，常显会把这小块版面挤爆。
- **折叠态自适应**：接近压缩（≥ 80%）时显示上下文百分比，平时显示本会话量。

配套：

- 新增 `lib/turns.js`：逐轮折叠纯函数。**容错**（缺边界也能起算）而不是
  harness 那套全有全无语义；状态只在内存（有界 Map，最近 64 个会话）。
- 新增 `SessionBridge`：只写不画的 session-scope 组件，把 `sessionId` 推给
  模块级 `focusStore`。桌宠是 root scope 命令式 DOM，问不出当前会话，host 也
  不知道——这是唯一可靠来源。它用自己独立的 id、且**不受任何 prefs 控制**
  （`statusBar` 默认 false，接在受控组件里会静默失效）。
- `/today` 支持 `?session=`：三级降级（活会话投影 → `sessionQuery.observeSession`
  冷读 → 显示 `—`），**任何一级都不把「读不到」伪装成 0**。
- 新增 `tools/cross-validate-turns.mjs`：拿真实会话日志把折叠结果与宿主自己
  持久化的 `tokenUsage` 投影比对（本机 116/116 一致）。

### 4. 新增：补充读数（上下文 / 缓存命中率 / 今日）

反馈是「只有三个数字太单调」。三个补充读数住在最下面一行，字号更小、颜色更弱——
主读数仍然只有「本会话」和进度条。

- **上下文**：`projectedTokens / contextWindow`。唯一**有后果**的读数（快满会被
  压缩），60% 起转黄、85% 起转红。
- **缓存命中率** = 缓存读取 / 计费输入。这是成本的主要驱动（实测本会话 119.89M
  里 118.63M 是缓存读取），而它一直只藏在 harness 的详情弹窗里。
  ⚠️ 分母**不能**含 `outputTokens`：命中率是输入侧概念，混进输出会随回复长度漂移。
- **今日量**：`/today` 本来就下发，桌宠不下发是白丢。

「今日」是第 1 条移除、现在以**补充读数**身份回来的。移除不等于永不再加——
关键是它不再当主读数。

### 5. 进度条语义：块进度，不是上下文百分比

第 4 条最初把进度条换成了上下文占用，实测后**改回来**了。

原因不是「哪个数字更有用」，而是**量纲**：进度条这个形状在用户心里对应「还差多少
攒满一块」，和池是同一个量纲。换成窗口占用后，条和池成了两个不相干的量——用户
看到 49% 会先问「49% 的什么？」，而旁边的「383 块」并不解释它。

所以职责分清：条 = 块内进度，池 = 块数，上下文 = 窗口占用（一个读数）。

上下文的告警能力保留，只是从「给条染色」改成「给那一格数字染色」。给条染色还有
额外坏处：条变红会让人以为「块要炸了」，而块攒满其实是好事。

这条值得单独记，因为它是一次「改错了又改回来」——一个 UI 形状承载的量纲，
比它显示哪个数字更重要。`blocks-cross.test.mjs` 现在同时锁两件事：进度条 ==
`blockWall().progress`，且上下文百分比**不**影响它。

## 0.1.3 — 2026-10-24

这一版修的是一个**只在重启时才炸**的发布阻塞缺陷，并加上防止它复发的检查。

一句话概括：**包名改了，bundle 里注册的 id 没改，用户一开 App 整个界面就起不来。**

---

### 1. 修复：注册 id 与包名不一致导致 Web boot 整体失败

`package.json` 的 `name` 从 `dsh-token-usage` 改成 `dsh-token-wall` 时
（commit `b29fcac`，因 npm 上重名），`client.js` 里的

```js
window.__ModuleLoader__.load({ id: 'dsh-token-usage', ... })
```

没跟着改。宿主的 client-modules 模块表**按包名索引**，浏览器按包名
`dsh-token-wall` 去取 bundle，脚本执行后却注册成 `dsh-token-usage`：

1. 这一行永远解析不到 → 宿主按「缺失行单独重试」再请求一次同一脚本
2. 第二次执行触发 `duplicate factory registration for "dsh-token-usage"`
3. Web boot 自检把它算作「1 entry did not activate」，**整个启动判失败**

真实日志（`%APPDATA%\@deepseek-ai\dsh-desktop\logs\crash-*-web-boot.log`）：

```
Error: web boot: 1 entry did not activate
dsh-token-wall: import failed (see console for the import error)
Uncaught Error: client-modules: duplicate factory registration for "dsh-token-usage"
```

这个缺陷**延迟了约 25 小时才暴露**：改名当时宿主进程没重启，模块图早建好了，
所以统计照常记录；10/24 02:00 重启才是第一次重新扫描包名。

修法：`client.js` 的注册 id 改为 `dsh-token-wall`。
路由前缀 `/dsh-token-usage`、存储目录、localStorage key、`PKG_NAME` 全部不变，
**已有数据不受影响**。

### 2. 新增 `tools/check-boot-identity.mjs`：让这类缺陷进不了发布

把「宿主启动时用来索引这个插件的名字」三处对齐检查，并挂进 `npm run check`
（因此也挂在 `prepublishOnly` 上）：

- `client.js` 注册 id === `package.json` 的 `name`
- `exports["./client"]` 指向的文件存在，且**在 `files` 白名单内**
  （不在白名单 = 用户装下来没有 browser 半，症状和本故障一模一样）
- `files` 白名单每个条目都存在
- `exports["."]` 与 `dsh.bundle.patch` 指向的文件存在

带 `--profile <dir>` 时还会扫描 profile 里**所有已安装**的 web 客户端插件，
第三方插件写错也能拦住。

已在真实 profile 上验证，并做过反向验证（把 id 改回旧值 → 工具报错、退出码 1）。

### 3. 测试：注册 id 断言改为读包名

`test/client.smoke.mjs` 原先硬编码 `'dsh-token-usage'` 去断言，改包名时**会和
源码一起漂移**，等于没测。现在从 `package.json` 读 `name` 作为唯一真源。

---

### 变更清单

```
新增  tools/check-boot-identity.mjs   启动标识一致性检查（含 profile 扫描）
修   client.js                        注册 id → dsh-token-wall；注释指向检查工具
修   test/client.smoke.mjs            注册 id 断言改为读 package.json 的 name
改   package.json                     check 脚本接入 check-boot-identity
```

### 验证

`npm test` 全绿（退出码 0）。另外：

- 反向验证：临时把注册 id 改回 `dsh-token-usage` → `check-boot-identity` 报
  `注册=dsh-token-usage 包名=dsh-token-wall`，退出码 1
- 真实 profile 扫描：`desktop` 下 4 个 web 客户端插件全部一致
- **需要重启 DSH** 才能看到修复（模块图在启动时组合并缓存）

---

## 0.1.1 — 2026-10-23

这一版没有新功能。它修的是**「数字错了但看不出来」**这一类问题——为公开发布做的加固。

一句话概括：**以前认不出宿主接口时会安静地显示 0，现在它会明说。**

---

### 1. 宿主接口适配（新增 `lib/adapter.js`）

`ctx.sessionPersistence` 在不同 DSH 版本里换过形状。回填原先写死了一代接口，三处不匹配，而且**三处全部静默失败**：

| 期望（旧代码） | 实际（较新的 DSH） | 后果 |
|---|---|---|
| `list()` → `{header, revision}[]` | `SessionHeader[]`（无包裹） | `snapshot.header.id` 是 `undefined` → 每个会话都被跳过 |
| `open(id, 'read', {signal})` | 不存在，只有 `load(id)` / `inspect(id)` + `readFrom(id, seq)` | 抛错被逐个 catch，全记 `failed` |
| `handle.inheritedEventCount` | 不存在，只有 `header.seedLength` / `session.firstLiveSeq` / `session/end-seed` | `num(undefined)=0` → fork 继承前缀被重复计入 |

用真实 API 形状跑生产代码：

```
较新形状   → sessions=0  entries=0  failed=0   ← 一条 warn 都没有
旧形状     → sessions=1  entries=2  failed=0
```

`sessions: 0` 在界面上读起来是「你本来就没有历史会话」，而不是「插件坏了」。这是最坏的失败形态，所以：

- 新增 `probePersistence()`：先探测，再按实际存在的成员名分支
- 探测结果进 `diagnostics.persistence`，设置页诊断区直接显示 `宿主接口: list=… read=…`
- 认不出来 → 落 `degraded`，以红色「回填降级」显示原因；**不再假装成功**
- 继承前缀按可信度三级回退：`header.seedLength` → `handle.inheritedEventCount` → 日志里最后一个 `session/end-seed` 的 `seq+1`；实时路径同理退到 `session.firstLiveSeq`

### 2. 统计口径统一（`/today` 与 `/summary`）

`/today` 原先直接读 `config.*`，**完全不看查询参数**。于是设置页取消勾选「含子会话」之后：区间合计变小、而方块墙/桌宠读的累计纹丝不动。

真机量出的偏差：**297,717,133 tokens**（同一屏两个数差 2.98 亿）。

修法：

- 两个端点共用 `wantsSub()` / `wantsAux()` 一套取值口径
- `/today` 接受 `includeSub` / `includeAux`，并把**本次实际用的口径**回显进 `config`
- 这两个口径从组件 `useState` 移到 `prefs.json`（`includeSub` / `includeAux`），离开设置页不再失效
- 方块墙、桌宠、横幅的轮询都带上当前口径 → 四处读数永远同源

### 3. 保留期同时淘汰内存（`lib/store.js`）

`pruneDays` 原先只作用于写出的文档，内存表 `this.days` 永不过期。后果是「累计」（读内存）比盘上大，**重启后数字下跌**——延迟到保留期到期那天才发作，最难查。

修法：写盘时同步剪内存表。⚠️ 顺序有陷阱——必须在 `this.written = cloneDays(this.days)` **之前**剪，否则被淘汰的天会在下次 flush 被当成「全新增量」重新写回盘，保留期等于没做。这条已写成测试。

### 4. `/summary` 回显字段语义修正

`config.includeSubagents` 在两个端点里含义不同（一个报部署期 config，一个报实际口径），真机实测同一个请求下是 `true` vs `false`。已统一为「本次响应用的实际口径」。

---

### 改动清单

```
新增  lib/adapter.js                     探测/列举/读取/继承前缀，两代接口都吃
新增  test/adapter.test.mjs              13 条：两套真实形状对照 + degraded 反向断言
新增  test/store.retention.test.mjs       4 条：内存与盘同时淘汰、淘汰后不复活
新增  test/host.today.filter.test.mjs     3 条：预置数据证明两端点口径一致
改    lib/collect.js                     backfill 走 adapter；实时路径用 liveSeedPrefixOf
改    index.js                           wantsSub/wantsAux；diagnostics.persistence；降级 warn
改    lib/store.js                       flush 里 prune 内存表；删死字段 writtenMarks
改    lib/prefs.js                       DEFAULT_PREFS 增 includeSub / includeAux
改    client.js                          诊断区显示宿主接口与降级；勾选框改存 prefs；轮询带口径
改    test/cross-validate.mjs            不再硬编码 inheritedEventCount: 0；A 侧 adapter、B 侧独立扫描
改    README / docs/DESIGN / docs/NOTES  同步口径、接口兼容性表、第五例验证器失效
```

---

### 验证

**自动化**（`npm test`，13 个测试文件全绿）：

- 两代接口形状对同一批事件必须给出**相同读数**
- 接口认不出来 → `degraded` 必须非空（反向断言，防止又回到静默）
- `keepDays <= 0` 不淘汰；淘汰后旧日键不复活；内存累计 == 盘上累计
- 两个端点在两种口径下 `allTime` 与回显字段都一致

**真机数据**（`~/.dsh/sessions`，120 个会话）：

- `cross-validate`：393,800,933 tokens，13 天 **0 处不一致**
- `store.e2e`：14,169 笔 / 3,589,191,517 tokens，重启一致、幂等、并发不互抹
- 回填实时读数：`sessions=120 / failed=0 / withUsage=14169 / skippedByWatermark=14169`
  （14179 条可入账事件里有 10 条没上报 `usage`——「没测到 ≠ 用了 0」在这份数据上可见）

**反向验证**（撤掉修复确认测试会红）：

| 撤掉什么 | 变红条数 |
|---|---|
| `store.js` 的内存淘汰 | 3 |
| `/today` 的口径参数 | 1 |
| `config` 回显字段修正 | 1 |

⚠️ `/today` 那条只有 1 条变红，因为 `host.today.filter.test.mjs` 的三个用例里只有一个是**专测 `/today` 参数**的；另两个测的是「两端点一致性」——把 `wantsSub` 改成无视参数后，两个端点**同时**无视，一致性依然成立，所以它们不会红。这不是覆盖不足，是这两类断言的性质不同。

---

### 升级注意

- `client.js` 走 HMR 自动生效；**`index.js` / `lib/**` 需要「禁用 → 重新启用」bundle**，否则跑的还是老逻辑
- 生效后设置页诊断区应多出一行 `宿主接口: list=… read=…`
- 两个新的 prefs 键（`includeSub` / `includeAux`）默认 `true`，与旧行为一致，无需迁移
- `keepDays` 语义没变，但从这一版起它**同时作用于内存与盘**（以前只作用于盘）

### 未做（有意取舍）

- **落盘改追加式日志**：现在一次 `flush()` 是 2~3ms（400 天满载约 37ms）。改它要动读/写/合并/迁移四条路径，等数据量真的到了再说，顺手能把「多进程后覆盖」一起解决
- **`/prefs` 无鉴权、`locale/*.json` 与内联字典双源、方块墙的 `title` 落在 `aria-hidden` 子树里**等观感/加固项：不影响账对不对，留着
- **同一屏“速度”两个口径**（横幅是客户端 EMA、桌宠是本次运行均值）：这是设计而非缺陷，要改的是**文案**（「瞬时」/「本次均值」），不是逻辑
