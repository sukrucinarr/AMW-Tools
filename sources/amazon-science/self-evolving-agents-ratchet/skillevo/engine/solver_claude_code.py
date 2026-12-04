# Copyright Amazon.com, Inc. or its affiliates. All Rights Reserved.
# SPDX-License-Identifier: Apache-2.0
"""Claude Code CLI solver for SWE-Bench tasks.

Instead of a single Bedrock LLM call that produces a blind patch, this
solver spawns the Claude Code CLI inside the checked-out repo.  The skill
is injected as a CLAUDE.md file in the repo root so the agent reads it
automatically.  The agent can browse files, run tests, and iterate —
removing the information bottleneck that caps the single-call solver.

Usage in the Ratchet loop:
    solver = ClaudeCodeSolver(timeout=600)
    result = solver.run(task, skill=top_skill)
    # result.output["patch"] is the git diff after the agent finishes

Adapted from ~/PBRS-Rule-Shaping/src/utils/claude_runner.py.
"""

from __future__ import annotations

import json
import shutil
import subprocess
import tempfile
import time
from dataclasses import dataclass, field
from pathlib import Path

from skillevo.core.types import ExecutionResult, Outcome, Skill
from skillevo.evaluator.datasets.swebench import checkout_repo, get_agent_patch, SWEBenchTask
from skillevo.observability.logger import get_logger

logger = get_logger("engine.solver_claude_code")

CLAUDE_CODE_CMD = "claude"
DEFAULT_TIMEOUT = 600
DEFAULT_ARGS = [
    "--output-format", "json",
    "--allowedTools", "Write,Edit,Read,Bash,Glob,Grep",
]

PROMPT_TEMPLATE = """\
Solve the following GitHub issue by making the minimal necessary code changes.

Repo: {repo}
Instance: {instance_id}

## Problem Statement
{problem_statement}

## Hints (optional)
{hints}

## Instructions
- Read the relevant source files to understand the code
- Make minimal, targeted changes that fix the issue
- Do NOT modify test files
- Do NOT change public API signatures unless the issue requires it
- Run existing tests if possible to verify your fix
- Follow the existing code style
"""


@dataclass
class ClaudeCodeResult:
    success: bool
    output: str = ""
    raw_json: dict = field(default_factory=dict)
    raw_stdout: str = ""
    raw_stderr: str = ""
    cost_usd: float = 0.0
    duration_sec: float = 0.0
    input_tokens: int = 0
    output_tokens: int = 0
    total_tokens: int = 0
    num_turns: int = 0
    num_tool_calls: int = 0
    tool_calls: list = field(default_factory=list)
    files_edited: list = field(default_factory=list)
    model: str = ""
    session_id: str = ""
    error: str = ""


class ClaudeCodeSolver:
    """Solver that delegates to Claude Code CLI with skill injection via CLAUDE.md."""

    def __init__(
        self,
        *,
        timeout: int = DEFAULT_TIMEOUT,
        work_dir: Path | str | None = None,
        claude_cmd: str = CLAUDE_CODE_CMD,
        extra_args: list[str] | None = None,
    ):
        self.timeout = timeout
        self.work_dir = Path(work_dir) if work_dir else Path(tempfile.mkdtemp(prefix="skillevo_swe_repos_"))
        self.claude_cmd = claude_cmd
        self.extra_args = extra_args or DEFAULT_ARGS

    def run(
        self,
        task: dict,
        *,
        skill: Skill | None = None,
        temperature: float | None = None,
    ) -> ExecutionResult:
        inputs = task.get("inputs") or {}
        instance_id = inputs.get("instance_id", task.get("id", "unknown"))
        repo = inputs.get("repo", "?")
        problem_statement = inputs.get("problem_statement", "")
        hints = inputs.get("hints", "")
        base_commit = inputs.get("base_commit", "")

        swe_task = SWEBenchTask(
            instance_id=instance_id,
            repo=repo,
            base_commit=base_commit,
            problem_statement=problem_statement,
            hints_text=hints,
        )

        try:
            repo_dir = checkout_repo(swe_task, self.work_dir)
        except Exception as exc:
            logger.error("checkout failed for %s: %s", instance_id, exc)
            return ExecutionResult(
                outcome=Outcome.FAIL,
                output={"patch": "", "instance_id": instance_id},
                error=f"checkout failed: {exc}",
                execution_time_ms=0.0,
            )

        try:
            claude_md = self._build_claude_md(skill)
            prompt = self._build_prompt(repo, instance_id, problem_statement, hints)

            cli_result = self._run_cli(
                prompt=prompt,
                working_dir=repo_dir,
                claude_md_content=claude_md,
            )

            patch = get_agent_patch(repo_dir)

            output = {
                "patch": patch,
                "instance_id": instance_id,
                "model_id": cli_result.model,
                "session_id": cli_result.session_id,
                "cost_usd": cli_result.cost_usd,
                "input_tokens": cli_result.input_tokens,
                "output_tokens": cli_result.output_tokens,
                "num_turns": cli_result.num_turns,
                "num_tool_calls": cli_result.num_tool_calls,
                "files_edited": cli_result.files_edited,
                "duration_sec": cli_result.duration_sec,
                "cli_error": cli_result.error,
            }

            if not patch.strip():
                return ExecutionResult(
                    outcome=Outcome.FAIL,
                    output=output,
                    error=cli_result.error or "no patch produced",
                    execution_time_ms=cli_result.duration_sec * 1000,
                )

            return ExecutionResult(
                outcome=Outcome.SUCCESS,
                output=output,
                execution_time_ms=cli_result.duration_sec * 1000,
                validation_passed=None,
            )
        finally:
            shutil.rmtree(repo_dir, ignore_errors=True)

    def _build_claude_md(self, skill: Skill | None) -> str | None:
        """Build CLAUDE.md content from skill guidance.

        Returns None (no CLAUDE.md) when there is no skill — this is
        the baseline condition.
        """
        if skill is None:
            return None

        g = skill.guidance
        sections = ["# Skill Guidance\n"]
        sections.append(f"**Skill:** `{skill.id}` (v{skill.version})\n")

        if g.applies_when:
            sections.append(f"## When This Applies\n{g.applies_when}\n")

        if g.key_insight:
            sections.append(f"## Key Insight\n{g.key_insight}\n")

        if g.common_pitfalls:
            sections.append("## Common Pitfalls")
            for p in g.common_pitfalls:
                sections.append(f"- {p}")
            sections.append("")

        if g.verify_before_returning:
            sections.append(
                f"## Verify Before Returning\n{g.verify_before_returning}\n"
            )

        return "\n".join(sections)

    def _build_prompt(
        self, repo: str, instance_id: str, problem_statement: str, hints: str
    ) -> str:
        return PROMPT_TEMPLATE.format(
            repo=repo,
            instance_id=instance_id,
            problem_statement=problem_statement,
            hints=hints or "(none)",
        )

    def _run_cli(
        self,
        prompt: str,
        working_dir: Path,
        claude_md_content: str | None,
    ) -> ClaudeCodeResult:
        """Invoke Claude Code CLI in the given directory."""
        claude_md_path = working_dir / "CLAUDE.md"

        if claude_md_content is not None:
            claude_md_path.write_text(claude_md_content, encoding="utf-8")
        elif claude_md_path.exists():
            claude_md_path.unlink()

        cmd = [self.claude_cmd, "-p", prompt, *self.extra_args]
        logger.info(
            "claude-code %s (skill=%s)",
            working_dir.name,
            "yes" if claude_md_content else "none",
        )

        start = time.time()
        try:
            proc = subprocess.run(
                cmd,
                cwd=str(working_dir),
                capture_output=True,
                text=True,
                timeout=self.timeout,
            )
            duration = time.time() - start
            stdout = proc.stdout.strip()
            stderr = proc.stderr.strip()

            if proc.returncode != 0:
                return ClaudeCodeResult(
                    success=False,
                    raw_stdout=stdout,
                    raw_stderr=stderr,
                    duration_sec=duration,
                    error=f"exit code {proc.returncode}: {stderr[:500]}",
                )

            raw = _parse_json_output(stdout)
            result = _extract_trace(raw)
            result.duration_sec = duration
            result.raw_stdout = stdout
            result.raw_stderr = stderr
            result.success = True
            return result

        except subprocess.TimeoutExpired:
            duration = time.time() - start
            return ClaudeCodeResult(
                success=False,
                duration_sec=duration,
                error=f"timeout after {self.timeout}s",
            )
        except FileNotFoundError:
            return ClaudeCodeResult(
                success=False,
                error=f"claude CLI not found: {self.claude_cmd}",
            )
        finally:
            if claude_md_path.exists():
                claude_md_path.unlink()


# ------------------------------------------------------------------ helpers


def _parse_json_output(stdout: str) -> dict:
    if not stdout:
        return {}
    try:
        return json.loads(stdout)
    except json.JSONDecodeError:
        pass
    for line in reversed(stdout.strip().split("\n")):
        line = line.strip()
        if line:
            try:
                return json.loads(line)
            except json.JSONDecodeError:
                continue
    return {"raw_text": stdout}


def _extract_trace(raw: dict) -> ClaudeCodeResult:
    """Extract structured data from Claude Code CLI JSON output."""
    tool_calls = []
    files_edited: set[str] = set()
    output_text = raw.get("result", raw.get("raw_text", ""))

    messages = raw.get("messages", [])
    num_turns = raw.get("num_turns", 0)
    for msg in messages:
        if not num_turns and msg.get("role") == "assistant":
            num_turns += 1
        content = msg.get("content", [])
        if isinstance(content, list):
            for block in content:
                if isinstance(block, dict) and block.get("type") == "tool_use":
                    tool_name = block.get("name", "")
                    tool_input = block.get("input", {})
                    tool_calls.append({"tool": tool_name, "input": tool_input})
                    if tool_name in ("Edit", "Write"):
                        fp = tool_input.get("file_path", "")
                        if fp:
                            files_edited.add(fp)

    usage = raw.get("usage", {})
    input_tokens = usage.get("input_tokens", 0)
    output_tokens = usage.get("output_tokens", 0)
    cost = raw.get("total_cost_usd", 0.0) or raw.get("cost_usd", 0.0)

    model = raw.get("model", "")
    if not model:
        model_usage = raw.get("modelUsage", {})
        if model_usage:
            model = list(model_usage.keys())[0]

    return ClaudeCodeResult(
        success=True,
        output=output_text,
        raw_json=raw,
        cost_usd=cost,
        input_tokens=input_tokens,
        output_tokens=output_tokens,
        total_tokens=input_tokens + output_tokens,
        num_turns=num_turns,
        num_tool_calls=len(tool_calls),
        tool_calls=tool_calls,
        files_edited=sorted(files_edited),
        model=model,
        session_id=raw.get("session_id", ""),
    )
