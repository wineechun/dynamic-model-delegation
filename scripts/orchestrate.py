#!/usr/bin/env python3
"""Dynamic model delegation orchestrator — dual-engine (asyncio + sequential).

Primary: asyncio with TaskGroup + Semaphore for true parallel subprocess execution.
Fallback: subprocess.run for environments where asyncio isn't available.

Usage:
    python3 orchestrate.py '[{"goal":"...", "characteristic":"coding"}]'
    echo '[{"goal":"..."}]' | python3 orchestrate.py
"""

import json
import os
import subprocess
import sys
from datetime import datetime

HERMES_BIN = os.path.expanduser("~/.hermes/hermes-agent/venv/bin/hermes")
DEFAULT_TIMEOUT = 300
MAX_CONCURRENT = 3
MAX_TASKS = 50  # Hard cap to prevent memory DoS from oversized task arrays
STREAM_LIMIT = 1024 * 1024  # 1MB buffer cap for StreamReader

# Providers allowed in model strings — prevents routing tasks to attacker endpoints
VALID_PROVIDERS = {"deepseek", "openrouter", "google", "groq", "openai", "anthropic"}

# ── Model mapping ─────────────────────────────────────────────────
# Sync with references/model-mapping.md

MODEL_MAP = {
    "coding": "openrouter/anthropic/claude-sonnet-4",
    "research": "google/gemini-2.5-flash",
    "quick": "deepseek/deepseek-v4-flash",
    "reasoning": "deepseek/deepseek-v4-pro",
    "creative": "openrouter/anthropic/claude-sonnet-4",
}

# Characteristic inference: goal text keywords → characteristic
INFERENCE_KEYWORDS = {
    "coding": [
        "code", "implement", "debug", "refactor", "test", "review",
        "fix", "build", "write a function", "create a class", "patch",
    ],
    "research": [
        "research", "find", "search", "summarize", "analyze",
        "compare", "explain", "what is the state of",
    ],
    "quick": [
        "quick", "check", "lookup", "what is", "how to",
        "syntax", "convert", "translate", "in one sentence",
    ],
}


ALLOWED_MODELS = set(MODEL_MAP.values())


def infer_characteristic(goal: str) -> str:
    """Infer task characteristic from goal text keywords.

    Multi-word phrases use substring matching.
    Single-word keywords use whole-word matching to avoid false positives
    (e.g., "test" should NOT match "latest").
    Case-insensitive.
    """
    goal_lower = goal.lower()
    goal_words = set(goal_lower.split())

    for characteristic, keywords in INFERENCE_KEYWORDS.items():
        for kw in keywords:
            if " " in kw:
                # Multi-word phrase: substring match
                if kw in goal_lower:
                    return characteristic
            else:
                # Single word: whole-word match only
                if kw in goal_words:
                    return characteristic
    return "reasoning"  # default


def select_model(task: dict, fallback: str = "deepseek/deepseek-v4-pro") -> str:
    """Resolve model. Priority: explicit model > characteristic > inferred > fallback."""
    # 1. Explicit model override
    if task.get("model"):
        model = task["model"]
        # Validate provider prefix to prevent routing to attacker endpoints
        provider = model.split("/")[0] if "/" in model else ""
        if provider not in VALID_PROVIDERS:
            print(f"REJECTED: model '{model}' — provider '{provider}' not in allowed list",
                  file=sys.stderr)
            print(f"  Allowed providers: {', '.join(sorted(VALID_PROVIDERS))}", file=sys.stderr)
            return fallback  # Reject unknown providers, use safe default
        if model not in ALLOWED_MODELS:
            print(f"WARNING: model '{model}' not in configured allowlist, using anyway",
                  file=sys.stderr)
        return model

    # 2. Explicit characteristic
    characteristic = task.get("characteristic")
    if characteristic and characteristic in MODEL_MAP:
        return MODEL_MAP[characteristic]

    # 3. Infer from goal text
    if task.get("goal"):
        inferred = infer_characteristic(task["goal"])
        if inferred in MODEL_MAP:
            return MODEL_MAP[inferred]

    # 4. Fallback
    return fallback


# ── Command building (shell-safe) ─────────────────────────────────

def build_command(model: str, goal: str) -> list:
    """Build list-based args for create_subprocess_exec (no shell injection risk).

    Each argument is a separate list element — the shell never interprets the goal text.
    """
    return [HERMES_BIN, "chat", "-q", goal, "-m", model, "--quiet"]


# ── Result parsing ────────────────────────────────────────────────

def parse_result(stdout: str) -> str:
    """Extract the final assistant response from hermes chat output.

    Strategy: Walk backwards through lines, collect non-tool-marker text
    until we hit a reasonable cap. Avoids including system prompts and tool calls.
    """
    if not stdout:
        return ""
    lines = stdout.strip().split("\n")
    assistant_lines = []
    for line in reversed(lines):
        stripped = line.strip()
        if not stripped:
            continue
        # Skip tool UI markers
        if (stripped.startswith("⏺") or stripped.startswith("⎿") or
                stripped.startswith("●") or stripped.startswith("○")):
            continue
        assistant_lines.insert(0, stripped)
        if len(assistant_lines) >= 50:
            break
    return "\n".join(assistant_lines).strip()


# ── Sequential engine (fallback) ──────────────────────────────────

def run_one_sequential(task: dict, timeout: int = DEFAULT_TIMEOUT) -> dict:
    """Run a single task via blocking subprocess.run."""
    goal = task.get("goal")
    if not goal:
        return {"goal": str(task), "model": "unknown", "success": False,
                "exit_code": -3, "result": "MISSING: task has no 'goal' key"}
    model = select_model(task)
    workdir = task.get("workdir", os.getcwd())
    # Validate workdir: must be absolute and exist (prevents path traversal)
    if workdir and not os.path.isabs(workdir):
        return {"goal": goal, "model": model, "success": False,
                "exit_code": -6, "result": f"REJECTED: workdir must be absolute: {workdir}"}
    if workdir and not os.path.isdir(workdir):
        return {"goal": goal, "model": model, "success": False,
                "exit_code": -6, "result": f"REJECTED: workdir does not exist: {workdir}"}
    cmd = build_command(model, goal)

    ts = datetime.now().strftime("%H:%M:%S")
    print(f"[{ts}] SEQ  {model} ← {goal[:80]}...", file=sys.stderr)

    try:
        result = subprocess.run(
            cmd, capture_output=True, text=True,
            timeout=timeout, cwd=workdir,
        )
        parsed = parse_result(result.stdout)
        return {
            "goal": goal, "model": model,
            "success": result.returncode == 0,
            "exit_code": result.returncode,
            "result": parsed if parsed else (result.stdout or "")[-500:],
            "stderr": result.stderr[-200:] if result.stderr else None,
        }
    except subprocess.TimeoutExpired:
        return {"goal": goal, "model": model, "success": False,
                "exit_code": -1, "result": f"TIMEOUT after {timeout}s"}
    except FileNotFoundError:
        return {"goal": goal, "model": model, "success": False,
                "exit_code": -2, "result": f"Hermes binary not found at {HERMES_BIN}"}


# ── Async engine (primary) ────────────────────────────────────────

async def run_one_async(task: dict, semaphore, timeout: int = DEFAULT_TIMEOUT) -> dict:
    """Run a single task via asyncio subprocess with semaphore-gated concurrency."""
    import asyncio

    goal = task.get("goal")
    if not goal:
        return {"goal": str(task), "model": "unknown", "success": False,
                "exit_code": -3, "result": "MISSING: task has no 'goal' key"}
    model = select_model(task)
    workdir = task.get("workdir", os.getcwd())
    # Validate workdir: must be absolute and exist (prevents path traversal)
    if workdir and not os.path.isabs(workdir):
        return {"goal": goal, "model": model, "success": False,
                "exit_code": -6, "result": f"REJECTED: workdir must be absolute: {workdir}"}
    if workdir and not os.path.isdir(workdir):
        return {"goal": goal, "model": model, "success": False,
                "exit_code": -6, "result": f"REJECTED: workdir does not exist: {workdir}"}
    cmd = build_command(model, goal)

    async with semaphore:  # Gate: max MAX_CONCURRENT at once
        ts = datetime.now().strftime("%H:%M:%S")
        print(f"[{ts}] ASYNC {model} ← {goal[:80]}...", file=sys.stderr)

        proc = None
        try:
            proc = await asyncio.create_subprocess_exec(
                *cmd,
                stdout=asyncio.subprocess.PIPE,
                stderr=asyncio.subprocess.PIPE,
                limit=STREAM_LIMIT,
                cwd=workdir,
            )
            stdout_bytes, stderr_bytes = await asyncio.wait_for(
                proc.communicate(), timeout=timeout
            )
            stdout = stdout_bytes.decode("utf-8", errors="replace") if stdout_bytes else ""
            stderr = stderr_bytes.decode("utf-8", errors="replace") if stderr_bytes else ""
            parsed = parse_result(stdout)

            return {
                "goal": goal, "model": model,
                "success": proc.returncode == 0,
                "exit_code": proc.returncode,
                "result": parsed if parsed else stdout[-500:],
                "stderr": stderr[-200:] if stderr else None,
            }

        except asyncio.TimeoutError:
            # CRITICAL: wait_for cancels the task but the process keeps running.
            # Must explicitly terminate → wait → kill to avoid zombies.
            if proc and proc.returncode is None:
                try:
                    proc.terminate()
                    await asyncio.wait_for(proc.wait(), timeout=5)
                except asyncio.TimeoutError:
                    proc.kill()
                    await proc.wait()
            return {"goal": goal, "model": model, "success": False,
                    "exit_code": -1, "result": f"TIMEOUT after {timeout}s"}

        except FileNotFoundError:
            return {"goal": goal, "model": model, "success": False,
                    "exit_code": -2, "result": f"Hermes binary not found at {HERMES_BIN}"}

        finally:
            # Belt-and-suspenders: if process somehow still alive, kill it
            if proc is not None and proc.returncode is None:
                try:
                    proc.kill()
                except ProcessLookupError:
                    pass


async def run_async_batch(tasks: list, timeout: int = DEFAULT_TIMEOUT) -> list:
    """Run all tasks in parallel with asyncio.TaskGroup + Semaphore."""
    import asyncio

    semaphore = asyncio.Semaphore(MAX_CONCURRENT)
    results = []

    async def wrapper(task):
        try:
            result = await run_one_async(task, semaphore, timeout)
        except BaseException as e:
            # Catch BaseException (not just Exception) because asyncio.CancelledError
            # is a BaseException in Python 3.9+. If TaskGroup cancels this task,
            # we still want to record the cancellation as a result.
            if isinstance(e, asyncio.CancelledError):
                result = {
                    "goal": task.get("goal", str(task)), "model": select_model(task),
                    "success": False, "exit_code": -5,
                    "result": "CANCELLED: sibling task failed, this task was cancelled by TaskGroup",
                }
            else:
                result = {
                    "goal": task.get("goal", str(task)), "model": select_model(task),
                    "success": False, "exit_code": -4,
                    "result": f"UNHANDLED: {type(e).__name__}: {e}",
                }
        results.append(result)

    async with asyncio.TaskGroup() as tg:
        for task in tasks:
            tg.create_task(wrapper(task))

    return results


# ── Engine selection ──────────────────────────────────────────────

def should_use_async(tasks: list) -> bool:
    """Use asyncio when: it's importable AND >1 task AND not overridden."""
    if os.environ.get("HERMES_ORCHESTRATOR_MODE") == "sequential":
        return False
    if len(tasks) <= 1:
        return False
    try:
        import asyncio  # noqa: F401
        return True
    except ImportError:
        return False


# ── Entry point ───────────────────────────────────────────────────

def main() -> None:
    """Read tasks from argv[1] or stdin, run them, print JSON results to stdout."""
    if len(sys.argv) > 1:
        tasks = json.loads(sys.argv[1])
    else:
        tasks = json.loads(sys.stdin.read())

    if not tasks:
        print(json.dumps({"summary": "No tasks provided", "results": []}))
        return

    # Hard cap to prevent memory DoS from oversized task arrays
    if len(tasks) > MAX_TASKS:
        print(json.dumps({
            "summary": f"REJECTED: {len(tasks)} tasks exceeds MAX_TASKS={MAX_TASKS}",
            "results": [],
        }))
        return

    if should_use_async(tasks):
        import asyncio
        results = asyncio.run(run_async_batch(tasks))
    else:
        results = [run_one_sequential(t) for t in tasks]

    ok = sum(1 for r in results if r["success"])
    print(json.dumps({
        "summary": f"{ok}/{len(results)} tasks succeeded",
        "results": results,
    }, indent=2))


if __name__ == "__main__":
    main()
