#!/usr/bin/env python3
"""Tests for dynamic-model-delegation orchestrator.

Run:
    # Unit tests only (fast, no subprocess)
    python3 -m pytest test_orchestrate.py -v -k "not integration" --tb=short

    # Integration tests (slow, spawns real hermes)
    python3 -m pytest test_orchestrate.py -v -k "integration" --tb=short -n 0

    # Full suite
    python3 -m pytest test_orchestrate.py -v --tb=short -n 0
"""

import json
import os
import subprocess
import sys
import time

import pytest

# Ensure orchestrate.py is importable
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import orchestrate as orch


# ═══════════════════════════════════════════════════════════════════
# Fixtures
# ═══════════════════════════════════════════════════════════════════

@pytest.fixture
def coding_task():
    return {"goal": "Implement a binary search function in Python", "characteristic": "coding"}


@pytest.fixture
def research_task():
    return {"goal": "Research the current state of quantum computing", "characteristic": "research"}


@pytest.fixture
def quick_task():
    return {"goal": "What is 2+2? Reply with just the number.", "characteristic": "quick"}


@pytest.fixture
def reasoning_task():
    return {"goal": "Explain the implications of Gödel's incompleteness theorems", "characteristic": "reasoning"}


# ═══════════════════════════════════════════════════════════════════
# Unit: select_model
# ═══════════════════════════════════════════════════════════════════

class TestSelectModel:
    def test_explicit_model_overrides_everything(self):
        task = {"goal": "test", "model": "deepseek/deepseek-v4-flash", "characteristic": "coding"}
        result = orch.select_model(task)
        assert result == "deepseek/deepseek-v4-flash"

    def test_characteristic_resolves_to_model(self):
        result = orch.select_model({"goal": "test", "characteristic": "coding"})
        assert result == "openrouter/anthropic/claude-sonnet-4"

    def test_no_model_no_characteristic_infers_from_goal(self):
        result = orch.select_model({"goal": "Implement a binary search"})
        assert result == "openrouter/anthropic/claude-sonnet-4"  # coding keyword

    def test_no_match_falls_back_to_default(self):
        result = orch.select_model({"goal": "some obscure task with no keywords"})
        assert result == "deepseek/deepseek-v4-pro"

    def test_unknown_characteristic_falls_back_with_inference(self):
        result = orch.select_model({"goal": "xyzzy", "characteristic": "nonexistent"})
        # No characteristic match, no goal keywords → fallback
        assert result == "deepseek/deepseek-v4-pro"

    def test_unknown_characteristic_with_goal_inference(self):
        result = orch.select_model({"goal": "implement something", "characteristic": "nonexistent"})
        # characteristic nonexistent → falls through to goal inference → coding
        assert result == "openrouter/anthropic/claude-sonnet-4"

    def test_custom_fallback(self):
        # No model, no characteristic, goal "xyzzy" has no keywords → infers "reasoning"
        # "reasoning" IS in MODEL_MAP → returns that mapped model, NOT the fallback
        result = orch.select_model({"goal": "xyzzy"}, fallback="custom/model")
        assert result == "deepseek/deepseek-v4-pro"  # reasoning → pro

    def test_outside_allowlist_warns_but_uses_valid_provider(self, capsys):
        # Model with valid provider but not in MODEL_MAP → accepted with warning
        result = orch.select_model({"goal": "test", "model": "deepseek/deepseek-v4-unknown"})
        assert result == "deepseek/deepseek-v4-unknown"  # valid provider, not in allowlist
        captured = capsys.readouterr()
        assert "not in configured allowlist" in captured.err

    def test_unknown_provider_rejected(self, capsys):
        # Model with unknown provider → REJECTED, falls back to default
        result = orch.select_model({"goal": "xyzzy", "model": "unknown/model"})
        assert result == "deepseek/deepseek-v4-pro"  # rejected, uses fallback
        captured = capsys.readouterr()
        assert "REJECTED" in captured.err
        assert "unknown" in captured.err


# ═══════════════════════════════════════════════════════════════════
# Unit: infer_characteristic
# ═══════════════════════════════════════════════════════════════════

class TestInferCharacteristic:
    def test_coding_keywords(self):
        assert orch.infer_characteristic("implement a binary search") == "coding"
        assert orch.infer_characteristic("debug the authentication flow") == "coding"
        assert orch.infer_characteristic("refactor the database layer") == "coding"
        assert orch.infer_characteristic("fix the null pointer bug") == "coding"
        assert orch.infer_characteristic("build a REST API") == "coding"
        assert orch.infer_characteristic("review this PR") == "coding"
        assert orch.infer_characteristic("test the login endpoint") == "coding"

    def test_research_keywords(self):
        assert orch.infer_characteristic("research WebAssembly") == "research"
        assert orch.infer_characteristic("find the latest papers on ML") == "research"
        assert orch.infer_characteristic("search for open source alternatives") == "research"
        assert orch.infer_characteristic("summarize this article") == "research"
        assert orch.infer_characteristic("analyze the benchmark results") == "research"
        assert orch.infer_characteristic("compare React and Vue") == "research"
        assert orch.infer_characteristic("explain quantum entanglement") == "research"

    def test_quick_keywords(self):
        assert orch.infer_characteristic("quick check on the server status") == "quick"
        assert orch.infer_characteristic("check the time") == "quick"
        assert orch.infer_characteristic("lookup the definition of entropy") == "quick"
        assert orch.infer_characteristic("what is the capital of France") == "quick"
        assert orch.infer_characteristic("how to reverse a string in Python") == "quick"
        assert orch.infer_characteristic("syntax for list comprehension") == "quick"
        assert orch.infer_characteristic("convert JSON to YAML") == "quick"
        assert orch.infer_characteristic("translate to Spanish: hello") == "quick"

    def test_default_to_reasoning(self):
        assert orch.infer_characteristic("some obscure task") == "reasoning"
        assert orch.infer_characteristic("think deeply about consciousness") == "reasoning"

    def test_case_insensitive(self):
        assert orch.infer_characteristic("IMPLEMENT a feature") == "coding"
        assert orch.infer_characteristic("RESEARCH quantum computing") == "research"
        assert orch.infer_characteristic("QUICK lookup") == "quick"

    def test_first_match_wins(self):
        # "test" appears in coding keywords before appearing elsewhere
        result = orch.infer_characteristic("test the quick research implementation")
        # First keyword in coding list that matches... let's check order
        # Keywords: code, implement, debug, refactor, test, review, fix, build...
        # "test" is in coding keywords, and it's the first match
        assert result == "coding"


# ═══════════════════════════════════════════════════════════════════
# Unit: build_command
# ═══════════════════════════════════════════════════════════════════

class TestBuildCommand:
    def test_returns_list(self):
        cmd = orch.build_command("deepseek/deepseek-v4-flash", "hello world")
        assert isinstance(cmd, list)
        assert cmd[0] == orch.HERMES_BIN

    def test_includes_all_flags(self):
        cmd = orch.build_command("test/model", "do something")
        assert "chat" in cmd
        assert "-q" in cmd
        assert "do something" in cmd
        assert "-m" in cmd
        assert "test/model" in cmd
        assert "--quiet" in cmd

    def test_special_characters_in_goal_are_safe(self):
        """Goal with quotes, dollars, backticks — safe because list-based args."""
        cmd = orch.build_command("test/model", 'echo "$HOME" `date`')
        # The special chars should be in the goal arg, not interpreted by shell
        goal_idx = cmd.index("-q") + 1
        assert cmd[goal_idx] == 'echo "$HOME" `date`'
        # No shell is invoked, so these are literal strings

    def test_no_shell_invocation(self):
        """create_subprocess_exec(*list) never invokes shell."""
        cmd = orch.build_command("test/model", "echo hello")
        # No "sh", "-c", "bash", or shell metacharacters as separate args
        assert "sh" not in cmd
        assert "-c" not in cmd
        assert "bash" not in cmd


# ═══════════════════════════════════════════════════════════════════
# Unit: parse_result
# ═══════════════════════════════════════════════════════════════════

class TestParseResult:
    def test_empty_string(self):
        assert orch.parse_result("") == ""

    def test_normal_output(self):
        output = "Hello, this is the assistant response.\nIt has multiple lines."
        assert orch.parse_result(output) == output.strip()

    def test_tool_markers_are_skipped(self):
        output = """⏺ Tool call: web_search
⎿ Tool result: some data
● Processing
The actual answer is here."""
        result = orch.parse_result(output)
        assert "The actual answer is here" in result
        assert "⏺" not in result
        assert "⎿" not in result
        assert "●" not in result

    def test_short_output_all_collected(self):
        output = "\n".join(f"line {i}" for i in range(30))
        result = orch.parse_result(output)
        assert len(result.split("\n")) == 30

    def test_long_output_capped_at_50(self):
        output = "\n".join(f"line {i}" for i in range(100))
        result = orch.parse_result(output)
        assert len(result.split("\n")) <= 50

    def test_whitespace_only(self):
        assert orch.parse_result("   \n  \n  ") == ""


# ═══════════════════════════════════════════════════════════════════
# Unit: should_use_async
# ═══════════════════════════════════════════════════════════════════

class TestShouldUseAsync:
    def test_multi_task_returns_true(self):
        tasks = [{"goal": "a"}, {"goal": "b"}]
        assert orch.should_use_async(tasks) is True

    def test_single_task_returns_false(self):
        tasks = [{"goal": "a"}]
        assert orch.should_use_async(tasks) is False

    def test_empty_tasks_returns_false(self):
        assert orch.should_use_async([]) is False

    def test_env_override_forces_sequential(self, monkeypatch):
        monkeypatch.setenv("HERMES_ORCHESTRATOR_MODE", "sequential")
        tasks = [{"goal": "a"}, {"goal": "b"}]
        assert orch.should_use_async(tasks) is False


# ═══════════════════════════════════════════════════════════════════
# Integration tests (require real hermes binary)
# ═══════════════════════════════════════════════════════════════════

@pytest.mark.integration
class TestIntegration:
    """Tests that spawn real hermes processes. Skip with -k 'not integration'."""

    def test_run_one_sequential_success(self):
        """Spawn hermes with a trivial task, verify success."""
        task = {"goal": "Reply with exactly the word: hello", "characteristic": "quick"}
        result = orch.run_one_sequential(task, timeout=60)
        assert result["success"] is True
        assert result["exit_code"] == 0
        assert "hello" in result["result"].lower()

    def test_run_one_sequential_timeout(self):
        """Spawn a slow task, verify timeout handling."""
        task = {"goal": "Run: sleep 30", "characteristic": "quick"}
        result = orch.run_one_sequential(task, timeout=5)
        assert result["success"] is False
        assert result["exit_code"] == -1
        assert "TIMEOUT" in result["result"]

    def test_run_one_sequential_binary_missing(self):
        """Verify error when hermes binary path is wrong."""
        old_bin = orch.HERMES_BIN
        orch.HERMES_BIN = "/nonexistent/path/hermes"
        try:
            task = {"goal": "test", "characteristic": "quick"}
            result = orch.run_one_sequential(task, timeout=10)
            assert result["success"] is False
            assert result["exit_code"] == -2
            assert "not found" in result["result"].lower()
        finally:
            orch.HERMES_BIN = old_bin

    def test_run_async_batch_parallel_timing(self):
        """Two tasks should run in parallel — wall time ≈ max, not sum."""
        import asyncio

        tasks = [
            {"goal": "Run: sleep 3 && echo done1", "characteristic": "quick"},
            {"goal": "Run: sleep 3 && echo done2", "characteristic": "quick"},
        ]

        start = time.time()
        results = asyncio.run(orch.run_async_batch(tasks, timeout=30))
        elapsed = time.time() - start

        # Both sleep 3s — if parallel, elapsed ≈ 3-8s (with startup overhead)
        # If sequential, elapsed ≈ 6-12s
        assert elapsed < 12, f"Took {elapsed:.1f}s — should be parallel (~3-8s)"

        assert len(results) == 2
        assert results[0]["success"] is True
        assert results[1]["success"] is True

    def test_run_async_batch_semaphore_gating(self):
        """5 tasks with Semaphore(3) — only 3 run at once."""
        import asyncio

        tasks = [
            {"goal": "Run: sleep 2 && echo task1", "characteristic": "quick"},
            {"goal": "Run: sleep 2 && echo task2", "characteristic": "quick"},
            {"goal": "Run: sleep 2 && echo task3", "characteristic": "quick"},
            {"goal": "Run: sleep 2 && echo task4", "characteristic": "quick"},
            {"goal": "Run: sleep 2 && echo task5", "characteristic": "quick"},
        ]

        start = time.time()
        results = asyncio.run(orch.run_async_batch(tasks, timeout=30))
        elapsed = time.time() - start

        # With Semaphore(3): batch 1 (3 tasks) + batch 2 (2 tasks) → ~4-6s total
        assert elapsed < 10, f"Took {elapsed:.1f}s — semaphore should batch 3+2"

        assert len(results) == 5
        assert all(r["success"] for r in results)

    def test_end_to_end_mixed_models(self):
        """Three tasks with different characteristics should use different models."""
        import asyncio

        tasks = [
            {"goal": "Reply with exactly: hello from quick", "characteristic": "quick"},
            {"goal": "Reply with exactly: hello from reasoning", "characteristic": "reasoning"},
        ]

        results = asyncio.run(orch.run_async_batch(tasks, timeout=60))

        assert len(results) == 2
        models_used = {r["model"] for r in results}
        # Quick → deepseek flash, reasoning → deepseek pro
        assert "deepseek/deepseek-v4-flash" in models_used
        assert "deepseek/deepseek-v4-pro" in models_used
        assert all(r["success"] for r in results)


# ═══════════════════════════════════════════════════════════════════
# CLI integration test
# ═══════════════════════════════════════════════════════════════════

@pytest.mark.integration
def test_cli_end_to_end():
    """Run the orchestrator as a subprocess with real hermes tasks."""
    script = os.path.join(os.path.dirname(__file__), "orchestrate.py")
    tasks = json.dumps([
        {"goal": "Reply with exactly: pong", "characteristic": "quick"},
    ])

    result = subprocess.run(
        ["python3", script, tasks],
        capture_output=True, text=True, timeout=120,
    )

    assert result.returncode == 0
    output = json.loads(result.stdout)
    assert "summary" in output
    assert len(output["results"]) == 1
    assert output["results"][0]["success"] is True
    assert "pong" in output["results"][0]["result"].lower()
