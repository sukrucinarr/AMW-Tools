import { View, div } from "gpui-kit";
import { h_flex, v_flex, Input, InputState, Textarea, TextareaState, TextView } from "gpui-base";
import { appHome, readTextFile, theme, home, spaces, panes, focused, openOverlay } from "herdr";
import { Effect, Redacted } from "effect";
import { LinearClient, type LinearIssue, type LinearTeam, type LinearComment } from "./linear";
import { agentRepositories, repositorySettings, type RepositorySettings, type Repository } from "./agent-target";

type Screen = "list" | "detail" | "create" | "edit";
const priorities = ["No priority", "Urgent", "High", "Medium", "Low"];
// SAFETY: Herdr's theme palette consists of hex colors; its declaration is less precise than GPUI's color type.
type Palette = Record<string, `#${string}`>;
const color = (value: string | null, fallback: `#${string}`): `#${string}` => value?.startsWith("#") ? value as `#${string}` : fallback;

/** Native Herdr panel for managing Linear issues without leaving the app. */
export default class Lineardr extends View {
  private screen: Screen = "list";
  private client: LinearClient | null = null;
  private issues: ReadonlyArray<LinearIssue> = [];
  private teams: ReadonlyArray<LinearTeam> = [];
  private selected: LinearIssue | null = null;
  private comments: ReadonlyArray<LinearComment> = [];
  private teamId = "";
  private stateId = "";
  private assigneeId = "";
  private priority = 0;
  private search!: ReturnType<typeof InputState.new>;
  private title!: ReturnType<typeof InputState.new>;
  private description!: ReturnType<typeof TextareaState.new>;
  private note!: ReturnType<typeof TextareaState.new>;
  private filter = "";
  private status = "all";
  private busy = false;
  private error = "";
  private generation = 0;
  private repositories: RepositorySettings = { repos: {}, repoChoices: [] };

  override init(_props: unknown, cx: any) {
    this.search = InputState.new({ placeholder: "Filter by ID or title" });
    this.title = InputState.new({ placeholder: "Issue title" });
    this.description = TextareaState.new({ placeholder: "Description (Markdown)", rows: 8 });
    this.note = TextareaState.new({ placeholder: "Write a comment", rows: 3 });
    this.search.on("change", (_event, context) => { this.filter = this.search.value(); context.notify(); });
    this.load(cx);
    cx.timer.every(60000, (context: any) => { if (this.screen === "list" && !this.busy) this.load(context); });
  }

  private task(cx: any, work: (client: LinearClient) => Effect.Effect<unknown, Error>, done: (value: any, cx: any) => void) {
    if (this.busy) return;
    this.busy = true; this.error = "";
    const generation = ++this.generation;
    cx.spawn(async (context: any) => {
      try {
        const client = this.client;
        if (!client) throw new Error("Linear API key not configured");
        const result = await Effect.runPromise(Effect.either(work(client)));
        if (generation !== this.generation) return;
        if (result._tag === "Left") this.error = result.left.message;
        else { this.busy = false; done(result.right, context); }
      } catch (cause) {
        if (generation === this.generation) this.error = cause instanceof Error ? cause.message : "Unexpected error";
      } finally { if (generation === this.generation) { this.busy = false; context.notify(); } }
    });
    cx.notify();
  }

  private load(cx: any) {
    if (this.busy) return;
    this.busy = true; this.error = "";
    const generation = ++this.generation;
    cx.spawn(async (context: any) => {
      try {
        // Credentials stay in the Herdr configuration directory, not in the mod or shared state.
        const own = await readTextFile(`${appHome()}/lineardr.json`);
        const existing = await readTextFile(`${appHome()}/linear.json`);
        const raw = own ?? existing;
        const config: unknown = raw ? JSON.parse(raw) : null;
        // A dedicated credential file can coexist with the original panel's repo mapping.
        let legacy: unknown = null;
        try { legacy = existing ? JSON.parse(existing) : null; } catch { /* Optional mapping only. */ }
        const original = repositorySettings(legacy, home());
        const dedicated = repositorySettings(config, home());
        this.repositories = { repos: { ...original.repos, ...dedicated.repos }, repoChoices: [...new Set([...original.repoChoices, ...dedicated.repoChoices])] };
        if (!config || typeof config !== "object" || !("apiKey" in config) || typeof config.apiKey !== "string" || !config.apiKey.trim()) throw new Error("Set apiKey in ~/.config/herdr-app/lineardr.json (mode 0600), or use an existing linear.json");
        const client = new LinearClient(Redacted.make(config.apiKey.trim()));
        const result = await Effect.runPromise(Effect.either(client.list()));
        if (generation !== this.generation) return;
        this.client = client;
        if (result._tag === "Left") this.error = result.left.message;
        else { this.issues = result.right.issues; this.teams = result.right.teams; }
      } catch (cause) { if (generation === this.generation) this.error = cause instanceof Error ? cause.message : "Cannot load configuration"; }
      finally { if (generation === this.generation) { this.busy = false; context.notify(); } }
    });
    cx.notify();
  }

  private open(issue: LinearIssue, cx: any) {
    this.selected = issue; this.comments = []; this.screen = "detail";
    this.task(cx, (client) => client.detail(issue.id), (result: { issue: LinearIssue; comments: ReadonlyArray<LinearComment> }) => {
      this.selected = result.issue; this.comments = result.comments;
    });
  }

  private form(screen: "create" | "edit", cx: any) {
    this.screen = screen; this.error = "";
    const issue = screen === "edit" ? this.selected : null;
    this.teamId = issue?.team.id ?? this.teams[0]?.id ?? "";
    this.stateId = issue?.state.id ?? "";
    this.assigneeId = issue?.assignee?.id ?? "";
    this.priority = issue?.priority ?? 0;
    this.title.set_value(issue?.title ?? ""); this.description.set_value(issue?.description ?? "");
    cx.notify();
    this.loadTeam(this.teamId, cx);
  }

  private loadTeam(id: string, cx: any) {
    if (!id) return;
    this.task(cx, (client) => client.team(id), (team: LinearTeam, context: any) => {
      this.teams = this.teams.map((item) => item.id === team.id ? team : item);
      context.notify();
    });
  }

  private save(cx: any) {
    const title = this.title.value().trim();
    if (!title || !this.teamId) { this.error = "A team and title are required"; cx.notify(); return; }
    const description = this.description.value();
    if (this.screen === "create") {
      this.task(cx, (client) => client.create({ teamId: this.teamId, title, description }), (issue: LinearIssue, context: any) => {
        this.issues = [issue, ...this.issues]; this.open(issue, context);
      });
    } else if (this.selected) {
      const before = this.selected;
      const input: Record<string, unknown> = {};
      if (title !== before.title) input.title = title;
      if (description !== (before.description ?? "")) input.description = description;
      if (this.stateId && this.stateId !== before.state.id) input.stateId = this.stateId;
      if (this.assigneeId !== (before.assignee?.id ?? "")) input.assigneeId = this.assigneeId || null;
      if (this.priority !== before.priority) input.priority = this.priority;
      if (!Object.keys(input).length) { this.screen = "detail"; cx.notify(); return; }
      this.task(cx, (client) => client.update(before.id, input), (issue: LinearIssue, context: any) => {
        this.selected = issue; this.issues = this.issues.map((item) => item.id === issue.id ? issue : item);
        this.screen = "detail"; context.notify();
      });
    }
  }

  private post(cx: any) {
    const body = this.note.value().trim(), issue = this.selected;
    if (!body || !issue) return;
    this.task(cx, (client) => client.comment(issue.id, body), (_value: unknown, context: any) => {
      this.note.set_value(""); this.open(issue, context);
    });
  }

  private agentLocation(): Repository | null {
    const active = spaces().find((space) => space.active), focus = focused();
    const pane = focus?.pane ? panes().find((candidate) => candidate.pane === focus.pane) : null;
    const on = focus?.pane === null && focus.terminal?.includes("/") ? focus.terminal.split("/")[0] : active?.machine ?? null;
    const cwd = pane?.cwd || focus?.cwd || active?.folder;
    return cwd ? { cwd, on } : null;
  }

  private startAgent(issue: LinearIssue) {
    const workspaces = spaces().filter((space) => !!space.folder).map((space) => ({ cwd: space.folder, on: space.machine }));
    const repos = agentRepositories(issue.team.key, this.agentLocation(), this.repositories, workspaces);
    openOverlay({ mod: "linear-agent", kind: "dialog", width: 640, height: 860,
      props: { issue: { identifier: issue.identifier, title: issue.title, description: issue.description, url: issue.url, branchName: issue.branchName },
        cwd: repos[0]?.cwd, on: repos[0]?.on ?? null, repos } });
  }

  private agentButton(issue: LinearIssue, t: Palette) {
    return div().id(`agent-${issue.id}`).flex_none().px(8).h(23).flex().items_center().rounded(6)
      .text_size(11).text_color(t.muted).border_1().border_color(t.border).cursor_pointer()
      .hover((el) => el.bg(t.raised).text_color(t.foreground))
      .on_mouse_down("left", (_event, cx) => cx.stop_propagation())
      .on_click((_event, cx) => { cx.stop_propagation(); this.startAgent(issue); }).child("Agent");
  }

  private button(id: string, label: string, action: (cx: any) => void, t: Palette, active = false) {
    return div().id(id).flex_none().px(9).h(27).flex().items_center().rounded(6).cursor_pointer().text_size(11)
      .bg(active ? t.selected : t.raised).text_color(active ? t.foreground : t.muted)
      .hover((s) => s.bg(t.hover)).on_click((_event, cx) => action(cx)).child(label);
  }

  private input(id: string, state: ReturnType<typeof InputState.new>, t: Palette) {
    return div().id(id).h(30).px(7).rounded(6).border_1().border_color(t.border).bg(t.background)
      .child(Input.new(state).size_full().text_size(12).text_color(t.foreground));
  }

  private textarea(id: string, state: ReturnType<typeof TextareaState.new>, t: Palette) {
    return div().id(id).w_full().px(7).py(5).rounded(6).border_1().border_color(t.border).bg(t.background)
      .child(Textarea.new(state).w_full().text_size(12).text_color(t.foreground));
  }

  private choice(id: string, label: string, selected: boolean, action: (cx: any) => void, t: Palette) {
    return this.button(id, label, action, t, selected);
  }

  private list(t: Palette) {
    const needle = this.filter.trim().toLowerCase();
    const filtered = this.issues.filter((issue) => (this.status === "all" || issue.state.type === this.status) &&
      (!needle || `${issue.identifier} ${issue.title}`.toLowerCase().includes(needle)));
    return v_flex().flex_1().min_h(0)
      .child(h_flex().flex_none().p(8).gap(5).items_center()
        .children([["all", "All"], ["unstarted", "Todo"], ["started", "In progress"], ["backlog", "Backlog"]].map(([key, label]) => this.choice(`filter-${key}`, label, this.status === key, (cx) => { this.status = key; cx.notify(); }, t)))
        .child(div().flex_1().min_w(80).child(this.input("filter-input", this.search, t))))
      .child(v_flex().id("lineardr-list").flex_1().min_h(0).overflow_y_scrollbar().p(8).gap(4)
        .children(filtered.map((issue) => v_flex().id(`issue-${issue.id}`).flex_none().p(8).gap(5).rounded(7).cursor_pointer()
          .hover((el) => el.bg(t.hover)).on_click((_event, cx) => this.open(issue, cx))
          .child(h_flex().gap(8).items_center()
            .child(div().flex_none().text_size(11).text_color(t.accent).child(issue.identifier))
            .child(div().flex_1().min_w(0).truncate().child(issue.title))
            .child(this.agentButton(issue, t)))
          .child(h_flex().gap(8).text_size(11).text_color(t.muted)
            .child(div().size(7).rounded_full().bg(color(issue.state.color, t.dim)))
            .child(`${issue.state.name} · ${priorities[issue.priority] ?? "Priority"} · ${issue.team.key}`)
            .child(div().flex_1())
            .child(issue.assignee?.name ?? "Unassigned"))))
        .when(!filtered.length, (el) => el.child(div().p(10).text_color(t.dim).child(this.busy ? "Loading…" : "No matching assigned issues"))));
  }

  private detail(t: Palette) {
    const issue = this.selected;
    if (!issue) return div().child("Select an issue");
    return v_flex().flex_1().min_h(0).overflow_y_scrollbar().p(14).gap(10)
      .child(div().text_size(11).text_color(t.accent).child(`${issue.team.key} / ${issue.identifier}`))
      .child(div().font_semibold().text_size(17).child(issue.title))
      .child(div().text_color(t.muted).child(`${issue.state.name} · ${priorities[issue.priority] ?? "Priority"} · ${issue.assignee?.name ?? "Unassigned"}`))
      .child(h_flex().gap(5).children(issue.labels.nodes.map((label) => div().px(6).rounded(4).border_1().border_color(t.border).text_color(t.muted).child(label.name))))
      .child(div().text_size(11).text_color(t.dim).child("Description"))
      .child(issue.description ? TextView.markdown(`description-${issue.id}`, issue.description) : div().text_color(t.dim).child("No description"))
      .child(div().text_size(11).text_color(t.dim).child(`Comments (${this.comments.length})`))
      .children(this.comments.map((comment) => v_flex().id(`comment-${comment.id}`).p(9).gap(4).rounded(6).bg(t.raised)
        .child(div().text_size(11).text_color(t.muted).child(`${comment.user?.name ?? "Unknown"} · ${comment.createdAt.slice(0, 10)}`))
        .child(TextView.markdown(`comment-body-${comment.id}`, comment.body))))
      .child(this.textarea("comment-input", this.note, t))
      .child(this.button("post-comment", "Post comment", (cx) => this.post(cx), t));
  }

  private editor(t: Palette) {
    const team = this.teams.find((item) => item.id === this.teamId);
    return v_flex().flex_1().min_h(0).overflow_y_scrollbar().p(12).gap(9)
      .child(div().font_semibold().child(this.screen === "create" ? "New issue" : "Edit issue"))
      .child(div().text_size(11).text_color(t.muted).child("Team"))
      .child(h_flex().flex_none().gap(5).children(this.teams.map((item) => this.choice(`team-${item.id}`, item.key, item.id === this.teamId, (cx) => { this.teamId = item.id; this.stateId = ""; this.assigneeId = ""; cx.notify(); this.loadTeam(item.id, cx); }, t))))
      .child(this.input("title", this.title, t))
      .child(div().text_size(11).text_color(t.muted).child("Description (Markdown)"))
      .child(this.textarea("description", this.description, t))
      .when(this.screen === "edit", (el) => el
        .child(div().text_size(11).text_color(t.muted).child("Status"))
        .child(h_flex().flex_none().gap(5).children((team?.states.nodes ?? []).map((state) => this.choice(`state-${state.id}`, state.name, state.id === this.stateId, (cx) => { this.stateId = state.id; cx.notify(); }, t)))))
      .child(div().text_size(11).text_color(t.muted).child("Priority"))
      .child(h_flex().flex_none().gap(5).children(priorities.map((name, index) => this.choice(`priority-${index}`, name, this.priority === index, (cx) => { this.priority = index; cx.notify(); }, t))))
      .when(this.screen === "edit", (el) => el.child(div().text_size(11).text_color(t.muted).child("Assignee"))
        .child(h_flex().flex_none().gap(5).children([{ id: "", name: "Unassigned" }, ...(team?.members.nodes ?? [])].map((member) => this.choice(`member-${member.id || "none"}`, member.name, this.assigneeId === member.id, (cx) => { this.assigneeId = member.id; cx.notify(); }, t)))))
      .child(this.button("save", this.screen === "create" ? "Create issue" : "Save changes", (cx) => this.save(cx), t));
  }

  override render() {
    // SAFETY: Herdr supplies a palette of hex colors at this UI boundary.
    const t = theme() as Palette;
    return v_flex().id("lineardr").size_full().min_h(0).rounded(10).overflow_hidden().bg(t.background).border_1().border_color(t.border).text_color(t.foreground).text_size(13)
      .child(h_flex().h(42).flex_none().px(12).gap(7).items_center().border_b(1).border_color(t.border)
        .child(div().font_semibold().child("◉ Lineardr"))
        .child(div().text_size(11).text_color(t.dim).child(this.screen === "list" ? `${this.issues.length} assigned` : ""))
        .child(div().flex_1())
        .when(this.screen !== "list", (el) => el.child(this.button("back", "← Back", (cx) => { this.screen = this.screen === "edit" ? "detail" : "list"; this.error = ""; cx.notify(); }, t)))
        .when(this.screen === "detail", (el) => el.child(this.button("edit", "Edit", (cx) => this.form("edit", cx), t)))
        .when(this.screen === "list", (el) => el.child(this.button("new", "+ New", (cx) => this.form("create", cx), t))
          .child(this.button("refresh", "Refresh", (cx) => this.load(cx), t))))
      .when(!!this.error, (el) => el.child(div().p(9).text_color(t.ansi1).child(this.error)))
      .when(this.busy, (el) => el.child(div().px(9).text_size(11).text_color(t.dim).child("Loading…")))
      .child(this.screen === "list" ? this.list(t) : this.screen === "detail" ? this.detail(t) : this.editor(t));
  }
}
