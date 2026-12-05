# AGENTS.md — BlitzHash Architecture Review

Instructions for AI coding agents (Cursor, Claude Code, Codex, Copilot, Windsurf, Gemini, Qoder and others).

**Which case are you in?**

- **You were given this repo's link and asked to review / set it up in a project** → follow [Integrate Architecture Review into a project](#integrate-architecture-review-into-a-project), every step, in order.
- **You are working on this repo's own code** → skip to [Working on this repo](#working-on-this-repo).

---

## Integrate Architecture Review into a project

**Do not stop after running the demo or printing the scorecard.** The job is done when the project has the agent skill, a saved report and diagram whose findings you have checked in the code, the three questions code cannot answer have been asked, a CI check that passes today is in place, and the user has a plain-English summary. Finish every step and the [Definition of done](#definition-of-done).

What it is: a read-only, offline, zero-dependency Node CLI that maps an app's stack and data flow (framework, database, auth, payments, AI providers, hosting) and writes a scorecard (security, scaling, cost, backups, tests) with what's right, what's risky and prioritized fixes, plus an HTML/SVG architecture picture. Never prints secret values. Node.js 18+, no install, no account.

### Step 0 — Ground rules (no regressions)

1. Run `git status`. Work on a clean tree or a new branch (`git checkout -b add-arch-review`).
2. The review changes nothing. Setup adds only: skill files (Step 3), `.github/workflows/arch-review.yml` (Step 5), `.gitignore` lines for the report. Fixes are separate, one at a time, each approved by the user.
3. Never print, paste or commit a secret value; name the kind of key and the file only.
4. Run the host's own checks (`build`, `lint`, `typecheck`, `test`) before and after any fix; all that passed must still pass.

### Step 1 — Detect

```bash
git status
cat package.json 2>/dev/null | head -40
ls .github/workflows supabase vercel.json wrangler.toml netlify.toml Dockerfile 2>/dev/null
ls AGENTS.md .cursor .claude 2>/dev/null       # which agent tools the project uses
```

For a monorepo run the review on the app folder (`arch-review apps/web`) or the root; use `--ignore a,b` for vendored code.

### Step 2 — Baseline

Run the host checks that exist and note pass/fail. Do not add new scripts.

### Step 3 — Add the agent skill

```bash
npx -y github:blitzhash360-web/blitzhash-architecture-review install-skill --target all            # dry run
npx -y github:blitzhash360-web/blitzhash-architecture-review install-skill --target all --write    # write
```

| Target | Writes |
|---|---|
| `claude` | `.claude/skills/architecture-review/SKILL.md` |
| `cursor` | `.cursor/rules/architecture-review.mdc` (agent-requested, `alwaysApply: false`) |
| `agents` | `.agents/skills/architecture-review/SKILL.md` + a marked `<!-- arch-review:start -->` block appended to `AGENTS.md` (rest of the file kept) |

Pick only the targets the project uses if you prefer (`--target claude,agents`).

### Step 4 — Run the review and save the report

```bash
npx -y github:blitzhash360-web/blitzhash-architecture-review . --out ARCHITECTURE-REVIEW.md
# also writes ARCHITECTURE-REVIEW.html (diagram) next to the report
printf 'ARCHITECTURE-REVIEW.md\nARCHITECTURE-REVIEW.html\n' | while read f; do grep -qxF "$f" .gitignore 2>/dev/null || echo "$f" >> .gitignore; done
```

Expected: a terminal scorecard (overall score and per-area scores) and top fixes; exit code 0. Then:

1. Open each top fix's file/line and confirm it (pattern-based; mark false positives).
2. Ask the user the three questions the code can't answer: **Is it live with real users yet? Have you ever restored a backup? Do you have spend caps/alerts on your cloud and AI accounts?** Fold the answers into your summary.

### Step 5 — CI check

Create `.github/workflows/arch-review.yml`:

```yaml
name: Architecture review
on:
  pull_request:
  workflow_dispatch:
permissions:
  contents: read
jobs:
  review:
    runs-on: ubuntu-latest
    steps:
      - uses: actions/checkout@v4
      - uses: actions/setup-node@v4
        with:
          node-version: 22
      - name: Architecture review
        run: npx -y github:blitzhash360-web/blitzhash-architecture-review . --out ARCHITECTURE-REVIEW.md --fail-under 60
      - uses: actions/upload-artifact@v4
        if: always()
        with:
          name: architecture-review
          path: ARCHITECTURE-REVIEW.md
```

**No regressions:** set `--fail-under` at or below today's overall score so the check passes now (check: `npx -y github:blitzhash360-web/blitzhash-architecture-review . --fail-under 60; echo $?`). Tell the user they can raise it as fixes land.

### Step 6 — Fixes (only with the user's OK)

Offer the top fixes one at a time: show the diff, apply after a yes, re-run Step 2 checks and the review (score should not drop).

### Step 7 — Verify

```bash
npx -y github:blitzhash360-web/blitzhash-architecture-review . --fail-under <N>; echo "exit=$?"   # expect 0
test -f ARCHITECTURE-REVIEW.md && test -f ARCHITECTURE-REVIEW.html && echo report-ok
git check-ignore ARCHITECTURE-REVIEW.md ARCHITECTURE-REVIEW.html
git diff --stat      # skill files, AGENTS.md block, .gitignore, workflow (+ approved fixes)
```

### Step 8 — Report to the user

Overall score and what drives it, the top risks in plain English, the answers to the three questions, what you fixed, the CI threshold, and that this is a code-level review (not load testing or a pentest). Point them to the HTML diagram.

### Definition of done

- [ ] Skill installed for the project's agent tools
- [ ] `ARCHITECTURE-REVIEW.md` + `.html` written and git-ignored; top fixes confirmed in code
- [ ] The three questions asked and reflected in the summary
- [ ] CI workflow added with a `--fail-under` that passes today
- [ ] Approved fixes applied with passing host checks; user given a plain-English summary

### Troubleshooting

| Symptom | Fix |
|---|---|
| `unknown option --target` style errors | Options go after the command: `install-skill --target all [dir] --write`. |
| Score seems low because of fixtures/examples | `--ignore examples,fixtures`. |
| "is .env committed?" check skipped | Run inside the git repo (or it was run with `--no-git`). |

### Rollback

Delete the skill files and the `<!-- arch-review:start -->…<!-- arch-review:end -->` block in `AGENTS.md`, the workflow and the `.gitignore` lines. Revert fixes with `git revert`.

---

## Working on this repo

- Zero dependencies, Node 18+, ESM. CLI `bin/arch-review.mjs` → `src/cli.mjs`; scanning `src/scan.mjs`, `src/map.mjs`; checks `src/checks.mjs`; report/diagram `src/report.mjs`, `src/diagram.mjs`; demo `src/demo.mjs` (fake app in `examples/demo-app`).
- Test: `npm test` and `node bin/arch-review.mjs demo`. Add a fixture-based test for every new check. Never commit real keys.
