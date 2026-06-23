---
name: dynamic-model-delegation
description: Use when delegating tasks to hermes subagents that need different models based on task requirements — e.g., coding to Claude, research to Gemini, quick lookups to Flash, all in one parallel batch. Bridges the gap since delegate_task lacks per-call model overrides. Preferred over delegate_task when tasks benefit from model specialization. Not for single-model batches (use delegate_task directly) or tasks needing interactive clarification (subagents are non-interactive).
version: 1.0.0
author: Hermes Agent
license: MIT
platforms: [linux, macos]
metadata:
  hermes:
    tags: [delegation, multi-agent, model-routing, orchestration, parallel, subagent]
    related_skills: [hermes-agent, plan]
---

# Dynamic Model Delegation

## Overview

`delegate_task` cannot select different models per subagent — all children inherit the parent model, or get pinned to a single model via `delegation.model` in config. This skill orchestrates independent `hermes chat -q` processes, each with its own `-m` flag, so you can route coding tasks to Claude, research to Gemini, and quick lookups to Flash — all in one parallel batch.

The orchestrator uses **`asyncio.TaskGroup` + `asyncio.Semaphore(3)`** (Python 3.11+) for true parallel subprocess execution with structured concurrency. A **sequential `subprocess.run` fallback** handles constrained environments and single tasks.

## When to Use

- You have 2-3 independent tasks that benefit from different model strengths
- Coding task + research task run in parallel with model-specific assignments
- You want to benchmark output quality across models on the same task
- `delegate_task` is too limited because you need per-task model selection

**Don't use for:**
- Single-model batches → use `delegate_task` directly (less overhead)
- Tasks requiring interactive clarification → spawned subagents are non-interactive
- Tasks that must share filesystem state → use `delegate_task` for shared context
- Agent-level routing (e.g., routing to different agent binaries like Codex or Claude Code) → use a multi-agent orchestrator or `acp_command` in `delegate_task`

See `references/multi-model-review-pattern.md` for a proven 4-reviewer red-team pattern using this skill.
- **Structured content generation** (READMEs, docs, CHANGELOGs) where clean output matters → `hermes chat -q` includes internal monologue and system context even after `parse_result()`. The skill excels at factual Q&A, code generation, and research — tasks where the answer stands alone. For content that must be perfectly clean, write it directly.

## Model Selection

### Priority Order

1. **Explicit `model` field** in task definition (user override)
2. **`characteristic` field** → model mapping table (see below)
3. **Inferred from goal text** (keyword matching — see inference rules below)
4. **Parent model** (fallback)

### Default Mapping

| characteristic | model | provider | best for |
|---|---|---|---|
| `coding` | `openrouter/anthropic/claude-sonnet-4` | openrouter | Code generation, PR review, architecture |
| `research` | `google/gemini-2.5-flash` | google | Web research, summarization, long-context |
| `quick` | `deepseek/deepseek-v4-flash` | deepseek | Fast lookups, simple ops, syntax checks |
| `reasoning` | `deepseek/deepseek-v4-pro` | deepseek | Complex reasoning, planning, skillwriting |
| `creative` | `openrouter/anthropic/claude-sonnet-4` | openrouter | Design, creative writing |

Customize by editing `references/model-mapping.md`.

### Characteristic Inference

When no `characteristic` is specified, infer from goal text keywords:

| Keywords in goal | → characteristic |
|---|---|
| `code`, `implement`, `debug`, `refactor`, `test`, `review`, `fix`, `build` | `coding` |
| `research`, `find`, `search`, `summarize`, `analyze`, `compare`, `explain` | `research` |
| `quick`, `check`, `lookup`, `what is`, `how to`, `syntax`, `convert` | `quick` |
| everything else | `reasoning` |

### Model String Format

Use the format `hermes -m` expects: `<provider>/<model>`. Examples:
- `deepseek/deepseek-v4-flash`
- `openrouter/anthropic/claude-sonnet-4`
- `google/gemini-2.5-flash`

Run `hermes model` to see available models on this machine.

## Mode 1: Background (fire-and-forget)

Use when tasks are long-running (>5 min) and you want to continue other work.

### Steps

1. **Build the task list.** For each subagent task, define `goal`, `model` or `characteristic`, and optional `workdir`.

2. **Resolve the model** using the selection rules above.

3. **Spawn each subagent as a background process:**

```python
from hermes_tools import terminal, shell_quote

goal = "Research the current state of WebAssembly in 2025"
model = "google/gemini-2.5-flash"
cmd = f"~/.hermes/hermes-agent/venv/bin/hermes chat -q {shell_quote(goal)} -m {model} --quiet"

terminal(
    command=cmd,
    background=True,
    notify_on_complete=True,
    timeout=600
)
```

4. **Store the session IDs** returned by each `terminal()` call.

5. **Continue other work.** Each subagent's result arrives asynchronously when it completes.

6. **When all complete:** compile results into a user-facing summary.

### Timeout Guidance

| Task type | Recommended timeout |
|---|---|
| Quick lookup, syntax check | 120s |
| Code review, debugging | 300s |
| Research, summarization | 600s |
| Complex reasoning, planning | 900s |

### Completion Criteria
- [ ] Each subagent spawned with correct model (`-m` flag matches resolved model)
- [ ] `notify_on_complete=True` on all background processes
- [ ] Goals wrapped in `shell_quote()` — no bare string interpolation
- [ ] Concurrency ≤ 3 (manual check: count active `hermes chat` processes)
- [ ] Results compiled into user-facing summary

## Mode 2: Synchronous (execute_code orchestration)

Use when tasks are quick (<5 min total) and the user is waiting for results.

### Steps

1. **Build the task list** as a JSON array:

```json
[
  {"goal": "Explain what a qubit is in one paragraph", "characteristic": "reasoning"},
  {"goal": "What is the capital of France? Reply with just the name.", "characteristic": "quick"},
  {"goal": "Write a Python function to reverse a linked list", "characteristic": "coding"}
]
```

2. **Call the orchestrator with `execute_code`.** Pass tasks as a JSON argument:

```python
from hermes_tools import terminal, json_parse

tasks = [
    {"goal": "Explain what a qubit is in one paragraph", "characteristic": "reasoning"},
    {"goal": "What is the capital of France? Reply with just the name.", "characteristic": "quick"},
    {"goal": "Write a Python function to reverse a linked list", "characteristic": "coding"}
]

tasks_json = json.dumps(tasks)
output = terminal(
    f"python3 ~/.hermes/skills/autonomous-ai-agents/dynamic-model-delegation/scripts/orchestrate.py '{tasks_json}'",
    timeout=600
)
results = json_parse(output["output"])
# results["summary"] → "2/3 tasks succeeded"
# results["results"][0]["result"] → parsed assistant response
```

3. **Present results.** The orchestrator returns JSON:

```json
{
  "summary": "2/3 tasks succeeded",
  "results": [
    {
      "goal": "What is the capital of France?",
      "model": "deepseek/deepseek-v4-flash",
      "success": true,
      "exit_code": 0,
      "result": "Paris."
    }
  ]
}
```

Format for the user: task description → model used → success/fail → key finding.

### Completion Criteria
- [ ] Tasks serialized as valid JSON array
- [ ] Each task has `goal` (required); `model`/`characteristic` optional
- [ ] Orchestrator script path is correct (absolute path)
- [ ] `execute_code` timeout ≥ sum of worst-case task durations
- [ ] Results parsed with `json_parse()` and summarized for user
- [ ] Failed tasks reported with model + exit code context

## Engine Selection

The orchestrator automatically picks the right engine:

```
asyncio importable AND len(tasks) > 1 AND HERMES_ORCHESTRATOR_MODE != "sequential"
    → asyncio engine (parallel, TaskGroup + Semaphore)
otherwise
    → sequential engine (subprocess.run, one at a time)
```

Override: `HERMES_ORCHESTRATOR_MODE=sequential` forces the fallback.

See `references/asyncio-research.md` for the design rationale behind each async pattern (TaskGroup, Semaphore, communicate(), timeout cascade) with citations.

## Customizing the Model Map

Edit `~/.hermes/skills/autonomous-ai-agents/dynamic-model-delegation/references/model-mapping.md`. The orchestrator reads from a hardcoded `MODEL_MAP` dict in `orchestrate.py` — update both to match.

To add a new characteristic:
1. Add row to `references/model-mapping.md`
2. Add entry to `MODEL_MAP` dict in `scripts/orchestrate.py`
3. Add inference keyword(s) to the Characteristic Inference table above

## Common Pitfalls

1. **Deadlock: `Process.wait()` with stdout/stderr pipes.** If the subprocess generates enough output to fill the OS pipe buffer (~64KB), `wait()` blocks forever. The orchestrator uses `communicate()` — it reads both streams concurrently. Never call `process.wait()` with pipes.

2. **Zombie processes on timeout.** `asyncio.wait_for()` cancels the *task* but leaves the *process* running. The orchestrator explicitly calls `proc.terminate()` → 5s grace → `proc.kill()` → `finally proc.kill()`. No zombies.

3. **`CancelledError` handling.** When `TaskGroup` cancels a sibling task (because another task failed), `CancelledError` is a `BaseException` — not `Exception`. The orchestrator catches `BaseException` and records the cancellation as a result (`exit_code: -5`) rather than re-raising. This is intentional: it collects all results even when some tasks are cancelled, giving you a complete picture of what succeeded and what was killed.

4. **Assuming `delegate_task` semantics.** Spawned hermes processes don't auto-summarize. Raw stdout includes system prompts, tool calls, and verbose output. The orchestrator uses `parse_result()` which extracts only the final assistant response.

5. **Shell injection via goals.** Prefer `create_subprocess_exec(*list)` over `create_subprocess_shell(string)`. The list form is inherently injection-safe. The orchestrator uses list-based args exclusively.

6. **Spawning too many at once.** `asyncio.Semaphore(3)` caps concurrent subprocesses. For >3 tasks, the semaphore queues them automatically. Respect the cap — your system has finite CPU/RAM/API rate limits.

7. **Model not available.** Check the API key for the target model's provider is in `~/.hermes/.env`. Run `hermes model` to see available models. The orchestrator warns on unknown models but attempts execution anyway.

8. **Synchronous mode blocks the agent.** Mode 2 uses `execute_code` (5-min ceiling). Don't use it for batches exceeding this. Use Mode 1 (background) for long-running tasks.

9. **Worktree conflicts.** Two subagents editing the same repo will collide. Use separate working directories or `hermes -w` for file-modifying tasks.

10. **Forgetting `notify_on_complete`.** Without it, background subagents run silently and you'll never see results. Always set it in Mode 1.

11. **OAuth-based models in non-interactive mode.** `hermes chat -q` can't handle OAuth refresh flows. Stick to API-key-based providers (OpenRouter, DeepSeek, Google, Groq) for spawned subagents.

12. **GC-dependent cleanup.** Python's GC kills `Process` objects on collection, but GC timing is non-deterministic. The orchestrator uses `try/finally` with explicit `proc.kill()` — never relies on GC.

13. **Substring keyword false positives.** Naive `kw in goal` matching causes incorrect inference — e.g., `"test"` matches inside `"latest"`. The orchestrator uses whole-word matching (`kw in goal_words`) for single-word keywords and substring matching only for multi-word phrases. When adding new keywords, prefer multi-word phrases (e.g., `"write tests"` over `"test"`) for specificity.

14. **`hermes chat -q` output is not clean text.** The subagent's internal monologue, system prompts, tool-call traces, and normalization warnings leak into stdout even after `parse_result()`. This is fine for factual Q&A (where the answer is a standalone sentence) but makes the skill unsuitable for structured content generation (READMEs, CHANGELOGs, docs). For those, write the content directly — the skill excels at getting answers, not producing publication-ready prose.

15. **Heavy `reasoning` tasks can timeout at 300s.** DeepSeek V4 Pro (characteristic `reasoning`) can exceed the default 300s timeout on tasks involving 30+ test cases, multiple large files, or complex code generation. The orchestrator returns `TIMEOUT after 300s` with `success: false`. Fix: use `characteristic: coding` (Claude Sonnet 4, faster on code) for heavy code generation tasks, or pass `HERMES_TIMEOUT=900` to bump the timeout. Single-timeout failure is not a model problem — route the task to the right characteristic.

## Verification Checklist

Before declaring a delegation complete:

- [ ] All subagent processes exited (check `ps aux | grep hermes` — no stale PIDs)
- [ ] Each result parsed successfully (no raw stdout dumps in user response)
- [ ] Failed tasks reported with model + error context
- [ ] Model selection logged (which task used which model and why)
- [ ] Concurrency never exceeded 3
- [ ] No shell injection possible (all goals passed through list-based args)
- [ ] User-facing summary includes: task count, success/fail split, per-task model, key findings
- [ ] For Mode 1: `notify_on_complete=True` on all background processes
- [ ] For Mode 2: `execute_code` returned valid JSON, parsed with `json_parse()`
