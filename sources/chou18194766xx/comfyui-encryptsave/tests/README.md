# 保存插件的开发验证

这些文件仅用于本地测试，不进入安装 ZIP。不要把测试夹具安装到日常使用的 ComfyUI；它会生成合成输入并为节点计时。

## 单元与协议测试

从保存项目目录执行，Python 环境需要 NumPy、Pillow，前端契约测试需要 Node.js：

```text
python -m unittest discover -s tests -p test_save.py -v
node --test tests/test_frontend.mjs
```

`reference_format.py` 不导入写入器，按字节偏移解析 CESV 并检查 PNG 块、CRC、压缩流与像素。固定向量在 `fixtures/cesv-v1.json`；后续客户端应消费这些固定文件，不能在测试时用被测写入器重新生成预期值。

## 真实 ComfyUI 集成

本工作区使用上一级 `.test-runtime/ComfyUI` 与 `.test-runtime/venv`。ComfyUI 0.35.0、前端 1.51.10；测试 Python 另需 aiohttp 和 psutil。安装保存插件到这个隔离实例，将 `comfy_fixture.py` 复制为其 `custom_nodes/encrypt-save-test-support/__init__.py`。设置环境变量 `ENCRYPT_SAVE_TEST_IMAGE` 为用于基准的本地图片路径。

启动隔离实例，`--output-directory` 必须指向测试目录：

```text
python main.py --cpu --listen 127.0.0.1 --port 8190 --disable-auto-launch --preview-method none --disable-api-nodes --disable-all-custom-nodes --whitelist-custom-nodes comfyui-encrypt-save encrypt-save-test-support --output-directory <测试输出目录>
```

从保存项目目录运行：

```text
python tests/integration.py --report test-results/integration.json
```

这会执行小图正确性、100 张 RGB 与原生 SaveImage 对照、真实取消、8192×8192 灰度边界。会占用较多内存与磁盘，只在测试环境执行。`--small` 可只运行基本契约检查；`--base` 可更改测试服务器地址。

联合验证时，在该隔离实例中同时安装预览插件，并将其实际目录名（本工作区为 `comfyui-encrypt`）加入 `--whitelist-custom-nodes`。启动参数再加 `--disable-metadata`，然后执行：

```text
python tests/integration.py --small --with-preview --report test-results/integration-coexist-no-metadata.json
```

报告保留完成和失败状态；断言失败会以非零退出码传播。时间指标由测试夹具采集，父阶段包含子阶段，不应把 `phase_ms` 中所有数字累加。

## 浏览器验证

把 `ui_bridge.js` 和 `blank.html` 放入测试夹具的 `web/` 子目录。用临时浏览器页面打开 `http://127.0.0.1:8190/?encrypt-save-test=1`，顶部测试按钮可以创建工作流、运行 100 张、制造第三张失败、重试及恢复历史。

分别检查传统画布与 Nodes 2.0：模板展开、实时进度、失败后保留文件、重试不覆盖、历史恢复不排队、长列表滚动、末尾文件实际下载。用测试目录中的临时移动制造文件缺失后，需把文件恢复原位。测试结束恢复界面设置并关闭页面。

实际 UI 操作结果在本地保存为 `../test-results/native-ui-results.json`，原始运行记录不提交到仓库。浏览器中的“下载开始”文字不能单独作为下载完成的证据，还要检查浏览器下载完成状态。
