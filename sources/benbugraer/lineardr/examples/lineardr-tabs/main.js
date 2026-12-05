// src/tabs.ts
import { View, div, svg, image } from "gpui-kit";
import { h_flex } from "gpui-base";
import { spaces, panes, run, openOverlay, theme, window, layout, settings, nextCommand } from "herdr";
var PANELS = [
  { id: "files", label: "Files", icon: "mods/files/file.svg", px: 380 },
  { id: "changes", label: "Changes", icon: "mods/changes/changes.svg", px: 520 },
  { id: "review", label: "Review", icon: "mods/reviewer/comment.svg", px: 820 },
  { id: "issues", label: "Issues", icon: "mods/dev-tabs/issue.svg", px: 460 },
  { id: "linear", label: "Lineardr", icon: "mods/linear/linear.svg", px: 620 },
  { id: "graph", label: "Graph", icon: "mods/git-graph/icons/graph.svg", px: 640 }
];
function find(node, id) {
  if (node?.id === id) return node;
  for (const child of node?.children ?? []) {
    const found = find(child, id);
    if (found) return found;
  }
  return null;
}
function currentLayout() {
  return layout();
}
var Tabs = class extends View {
  pressed = null;
  panels = {};
  width = 1600;
  space;
  pending = null;
  init(_props, cx) {
    try {
      this.panels = JSON.parse(localStorage.getItem("panels") ?? "{}");
    } catch {
      this.panels = {};
    }
    cx.spawn(async (cx2) => {
      for (; ; ) {
        this.togglePanel(await nextCommand());
        cx2.notify();
      }
    });
  }
  // Never more than most of the work area, so the terminal stays usable in a small window.
  showPanel(id) {
    const px = PANELS.find((p) => p.id === id)?.px;
    if (px) run("layout.resize", { id: "panel", px: Math.min(px, Math.round((this.width ?? 1600) * 0.62)) });
    run("layout.select", { stack: "panel-body", child: id });
    run("layout.show", { id: "panel" });
  }
  togglePanel(id) {
    const root = currentLayout(), panel = find(root, "panel"), body = find(root, "panel-body");
    if (!panel || !body?.children?.some((c) => c.id === id)) return;
    if (!panel.hidden && body.active === id) run("layout.hide", { id: "panel" });
    else this.showPanel(id);
  }
  // The side panel is remembered per space: switching shows that space's choice
  // (closed if it never had one), and opening or closing it records it.
  syncPanel(space, panel, body, enabled) {
    if (!space || !panel) return;
    const now = panel.hidden ? null : body?.active ?? null;
    if (space.id !== this.space) {
      const first = this.space === void 0;
      this.space = space.id;
      this.pending = null;
      if (!(first && !(space.id in this.panels))) {
        const stored = this.panels[space.id] ?? null, want = stored !== null && enabled.includes(stored) ? stored : null;
        if (want !== now) {
          this.pending = { want, until: Date.now() + 1e3 };
          if (want) this.showPanel(want);
          else run("layout.hide", { id: "panel" });
          return;
        }
      }
    }
    if (this.pending) {
      if (this.pending.want !== now && Date.now() < this.pending.until) return;
      this.pending = null;
    }
    if (this.panels[space.id] === now) return;
    this.panels[space.id] = now;
    localStorage.setItem("panels", JSON.stringify(this.panels));
  }
  render() {
    const t = theme();
    const space = spaces().find((p) => p.active);
    const shown = space?.tabs ?? [];
    const stop = (_e, cx) => cx.stop_propagation();
    const button = (id, label, action) => div().id(id).size(26).flex_none().flex().items_center().justify_center().rounded(6).text_color(t.dim).hover((s) => s.bg(t.hover).text_color(t.foreground)).on_mouse_down("left", stop).on_click((_e, cx) => action(cx)).child(label);
    const item = (c, i) => {
      const program = panes().find((p) => p.tab === c.id && p.program?.agent)?.program ?? panes().find((p) => p.tab === c.id)?.program;
      const name = /^tb\d+$/.test(c.name) ? program?.name ?? "Terminal" : c.name;
      return h_flex().id(`tab-${c.id}`).h(29).px(10).gap(7).rounded(7).items_center().flex_none().text_size(12.8).border(1).border_color(c.active ? t.border : t.chrome).bg(c.active ? t.raised : t.chrome).text_color(c.active ? t.foreground : t.muted).hover((s) => s.bg(t.hover)).on_mouse_down("left", (e, cx) => {
        cx.stop_propagation();
        this.pressed = i;
        if (e.click_count === 2) run("tab.rename", { id: c.id });
      }).on_mouse_up("left", () => {
        const from = this.pressed;
        this.pressed = null;
        const moved = from === null ? null : shown[from];
        if (moved && from !== i) run("tab.move", { id: moved.id, index: shown.findIndex((x) => x.id === c.id) + 1 });
        else run("tab.select", { id: c.id });
      }).on_mouse_down("right", (_e, cx) => {
        cx.stop_propagation();
        openOverlay({ mod: "menu", kind: "popup", width: 200, props: { tab: "tab", target: { id: c.id, space: space?.id ?? "" } } });
      }).when(Boolean(program?.icon), (el) => {
        const icon = program?.icon;
        return icon ? el.child(program?.tint ? svg(icon).size(14).text_color(t.muted) : image(icon).size(14)) : el;
      }).child(div().max_w(170).truncate().child(c.zoomed ? `${name} Z` : name)).when(c.status === "working", (el) => el.child(svg("mods/workspace-chrome/spinner.svg").size(12).flex_none().text_color(t.working).spin(900))).when(c.status === "blocked" || c.status === "done", (el) => el.child(div().size(6).rounded(3).bg(t[c.status === "blocked" ? "blocked" : "done"]))).when(c.active, (el) => el.child(div().id(`close-${c.id}`).text_color(t.dim).on_mouse_down("left", stop).on_click((_e, cx) => {
        cx.stop_propagation();
        run("tab.close", { id: c.id });
      }).child(svg("mods/pane/close.svg").size(12))));
    };
    const root = currentLayout(), sidebar = find(root, "sidebar"), w = window();
    const zoom = settings().zoom;
    const scale = typeof zoom === "number" && zoom > 0 ? zoom : 1;
    const lightsPadding = w?.platform === "macos" && w.titlebar === "none" && !w.fullscreen && root?.traffic_lights ? Math.max(10, (root.traffic_lights[0] + 64) / scale - (sidebar?.hidden ? 0 : sidebar?.size?.px ?? 0)) : 10;
    const panel = find(root, "panel"), body = find(root, "panel-body");
    const enabled = PANELS.map((p) => p.id);
    this.syncPanel(space, panel, body, enabled);
    const panelButton = (id, label, icon) => {
      const on = panel && !panel.hidden && body?.active === id;
      return h_flex().id(`panel-${id}`).h(26).px(8).gap(5).flex_none().items_center().rounded(6).text_size(12).bg(on ? t.selected : t.chrome).text_color(on ? t.foreground : t.muted).hover((s) => s.bg(t.hover)).on_mouse_down("left", stop).on_click(() => this.togglePanel(id)).child(svg(icon).size(14)).child(label);
    };
    return h_flex().id("dev-tabs-root").on_size_change((size) => {
      this.width = size.width;
    }).size_full().min_w(0).px(10).pl(lightsPadding).gap(3).items_center().bg(t.chrome).border_b(1).border_color(t.border).on_mouse_up("left", () => {
      this.pressed = null;
    }).on_scroll_wheel((e) => {
      if (Math.abs(e.delta.y) >= 1) run(e.delta.y > 0 ? "tab.prev" : "tab.next");
    }).child(h_flex().id("tab-scroll").flex_1().min_w(0).h_full().items_center().gap(3).overflow_x_scrollbar().children(shown.map(item))).child(button("tab-new", "+", () => openOverlay({ mod: "new-menu", kind: "popup", width: 250, height: 512 }))).children(PANELS.map((p) => panelButton(p.id, p.label, p.icon))).when(w?.buttons, (el) => el.child(button("minimize", w.platform === "windows" ? svg("mods/dev-tabs/win-min.svg").size(16) : "\u2212", () => run("window.minimize"))).child(button("maximize", w.platform === "windows" ? svg(`mods/dev-tabs/${w.maximized ? "win-restore" : "win-max"}.svg`).size(16) : "\u25A1", () => run("window.maximize"))).child(button("close-window", w.platform === "windows" ? svg("mods/dev-tabs/win-close.svg").size(16) : svg("mods/pane/close.svg").size(13), () => run("window.close"))));
  }
};
export {
  Tabs as default
};
