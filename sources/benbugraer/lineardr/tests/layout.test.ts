import { test } from "node:test";
import assert from "node:assert/strict";
import { readFileSync } from "node:fs";
const layout = JSON.parse(readFileSync(new URL("../examples/dev-lineardr.json", import.meta.url), "utf8"));
type Node = { id?: string; type?: string; content?: { mod?: string }; children?: Node[] };
const find = (node: Node, id: string): Node | undefined => node.id === id ? node : node.children?.map((child) => find(child, id)).find((child) => child !== undefined);

test("the optional dev layout routes the right panel's Linear tab to Lineardr", () => {
  assert.equal(find(layout, "tabs")?.content?.mod, "lineardr-tabs");
  assert.equal(find(layout, "linear")?.content?.mod, "lineardr");
  assert.equal(find(layout, "panel-body")?.type, "stack");
  assert.equal(find(layout, "panel")?.type, "column");
  const keys = JSON.parse(readFileSync(new URL("../examples/keys.dev-lineardr.json", import.meta.url), "utf8"));
  assert.equal(keys["layout:dev-lineardr"]["ctrl-shift-y"], "lineardr-tabs.linear");
});
