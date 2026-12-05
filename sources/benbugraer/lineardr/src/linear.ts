import { Effect, Redacted, Schema } from "effect";

/** Linear API endpoint. */
export const endpoint = "https://api.linear.app/graphql";
const Member = Schema.Struct({ id: Schema.String, name: Schema.String });
const State = Schema.Struct({ id: Schema.String, name: Schema.String, type: Schema.String, color: Schema.NullOr(Schema.String) });
const Label = Schema.Struct({ id: Schema.String, name: Schema.String, color: Schema.String });
const Team = Schema.Struct({ id: Schema.String, key: Schema.String, name: Schema.String, states: Schema.Struct({ nodes: Schema.Array(State) }), members: Schema.Struct({ nodes: Schema.Array(Member) }) });
const TeamSummary = Schema.Struct({ id: Schema.String, key: Schema.String, name: Schema.String });
const Issue = Schema.Struct({ id: Schema.String, identifier: Schema.String, title: Schema.String, description: Schema.NullOr(Schema.String), branchName: Schema.NullOr(Schema.String), url: Schema.String, priority: Schema.Number, updatedAt: Schema.String, state: State, team: Schema.Struct({ id: Schema.String, key: Schema.String }), assignee: Schema.NullOr(Member), labels: Schema.Struct({ nodes: Schema.Array(Label) }) });
const Comment = Schema.Struct({ id: Schema.String, body: Schema.String, createdAt: Schema.String, user: Schema.NullOr(Member) });
const PageInfo = Schema.Struct({ hasNextPage: Schema.Boolean, endCursor: Schema.NullOr(Schema.String) });
type ListData = Schema.Schema.Type<typeof ListResponse>;
type TeamsData = Schema.Schema.Type<typeof TeamsResponse>;
type DetailData = Schema.Schema.Type<typeof DetailResponse>;
const ListResponse = Schema.Struct({ viewer: Schema.Struct({ id: Schema.String, assignedIssues: Schema.Struct({ nodes: Schema.Array(Issue), pageInfo: PageInfo }) }) });
const TeamsResponse = Schema.Struct({ teams: Schema.Struct({ nodes: Schema.Array(TeamSummary), pageInfo: PageInfo }) });
const TeamResponse = Schema.Struct({ team: Schema.NullOr(Team) });
const DetailResponse = Schema.Struct({ issue: Schema.NullOr(Schema.extend(Issue, Schema.Struct({ comments: Schema.Struct({ nodes: Schema.Array(Comment), pageInfo: PageInfo }) }))) });
const MutationResponse = Schema.Struct({ success: Schema.Boolean, issue: Schema.NullOr(Issue) });
const CommentResponse = Schema.Struct({ success: Schema.Boolean });

/** Parsed Linear issue. */
export type LinearIssue = Schema.Schema.Type<typeof Issue>;
/** Parsed Linear team and editable workflow options. */
export type LinearTeam = Schema.Schema.Type<typeof Team>;
/** Parsed issue comment. */
export type LinearComment = Schema.Schema.Type<typeof Comment>;
/** Known integration failure; never includes a credential or raw response. */
export class LinearFailure extends Error {
  readonly _tag = "LinearFailure" as const;
  constructor(readonly operation: string, message: string) { super(message); }
}

const LIST = `query LineardrList($after: String) {
  viewer { id assignedIssues(first: 50, after: $after, orderBy: updatedAt) { nodes {
    id identifier title description branchName url priority updatedAt state { id name type color }
    team { id key } assignee { id name } labels { nodes { id name color } }
  } pageInfo { hasNextPage endCursor } } }
}`;
const TEAMS = `query LineardrTeams($after: String) { teams(first: 50, after: $after) { nodes { id key name } pageInfo { hasNextPage endCursor } } }`;
const TEAM = `query LineardrTeam($id: String!) { team(id: $id) { id key name states { nodes { id name type color } } members { nodes { id name } } } }`;
const DETAIL = `query LineardrDetail($id: String!, $after: String) {
  issue(id: $id) { id identifier title description branchName url priority updatedAt state { id name type color }
    team { id key } assignee { id name } labels { nodes { id name color } }
    comments(first: 100, after: $after) { nodes { id body createdAt user { id name } } pageInfo { hasNextPage endCursor } }
  }
}`;
const CREATE = `mutation LineardrCreate($input: IssueCreateInput!) { issueCreate(input: $input) {
  success issue { id identifier title description branchName url priority updatedAt state { id name type color }
    team { id key } assignee { id name } labels { nodes { id name color } } }
} }`;
const UPDATE = `mutation LineardrUpdate($id: String!, $input: IssueUpdateInput!) { issueUpdate(id: $id, input: $input) {
  success issue { id identifier title description branchName url priority updatedAt state { id name type color }
    team { id key } assignee { id name } labels { nodes { id name color } } }
} }`;
const COMMENT = `mutation LineardrComment($input: CommentCreateInput!) { commentCreate(input: $input) { success } }`;

type Fetcher = typeof fetch;
/** Network adapter: parses every Linear response and classifies expected failures. */
export class LinearClient {
  constructor(private readonly key: Redacted.Redacted<string>, private readonly transport: Fetcher = fetch) {}

  private request<A, I>(operation: string, query: string, variables: Record<string, unknown>, schema: Schema.Schema<A, I>) {
    return Effect.tryPromise({
      try: async () => {
        const response = await this.transport(endpoint, { method: "POST", headers: { "Content-Type": "application/json", Authorization: Redacted.value(this.key) }, body: JSON.stringify({ query, variables }) });
        if (!response.ok) {
          const body: unknown = await response.json().catch(() => null);
          const messages = Schema.decodeUnknownOption(Schema.Struct({ errors: Schema.Array(Schema.Struct({ message: Schema.String })) }))(body);
          const reason = messages._tag === "Some" ? messages.value.errors[0]?.message : undefined;
          // Do not echo request payloads or credentials returned by upstream errors.
          const safeReason = reason?.replaceAll(Redacted.value(this.key), "<REDACTED>");
          throw new LinearFailure(operation, response.status === 401 ? "Invalid Linear API key" : safeReason ?? `Linear HTTP ${response.status}`);
        }
        return response.json() as Promise<unknown>;
      },
      catch: (cause) => cause instanceof LinearFailure ? cause : new LinearFailure(operation, "Cannot reach Linear. Check your connection."),
    }).pipe(Effect.flatMap((raw) => Effect.try({
      try: () => {
        if (typeof raw !== "object" || raw === null) throw new Error("Invalid response");
        const envelope = raw as { errors?: Array<{ message?: string }>; data?: Record<string, unknown> };
        if (envelope.errors?.length) throw new LinearFailure(operation, envelope.errors[0]?.message ?? "Linear rejected the request");
        return Schema.decodeUnknownSync(schema)(envelope.data);
      },
      catch: (cause) => cause instanceof LinearFailure ? cause : new LinearFailure(operation, "Unexpected Linear response shape"),
    })));
  }

  /** Load assigned issues and team summaries in separate bounded GraphQL queries. */
  list() {
    return Effect.gen(this, function* () {
      let cursor: string | null = null;
      const issues: LinearIssue[] = [];
      for (let page = 0; page < 20; page++) {
        const data: ListData = yield* this.request("list", LIST, { after: cursor }, ListResponse);
        issues.push(...data.viewer.assignedIssues.nodes);
        const info = data.viewer.assignedIssues.pageInfo;
        if (!info.hasNextPage) break;
        if (!info.endCursor || info.endCursor === cursor) return yield* Effect.fail(new LinearFailure("list", "Linear returned an invalid page cursor"));
        cursor = info.endCursor;
      }
      cursor = null;
      const teams: LinearTeam[] = [];
      for (let page = 0; page < 10; page++) {
        const data: TeamsData = yield* this.request("teams", TEAMS, { after: cursor }, TeamsResponse);
        teams.push(...data.teams.nodes.map((team) => ({ ...team, states: { nodes: [] }, members: { nodes: [] } })));
        const info = data.teams.pageInfo;
        if (!info.hasNextPage) break;
        if (!info.endCursor || info.endCursor === cursor) return yield* Effect.fail(new LinearFailure("teams", "Linear returned an invalid page cursor"));
        cursor = info.endCursor;
      }
      return { issues, teams };
    });
  }

  /** Fetch workflow states and members only for the team being edited. */
  team(id: string) {
    return this.request("team", TEAM, { id }, TeamResponse).pipe(Effect.flatMap((data) => data.team ? Effect.succeed(data.team) : Effect.fail(new LinearFailure("team", "Team not found"))));
  }

  /** Load one issue and its comments (up to 500). */
  detail(id: string) {
    return Effect.gen(this, function* () {
      let cursor: string | null = null;
      let issue: Schema.Schema.Type<typeof DetailResponse>["issue"] = null;
      const comments: LinearComment[] = [];
      for (let page = 0; page < 5; page++) {
        const data: DetailData = yield* this.request("detail", DETAIL, { id, after: cursor }, DetailResponse);
        if (!data.issue) return yield* Effect.fail(new LinearFailure("detail", "Issue not found or not accessible"));
        issue = data.issue;
        comments.push(...data.issue.comments.nodes);
        const info = data.issue.comments.pageInfo;
        if (!info.hasNextPage) break;
        if (!info.endCursor || info.endCursor === cursor) return yield* Effect.fail(new LinearFailure("detail", "Linear returned an invalid comment cursor"));
        cursor = info.endCursor;
      }
      if (issue === null) return yield* Effect.fail(new LinearFailure("detail", "Issue not found"));
      return { issue, comments };
    });
  }

  /** Create a Linear issue. */
  create(input: { teamId: string; title: string; description: string }) {
    return this.request("create", CREATE, { input }, Schema.Struct({ issueCreate: MutationResponse })).pipe(Effect.flatMap((data) => data.issueCreate.success && data.issueCreate.issue ? Effect.succeed(data.issueCreate.issue) : Effect.fail(new LinearFailure("create", "Linear did not create the issue"))));
  }

  /** Update one issue using only explicitly changed fields. */
  update(id: string, input: Record<string, unknown>) {
    return this.request("update", UPDATE, { id, input }, Schema.Struct({ issueUpdate: MutationResponse })).pipe(Effect.flatMap((data) => data.issueUpdate.success && data.issueUpdate.issue ? Effect.succeed(data.issueUpdate.issue) : Effect.fail(new LinearFailure("update", "Linear did not update the issue"))));
  }

  /** Add a comment to an issue. */
  comment(issueId: string, body: string) {
    return this.request("comment", COMMENT, { input: { issueId, body } }, Schema.Struct({ commentCreate: CommentResponse })).pipe(Effect.flatMap((data) => data.commentCreate.success ? Effect.succeed(void 0) : Effect.fail(new LinearFailure("comment", "Linear did not post the comment"))));
  }
}
