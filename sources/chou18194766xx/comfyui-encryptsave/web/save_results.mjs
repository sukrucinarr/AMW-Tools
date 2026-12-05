const MAX_FILE_BYTES = 512 * 1024 * 1024 + 48;
const integer = value => Number.isSafeInteger(value) && value >= 0;
const batchId = value => typeof value === "string" && /^[0-9a-f]{32}$/.test(value);

export function readFile(file, total) {
  if (!file || !integer(file.index) || file.index >= total || file.type !== "output" ||
      !integer(file.bytes) || file.bytes < 56 || file.bytes > MAX_FILE_BYTES ||
      typeof file.filename !== "string" || !file.filename.endsWith(".png.enc") || /[/\\\x00-\x1f]/.test(file.filename) ||
      typeof file.subfolder !== "string" || /^[/\\]|^[a-z]:/i.test(file.subfolder) || /[\\\x00-\x1f]/.test(file.subfolder) ||
      (file.subfolder && file.subfolder.split("/").some(part => !part || part === "." || part === ".."))) {
    throw new Error("保存文件描述无效");
  }
  return { index: file.index, filename: file.filename, subfolder: file.subfolder, type: "output", bytes: file.bytes };
}

export function downloadRoute(file) {
  const valid = readFile(file, file.index + 1);
  return `/view?${new URLSearchParams({ filename: valid.filename, subfolder: valid.subfolder, type: "output" })}`;
}

export function expandPrefix(value, graph, helper) {
  if (typeof value !== "string") throw new Error("文件名前缀必须是字符串");
  if (typeof helper === "function") return helper(graph, value);
  if (/%date:[^%]*%|%[^%]*\.[^%]*%/.test(value)) {
    throw new Error("当前前端无法展开日期或节点变量，请升级兼容前端或使用普通前缀");
  }
  return value;
}

function warningsOf(value = []) {
  if (!Array.isArray(value) || value.some(warning => typeof warning !== "string")) throw new Error("保存警告格式无效");
  return [...value];
}

export function readBatch(value) {
  if (!value || value.version !== 1 || !batchId(value.batch_id) || !integer(value.total) || !value.total ||
      !["complete", "failed", "cancelled"].includes(value.status) || !integer(value.saved_count) ||
      value.saved_count > value.total || !Array.isArray(value.files) || value.files.length !== value.saved_count ||
      (value.status === "complete" && value.saved_count !== value.total)) throw new Error("保存批次描述无效");
  const files = value.files.map(file => readFile(file, value.total));
  if (files.some((file, index) => file.index !== index)) throw new Error("保存文件的顺序或数量无效");
  return { ...value, files, warnings: warningsOf(value.warnings) };
}

export class SaveResults {
  constructor() {
    this.batches = new Map();
    this.promptId = null;
    this.livePromptId = null;
    this.history = false;
    this.error = "";
  }

  expectPrompt(promptId) { this.promptId = promptId; }

  receive(event) {
    if (!this.promptId || event?.prompt_id !== this.promptId) return false;
    if (event.version !== 1 || !batchId(event.batch_id) || !integer(event.total) || !event.total) throw new Error("保存进度格式无效");
    if (this.livePromptId !== this.promptId) {
      this.batches.clear(); this.error = ""; this.livePromptId = this.promptId; this.history = false;
    }
    const existing = this.batches.get(event.batch_id);
    if (event.event === "start") {
      if (existing) return false;
      this.batches.set(event.batch_id, { version: 1, batch_id: event.batch_id, prompt_id: event.prompt_id,
        total: event.total, saved_count: 0, files: [], warnings: [], status: "running" });
    } else if (event.event === "saved") {
      if (!existing || existing.status !== "running") return false;
      const file = readFile(event.file, existing.total);
      if (file.index < existing.files.length) {
        if (JSON.stringify(file) !== JSON.stringify(existing.files[file.index])) throw new Error("重复的保存进度内容不一致");
        return false;
      }
      if (file.index !== existing.files.length || event.saved_count !== file.index + 1 || event.total !== existing.total) throw new Error("保存进度丢失或顺序无效");
      existing.files.push(file); existing.saved_count = event.saved_count; existing.warnings = warningsOf(event.warnings);
    } else if (event.event === "complete" || event.event === "failed") {
      const batch = readBatch(event);
      if (existing && existing.status !== "running") return false;
      this.batches.set(batch.batch_id, batch);
      if (batch.status !== "complete") this.error = typeof batch.error === "string" ? batch.error : "保存失败";
    } else return false;
    return true;
  }

  restore(values, history = true) {
    if (!Array.isArray(values) || !values.length) throw new Error("保存结果为空或格式无效");
    const batches = values.map(readBatch);
    if (new Set(batches.map(batch => batch.batch_id)).size !== batches.length) throw new Error("保存批次重复");
    if (this.livePromptId === this.promptId && this.livePromptId &&
        (batches.some(batch => batch.prompt_id !== this.livePromptId) || this.error)) return false;
    this.batches = new Map(batches.map(batch => [batch.batch_id, batch]));
    this.history = history;
    this.error = batches.find(batch => batch.status !== "complete")?.error || "";
    return true;
  }

  fail(promptId, message) {
    if (promptId !== this.promptId) return false;
    if (this.livePromptId !== promptId) { this.batches.clear(); this.livePromptId = promptId; }
    this.history = false;
    this.error ||= message;
    for (const batch of this.batches.values()) if (batch.status === "running") batch.status = "failed";
    return true;
  }

  snapshot() {
    const batches = [...this.batches.values()];
    return {
      total: batches.reduce((sum, batch) => sum + batch.total, 0),
      saved: batches.reduce((sum, batch) => sum + batch.saved_count, 0),
      running: batches.some(batch => batch.status === "running"),
      files: batches.flatMap(batch => batch.files.map(file => ({ ...file, batch_id: batch.batch_id }))),
      warnings: [...new Set(batches.flatMap(batch => batch.warnings))],
      error: this.error, history: this.history,
    };
  }
}
