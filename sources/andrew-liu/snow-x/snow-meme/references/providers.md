# 宿主与生图接入

## Claude Code 和 Codex

`SKILL.md` 是共同入口，不依赖某个特定插件或隐藏工具；`agents/openai.yaml` 只提供 Codex 的展示元数据，不赋予生图权限。

安装可选：

```bash
npx skills add Andrew-liu/snow-x -s snow-meme -g
```

或复制完整 `snow-meme/`：Claude Code 项目级 `.claude/skills/snow-meme/`／用户级 `~/.claude/skills/snow-meme/`；Codex 项目级 `.agents/skills/snow-meme/`／用户级 `~/.agents/skills/snow-meme/`。按当前客户端的 Skills 发现规则启用／重新加载。依赖安装到独立 Python 环境；Windows 使用相应虚拟环境的 `Scripts/python.exe`，所有路径带引号。

- Claude Code：`/snow-meme 根据 /path/cat.png 做 16 张动态表情，先试 3 张。`
- Codex：`$snow-meme 根据这张参考图做一套动态表情，先给我 3 张预览。`
- 两端也可用自然语言请求，由 description 匹配。安装 Skill 不会安装或购买图片模型。

## 路线 A：宿主生图或用户外部生成（无需本脚本持有 API key）

1. `init` 后读取 `plan.json`。
2. 检查宿主工具是否**支持带参考图的编辑／生图**；每次将 `reference.png` 作为图像附件或 reference 参数实际传入，并使用对应 `image_prompts[i]`。
3. 生成前 3 张单独的 PNG sprite sheet；每张同一角色同一动作的 8 个连续帧，2 行 × 4 列。不让工具生成字幕。
4. 将结果保存为 PNG，逐张调用 `accept`，再 `build --preview`。
5. 用户确认后 `approve-preview`，扩展余下素材，再 `build`。

如果工具缺少带参考图生成的能力，给出提示词和导入方式，或使用路线 B。已从外部获得无字动图时，可以用 `native_gif` 计划导入。

## 路线 B：Images API（可选）

- **带参考图的帧图。** 提供商须实现 `POST /images/edits`，模型须支持图像输入、所选尺寸和 `background=opaque`。脚本以 multipart `image[]` 上传参考图字节。
- **带参考图的原生 GIF。** 提供商和模型须开放 `POST /images/edits` 的 `output_format: "gif"`。OpenAI 的编辑接口参考标明需要相应模型的 GIF 预览权限。脚本在同一个 multipart 请求中上传 `image[]`，并指定 GIF 格式。默认 `size: "auto"`，帧数和帧延时用服务默认值。缺少权限或提供商尚未实现时，改建帧图计划，重新核对请求数和费用。

配置环境变量（在用户自己的 secret 管理器／终端设置，不把真实密钥贴进对话或仓库）：

| 变量 | 示例／含义 |
| --- | --- |
| `SNOW_MEME_BASE_URL` | API 根地址，例如 `https://api.openai.com/v1` |
| `SNOW_MEME_API_KEY` | 提供商密钥，仅环境变量传入 |
| `SNOW_MEME_MODEL` | 提供商明确支持所选路线的模型名。使用原生 GIF 时需确认该模型已开通 GIF 编辑预览 |

也读取上游的 `MEME_IMAGE_BASE_URL` / `MEME_IMAGE_API_KEY` / `MEME_IMAGE_MODEL`，再回退到 `OPENAI_BASE_URL` / `OPENAI_API_KEY` / `OPENAI_MODEL`。远程必须 HTTPS；仅本地模拟服务允许 HTTP。密钥不会写入计划或输出 JSON。

调用前说明提供商、发送的素材、请求上限和费用。获得授权后用 `generate --allow-paid`。`--dry-run` 离线列出接口、请求数、输出格式和将上传的参考图。响应支持 `b64_json` 或图片 URL。

每张 1 个请求。前 3 张预览后，16 张和 24 张整套分别还需 13 次和 21 次，返工另计。成功项会逐个登记，下次自动跳过。若调用超时或响应失败，重试前先核对提供商计费记录。

帧图默认请求尺寸为 `1536x1024`。两条 API 路线均可按提供商文档使用 `generate --size`。密集帧图处理器也识别竖向 4×2。

## 官方接入资料

- [Claude Code Skills](https://code.claude.com/docs/en/skills)
- [Codex Skills 与本地发现目录](https://developers.openai.com/codex/skills/)
- [OpenAI Images 编辑接口与 GIF 预览参数](https://developers.openai.com/api/reference/resources/images/methods/edit)

第三方兼容网关以其实际文档为准；不硬编码某个模型版本或代理站点。
