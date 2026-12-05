---
description: Build or improve an interface with the creative-ui skill
argument-hint: [what you want built, or a path to review]
allowed-tools: Bash, Read, Write, Edit, Glob, Grep, WebFetch, AskUserQuestion, Skill
---

Invoke the `creative-ui` skill and act on this brief:

$ARGUMENTS

Follow the skill's build order exactly: design read and auto-pick first, then
the motion brief, then the token floor, then sourcing, then the static page,
then the motion pass, then the accessibility and performance pass, then verify.

If no brief was given above, look at the current project, work out what it is,
and report the three highest-impact interface improvements you would make —
ranked, with the reason for each — before changing anything.

Report outcomes, not machinery.
