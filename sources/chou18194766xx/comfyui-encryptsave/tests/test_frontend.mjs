import assert from "node:assert/strict";
import test from "node:test";
import { SaveResults, readBatch, downloadRoute, expandPrefix } from "../web/save_results.mjs";

const file = index => ({ index, filename: `图片_${index}.png.enc`, subfolder: "中文子目录", type: "output", bytes: 100 });
const batch = (id = "a", total = 2, promptId = "p1") => ({ version: 1, batch_id: id.repeat(32), prompt_id: promptId, total,
  status: "complete", saved_count: total, files: Array.from({ length: total }, (_, index) => file(index)), warnings: [] });

test("native download route preserves filenames without image conversion parameters", () => {
  const url = new URL(downloadRoute(file(0)), "https://example.test/base/");
  assert.equal(url.pathname, "/view");
  assert.equal(url.searchParams.get("filename"), "图片_0.png.enc");
  assert.equal(url.searchParams.get("subfolder"), "中文子目录");
  assert.equal(url.searchParams.get("type"), "output");
  assert.equal(url.searchParams.has("preview"), false);
  assert.equal(url.searchParams.has("channel"), false);
  for (const patch of [{ filename: "../x.png.enc" }, { filename: "x.png" }, { subfolder: "../outside" }, { subfolder: "C:/outside" }, { type: "input" }]) {
    assert.throws(() => downloadRoute({ ...file(0), ...patch }));
  }
});

test("filename serialization delegates native substitutions and fails explicitly if unavailable", () => {
  const graph = {};
  assert.equal(expandPrefix("%date:yyyy%/%Node.value%", graph, (actual, value) => { assert.equal(actual, graph); return value.replace("%date:yyyy%", "2026").replace("%Node.value%", "test"); }), "2026/test");
  assert.equal(expandPrefix("plain_%width%_%batch_num%", graph, null), "plain_%width%_%batch_num%");
  assert.throws(() => expandPrefix("%date:yyyy%", graph, null));
  assert.throws(() => expandPrefix("%Node.value%", graph, undefined));
});

test("mapped batches and cached history retain all file indices", () => {
  const state = new SaveResults();
  state.restore([batch("a", 2), batch("b", 1)]);
  assert.equal(state.snapshot().saved, 3);
  assert.equal(state.snapshot().history, true);
  assert.deepEqual(state.snapshot().files.map(value => [value.batch_id[0], value.index]), [["a", 0], ["a", 1], ["b", 0]]);
  assert.throws(() => state.restore([batch(), batch()]));
});

test("streamed progress ignores stale events, preserves partial failure and blocks old history", () => {
  const state = new SaveResults();
  state.restore([batch("b", 2, "old")]);
  state.expectPrompt("p1");
  const start = { version: 1, batch_id: "a".repeat(32), prompt_id: "p1", event: "start", total: 3, saved_count: 0 };
  assert.equal(state.receive({ ...start, prompt_id: "old" }), false);
  state.receive(start);
  state.receive({ ...start, event: "saved", file: file(0), saved_count: 1, warnings: [] });
  assert.equal(state.snapshot().saved, 1);
  assert.equal(state.restore([batch("b", 2, "old")]), false);
  state.receive({ ...start, event: "failed", status: "failed", saved_count: 1, files: [file(0)], warnings: [], error: "disk full" });
  assert.equal(state.snapshot().error, "disk full");
  assert.equal(state.snapshot().files.length, 1);
  assert.equal(state.restore([batch()]), false);
  state.expectPrompt("p2");
  state.receive({ ...start, prompt_id: "p2", batch_id: "c".repeat(32) });
  assert.equal(state.snapshot().error, "");
  assert.equal(state.snapshot().saved, 0);
});

test("successful completion reconciles all files even if intermediate notifications were missing", () => {
  const state = new SaveResults(); state.expectPrompt("p1");
  state.receive({ ...batch(), event: "complete" });
  assert.equal(state.snapshot().saved, 2);
  assert.equal(state.snapshot().running, false);
  assert.equal(state.receive({ ...batch(), event: "start" }), false);
  assert.equal(state.snapshot().saved, 2);
});

test("malformed results and conflicting progress fail rather than report false success", () => {
  for (const mutate of [b => b.files.pop(), b => b.files[1].index = 0, b => b.saved_count = 1, b => b.version = 2, b => b.total = 0,
    b => b.files[0].bytes = Infinity, b => b.warnings = [3]]) {
    const value = batch(); mutate(value); assert.throws(() => readBatch(value));
  }
  const state = new SaveResults(); state.expectPrompt("p1");
  state.receive({ ...batch(), event: "start" });
  assert.throws(() => state.receive({ ...batch(), event: "saved", saved_count: 2, file: file(1) }));
  state.fail("p1", "invalid input");
  assert.equal(state.snapshot().error, "invalid input");
});
