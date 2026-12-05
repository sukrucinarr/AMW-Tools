import { app } from "../../scripts/app.js";
import { api } from "../../scripts/api.js";
import { SaveResults, downloadRoute, expandPrefix } from "./save_results.mjs";

const replacements = import("../../scripts/utils.js").then(module => module.applyTextReplacements).catch(() => null);
const views = new Map();
let activePromptId = null;
let historyTimer;
const cachedResults = node => node.graph === app.rootGraph ? app.nodeOutputs[String(node.id)]?.encrypt_save : undefined;

function createView(node) {
  const state = new SaveResults();
  state.expectPrompt(activePromptId);
  const root = document.createElement("div");
  root.className = "encrypt-save-results";
  Object.assign(root.style, { display: "flex", flexDirection: "column", height: "180px", maxHeight: "180px", overflow: "hidden", padding: "4px 6px", boxSizing: "border-box", gap: "4px", font: "12px system-ui", color: "var(--input-text, #ddd)" });
  const status = document.createElement("div");
  status.className = "encrypt-save-status";
  Object.assign(status.style, { flex: "0 0 auto", whiteSpace: "pre-wrap", overflowWrap: "anywhere", maxHeight: "72px", overflowY: "auto" });
  const notice = document.createElement("div");
  Object.assign(notice.style, { fontSize: "11px", overflowWrap: "anywhere", flex: "0 0 auto", maxHeight: "42px", overflowY: "auto" });
  const list = document.createElement("div");
  list.className = "encrypt-save-files";
  Object.assign(list.style, { overflowY: "auto", minHeight: "0", flex: "1 1 auto" });
  root.append(status, notice, list);
  const widget = node.addDOMWidget("encrypt_save_results", "div", root, {
    serialize: false, hideOnZoom: false, margin: 0, getMinHeight: () => 180, getMaxHeight: () => 180,
    getValue: () => "", setValue: () => {},
  });
  widget.serialize = false;
  widget.computeLayoutSize = () => ({ minHeight: 180, maxHeight: 180, minWidth: 240 });
  const requests = new Set();
  const rows = new Map();
  let disposed = false;
  const view = {
    state, lastResults: undefined,
    message(text, error = false) {
      if (disposed) return;
      notice.textContent = text;
      notice.style.color = error ? "#ef8080" : "var(--input-text, #ddd)";
      node.graph?.setDirtyCanvas(true);
    },
    render() {
      if (disposed) return;
      const result = state.snapshot();
      status.textContent = result.error || (result.history ? `已有保存结果：${result.saved} 张` :
        result.total ? `已保存 ${result.saved} / ${result.total} 张${result.running ? "…" : ""}` : "执行后保存为 .png.enc");
      status.dataset.state = result.error ? "error" : result.running ? "running" : result.total ? "complete" : "idle";
      status.style.color = result.error ? "#ef8080" : "var(--input-text, #ddd)";
      if (result.warnings.length) view.message(result.warnings.join("\n"));
      const wanted = new Set();
      for (const file of result.files) {
        const key = `${file.batch_id}/${file.index}`;
        wanted.add(key);
        if (rows.has(key)) continue;
        const row = document.createElement("div");
        Object.assign(row.style, { display: "flex", alignItems: "center", gap: "6px", minHeight: "24px" });
        const label = document.createElement("span");
        label.textContent = [file.subfolder, file.filename].filter(Boolean).join("/");
        label.title = label.textContent;
        Object.assign(label.style, { overflow: "hidden", whiteSpace: "nowrap", textOverflow: "ellipsis", flex: "1" });
        const link = document.createElement("a");
        link.textContent = "下载";
        link.href = api.apiURL(downloadRoute(file));
        link.download = file.filename;
        link.title = `下载 ${file.filename}`;
        Object.assign(link.style, { color: "#91caff", flex: "0 0 auto", textDecoration: "underline" });
        let pending = false;
        link.addEventListener("click", async event => {
          event.preventDefault(); event.stopPropagation();
          if (pending || disposed) return;
          pending = true;
          const controller = new AbortController(); requests.add(controller);
          try {
            const response = await api.fetchApi(downloadRoute(file), { method: "HEAD", cache: "no-store", signal: controller.signal });
            if (!response.ok) throw new Error(response.status === 404 ? "文件不存在，可能已被移动或删除" : `下载失败（HTTP ${response.status}）`);
            if (disposed || controller.signal.aborted) return;
            const download = document.createElement("a");
            download.href = link.href; download.download = file.filename; download.style.display = "none";
            document.body.append(download); download.click(); download.remove();
            view.message(`已开始下载 ${file.filename}`);
          } catch (error) {
            if (error.name !== "AbortError") view.message(error.message, true);
          } finally { requests.delete(controller); pending = false; }
        });
        row.append(label, link); list.append(row); rows.set(key, row);
      }
      for (const [key, row] of rows) if (!wanted.has(key)) { row.remove(); rows.delete(key); }
      node.graph?.setDirtyCanvas(true);
    },
    restore(values, history) {
      try { if (state.restore(values, history)) { view.message(""); view.render(); } }
      catch (error) { view.message(error.message, true); }
    },
    dispose() {
      disposed = true;
      for (const request of requests) request.abort();
      requests.clear(); rows.clear(); root.remove();
    },
  };
  view.render();
  return view;
}

function removeView(node) {
  views.get(node)?.dispose(); views.delete(node);
  if (!views.size) { clearInterval(historyTimer); historyTimer = null; }
}

function restoreHistory() {
  for (const [node, view] of views) {
    const results = cachedResults(node);
    if (results && results !== view.lastResults) {
      view.lastResults = results;
      const live = view.state.livePromptId === activePromptId && activePromptId;
      view.restore(results, !live);
    }
  }
}

api.addEventListener("execution_start", ({ detail }) => {
  activePromptId = detail.prompt_id;
  for (const view of views.values()) view.state.expectPrompt(activePromptId);
});
api.addEventListener("encrypt-save", ({ detail }) => {
  for (const [node, view] of views) {
    if (String(node.id) !== detail.node_id || node.graph !== app.rootGraph) continue;
    if (detail.event === "start" && detail.prompt_id === activePromptId) { view.lastResults = cachedResults(node); view.message(""); }
    try { if (view.state.receive(detail)) view.render(); }
    catch (error) { view.message(error.message, true); }
  }
});
for (const eventName of ["execution_error", "execution_interrupted"]) {
  api.addEventListener(eventName, ({ detail }) => {
    for (const [node, view] of views) {
      if (String(node.id) === String(detail.node_id) && node.graph === app.rootGraph &&
          view.state.fail(detail.prompt_id, detail.exception_message || "执行已取消，已保存文件保留")) view.render();
    }
  });
}

app.registerExtension({
  name: "Comfy.EncryptSave",
  beforeRegisterNodeDef(nodeType, nodeData) {
    if (nodeData.name !== "EncryptSaveImage") return;
    const created = nodeType.prototype.onNodeCreated;
    nodeType.prototype.onNodeCreated = function () {
      const result = created?.apply(this, arguments);
      const view = createView(this);
      views.set(this, view);
      const prefix = this.widgets?.find(widget => widget.name === "filename_prefix");
      if (prefix) prefix.serializeValue = async () => {
        try { return expandPrefix(prefix.value, this.graph ?? app.graph, await replacements); }
        catch (error) { view.message(error.message, true); throw error; }
      };
      this.setSize([Math.max(this.size[0], 360), Math.max(this.size[1], 290)]);
      historyTimer ??= setInterval(restoreHistory, 500);
      return result;
    };
    const executed = nodeType.prototype.onExecuted;
    nodeType.prototype.onExecuted = function (message) {
      const result = executed?.apply(this, arguments);
      const view = views.get(this);
      if (view && message?.encrypt_save) {
        view.lastResults = message.encrypt_save;
        view.restore(message.encrypt_save, view.state.livePromptId !== activePromptId);
      }
      return result;
    };
    const removed = nodeType.prototype.onRemoved;
    nodeType.prototype.onRemoved = function () { removeView(this); return removed?.apply(this, arguments); };
  },
  beforeConfigureGraph() {
    activePromptId = null;
    for (const node of [...views.keys()]) removeView(node);
  },
});
