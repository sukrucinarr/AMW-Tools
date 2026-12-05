# dsh-ruic2d-panel

把同仓库的 [RuiC-2D](../README.md)（本地运行的 2D 虚拟形象编辑器）做成 DSH 右侧栏里的一个常驻标签页。

DSH 的侧栏本来就能开内置浏览器，但每次要手打地址、切走再回来页面就重载。这个子包把「打开 RuiC-2D」变成侧栏里的一张卡：点一下就是标签页，`keepMounted` 让它切走不卸载——已经导入的音频、调了一半的绑定都还在。

## 前提

RuiC-2D 得在你本机跑着，默认地址 `http://127.0.0.1:8796`：

```bash
# 在仓库根目录
npm run setup && npm start
```

Windows 上直接双击根目录的 `启动RuiC-2D.cmd`（首次会自动建 `.venv` 并装依赖）。

## 安装

```bash
dsh plugin add github:ChenAnci/RuiC-2D#path:/dsh
```

或在 DSH 插件页里安装，装完重启一次 DSH（client bundle 只在启动时组装）。

> 这个包在应用仓库的子目录里，`dsh plugin add` 需要带 `#path:/dsh`，否则装到的是仓库根目录的应用本身。

## 用

右侧边栏 → 引导页里会出现「RuiC-2D」卡片 → 点开就是标签页。

服务没起来时，面板会等 6 秒然后给出提示和「重试」按钮，不会只留一片白。

## 边界（说清楚，免得踩坑）

- **摄像头 / 麦克风会被拒**。Electron 给 renderer 的权限请求一律返回 false，所以侧栏里做表情捕捉、开口型直播是走不通的。编辑、绑定、导入音频、预览动效这些不受影响。
- **导出是落盘的**。WebM、`.yxavatar`、`.mavatar` 由本机服务生成后写进 `exports/`，跟浏览器下载无关；透明 PNG 快照走 `POST /api/projects/:id/save-image`，同样落盘。
- 地址写死为 `http://127.0.0.1:8796`。改了端口（`YOUXING_PORT`）就要改 `client/index.js` 里的 `TARGET`。

## 结构

| 文件 | 作用 |
| --- | --- |
| `lib/index.js` | 宿主空壳 |
| `client/index.js` | `__ModuleLoader__` bundle：注册 `ruic2d` 标签类型 + `sidebar.right.pane.tab` 正文 |
| `cordis.patch.yml` | profile 里的一行 `insert` |

## License

本子包的插件代码为 MIT，作者 ChenAnci。同仓库的 RuiC-2D 代码是 HRuiCcc 的 MIT 作品，见[仓库根目录的 LICENSE](../LICENSE)。
