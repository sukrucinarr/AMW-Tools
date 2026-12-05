import { test } from "node:test";
import assert from "node:assert/strict";
import { agentRepositories, repositorySettings } from "../src/agent-target.ts";

test("uses mapped team repo, preserves choices, and does not expose credential", () => {
  const settings = repositorySettings({ apiKey: "TOP_SECRET", repos: { sk: "~/Desktop/project" }, repoChoices: ["~/Desktop/other", "~/Desktop/project"] }, "/home/person");
  assert.deepEqual(agentRepositories("SK", { cwd: "/repo/current", on: "remote" }, settings), [
    { cwd: "/home/person/Desktop/project", on: null },
    { cwd: "/home/person/Desktop/other", on: null },
  ]);
  assert.ok(!JSON.stringify(settings).includes("TOP_SECRET"));
});

test("uses active remote space when no team mapping and rejects invalid paths", () => {
  const settings = repositorySettings({ repos: { sk: 123 }, repoChoices: [null, 23, "/repo/choice"] }, "/home/person");
  assert.deepEqual(agentRepositories("SK", { cwd: "/remote/repo", on: "server" }, settings), [
    { cwd: "/remote/repo", on: "server" }, { cwd: "/repo/choice", on: null },
  ]);
  assert.deepEqual(agentRepositories("SK", null, repositorySettings(null, "/home/person")), []);
  assert.deepEqual(agentRepositories("SK", { cwd: "/current", on: null }, settings,
    [{ cwd: "/project/other", on: null }, { cwd: "/current", on: null }]), [
    { cwd: "/current", on: null }, { cwd: "/project/other", on: null }, { cwd: "/repo/choice", on: null },
  ]);
});
