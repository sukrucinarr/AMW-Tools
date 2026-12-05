import { test } from "node:test";
import assert from "node:assert/strict";
import { Effect, Redacted } from "effect";
import { LinearClient } from "../src/linear.ts";

const issue = { id: "i-1", identifier: "DEV-1", title: "Original", description: null, branchName: null, url: "https://linear.app/example/issue/DEV-1", priority: 2, updatedAt: "2025-01-01", state: { id: "s-1", name: "Todo", type: "unstarted", color: "#ddd" }, team: { id: "t-1", key: "DEV" }, assignee: null, labels: { nodes: [] } };
const reply = (data: unknown, status = 200) => new Response(JSON.stringify(data), { status, headers: { "Content-Type": "application/json" } });
const client = (transport: typeof fetch) => new LinearClient(Redacted.make("secret"), transport);
const requestBody = (init?: { body?: unknown }) => {
  if (typeof init?.body !== "string") throw new Error("Expected a JSON request body");
  return JSON.parse(init.body) as { query: string; variables: { after?: string; input: { title: string } } };
};

test("lists assigned issues across pages and parses teams", async () => {
  const requests: ReturnType<typeof requestBody>[] = [];
  const api = client(async (_url, init) => {
    const current = requestBody(init);
    requests.push(current);
    if (current.query.includes("teams(")) return reply({ data: { teams: { nodes: [{ id: "t-1", key: "DEV", name: "Development" }], pageInfo: { hasNextPage: false, endCursor: null } } } });
    if (current.query.includes("members")) return reply({ errors: [{ message: "Query too complex" }] }, 400);
    return reply({ data: { viewer: { id: "u-1", assignedIssues: { nodes: [issue], pageInfo: { hasNextPage: requests.length === 1, endCursor: requests.length === 1 ? "next" : null } } } } });
  });
  const result = await Effect.runPromise(api.list());
  assert.equal(result.issues.length, 2);
  assert.equal(requests[1].variables.after, "next");
  assert.equal(result.teams[0].key, "DEV");
});

test("team choices are fetched on demand without a complex list query", async () => {
  const api = client(async (_url, init) => {
    const query = requestBody(init).query;
    assert.ok(query.includes("team(id:"));
    return reply({ data: { team: { id: "t-1", key: "DEV", name: "Development", states: { nodes: [] }, members: { nodes: [] } } } });
  });
  assert.equal((await Effect.runPromise(api.team("t-1"))).id, "t-1");
});

test("mutation sends variables, not interpolated GraphQL, and handles success=false", async () => {
  let request: ReturnType<typeof requestBody> | undefined;
  const api = client(async (_url, init) => { request = requestBody(init); return reply({ data: { issueUpdate: { success: false, issue: null } } }); });
  const outcome = await Effect.runPromise(Effect.either(api.update("i-1", { title: "A \"quoted\" title" })));
  assert.equal(outcome._tag, "Left");
  assert.equal(outcome.left._tag, "LinearFailure");
  assert.equal(request?.variables.input.title, "A \"quoted\" title");
  assert.ok(!request?.query.includes("quoted"));
});

test("GraphQL errors and malformed responses are typed failures without leaking credentials", async () => {
  for (const response of [reply({ errors: [{ message: "Denied" }] }), reply({ data: { issueCreate: { success: true } } }), reply({}, 401)]) {
    const outcome = await Effect.runPromise(Effect.either(client(async () => response).create({ teamId: "t-1", title: "Test", description: "" })));
    assert.equal(outcome._tag, "Left");
    assert.equal(outcome.left._tag, "LinearFailure");
    assert.ok(!outcome.left.message.includes("secret"));
  }
});
