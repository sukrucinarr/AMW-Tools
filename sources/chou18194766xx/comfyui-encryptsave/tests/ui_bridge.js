import { app } from "../../scripts/app.js";
import { api } from "../../scripts/api.js";

if (new URL(location.href).searchParams.has("encrypt-save-test")) {
  app.registerExtension({
    name: "EncryptSave.LocalTest",
    setup() {
      let lastGood;
      let lastWorkflow;
      const toolbar = document.createElement("div");
      toolbar.id = "save-test-toolbar";
      Object.assign(toolbar.style, { position: "fixed", left: "90px", top: "90px", zIndex: 9999, padding: "8px", display: "flex", gap: "8px", background: "#203142", color: "white" });
      const output = document.createElement("span"); output.id = "save-test-output";
      const run = async () => { await app.queuePrompt(0, 1); };
      function button(text, action) {
        const element = document.createElement("button"); element.textContent = text;
        element.onclick = async () => { try { await action(); } catch (error) { output.textContent = error.message; } };
        toolbar.append(element);
      }
      const prepare = async (count = 2) => {
        await app.loadGraphData({ last_node_id: 2, last_link_id: 1, version: 0.4,
          nodes: [
            { id: 1, type: "SaveTestImage", pos: [80, 190], size: [300, 230], flags: {}, order: 0, mode: 0, inputs: [], outputs: [{ name: "IMAGE", type: "IMAGE", links: [1], slot_index: 0 }], properties: { "Node name for S&R": "SaveSource" }, widgets_values: [count, count === 100 ? 1024 : 96, count === 100 ? 1024 : 64, "RGBA", -1, 0] },
            { id: 2, type: "EncryptSaveImage", pos: [455, 190], size: [440, 350], flags: {}, order: 1, mode: 0, inputs: [{ name: "images", type: "IMAGE", link: 1 }], outputs: [{ name: "images", type: "IMAGE", links: null, slot_index: 0 }], properties: {}, widgets_values: ["ui-%date:yyyyMMdd%/v%SaveSource.variant%_image"] },
          ], links: [[1, 1, 0, 2, 0, "IMAGE"]], groups: [], config: {}, extra: { ds: { scale: 1, offset: [0, 0] } },
        });
        output.textContent = "测试工作流就绪";
      };
      button("准备保存测试", () => prepare());
      button("运行保存测试", run);
      button("100 张测试", async () => { await prepare(100); await run(); });
      button("第3张失败", async () => {
        const source = app.graph.getNodeById(1);
        source.widgets.find(widget => widget.name === "count").value = 4;
        source.widgets.find(widget => widget.name === "fail_at").value = 2;
        source.widgets.find(widget => widget.name === "variant").value += 1;
        await run();
      });
      button("失败后重试", async () => {
        const source = app.graph.getNodeById(1);
        source.widgets.find(widget => widget.name === "fail_at").value = -1;
        await run();
      });
      button("恢复保存历史", async () => {
        if (!lastGood || !lastWorkflow) throw new Error("还没有成功结果");
        const restored = structuredClone(lastGood);
        await app.loadGraphData(structuredClone(lastWorkflow));
        app.nodeOutputs["2"] = restored;
        output.textContent = "已恢复历史，没有重新排队";
      });
      toolbar.append(output); document.body.append(toolbar);
      api.addEventListener("executed", ({ detail }) => {
        if (String(detail.node) === "2" && detail.output?.encrypt_save) {
          lastGood = structuredClone(detail.output);
          lastWorkflow = app.graph.serialize();
          output.textContent = `成功 ${detail.output.encrypt_save.reduce((sum, batch) => sum + batch.saved_count, 0)} 张`;
        }
      });
    },
  });
}
