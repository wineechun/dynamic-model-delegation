# Asyncio Subprocess Best Practices — Research Synthesis

Condensed from official Python 3.11+ docs, community articles, and StackOverflow.
Used to design the `orchestrate.py` dual-engine architecture.

## Sources

| Source | URL | Key insight |
|---|---|---|
| Python docs: asyncio-subprocess | https://docs.python.org/3/library/asyncio-subprocess.html | `communicate()` avoids deadlocks; `create_subprocess_exec` over shell; `limit` cap |
| Python docs: asyncio-task | https://docs.python.org/3/library/asyncio-task.html#task-groups | `TaskGroup` provides structured concurrency — fail-fast cancel-all |
| SuperFastPython | https://superfastpython.com/asyncio-subprocess/ | `Process.wait()` with pipes deadlocks when buffer fills |
| SlingAcademy | https://www.slingacademy.com/article/python-asyncio-how-to-control-and-communicate-with-subprocesses/ | Always handle stdout/stderr async; prefer `create_subprocess_exec` |
| StackOverflow: terminate on timeout | https://stackoverflow.com/questions/71814738/asyncio-terminate-subprocess-on-wait-for-timeout | `wait_for` timeout doesn't kill the process — must `terminate()` then `kill()` |
| Runebook: timeout trap | https://runebook.dev/en/docs/python/library/asyncio-task/timeouts | `CancelledError` must be re-raised after cleanup for TaskGroup to work |

## Design Decisions

### 1. `asyncio.TaskGroup` over `asyncio.gather`

**Decision:** Use `TaskGroup` (Python 3.11+).

**Why:** `gather(return_exceptions=True)` lets other tasks continue after one fails — leaving subprocesses potentially orphaned. `TaskGroup` cancels all siblings on first failure, which is safer for subprocess orchestration. The fail-fast behavior means either all tasks complete or none do — no partial, inconsistent state.

**Trade-off:** If you need "collect all results even if some fail" semantics, that's deferred to v1.1.

### 2. `asyncio.Semaphore(3)` over manual batching

**Decision:** Use a semaphore instead of `batch_tasks()`.

**Why:** Semaphore auto-queues — no need to pre-compute batch sizes, handle remainders, or re-batch after each group completes. When one task finishes and releases the semaphore, the next queued task starts immediately. This maximizes throughput under the concurrency cap.

### 3. `create_subprocess_exec(*list)` over `create_subprocess_shell(string)`

**Decision:** Use list-based args exclusively.

**Why:** Shell mode introduces injection risk — a goal containing `; rm -rf /` would execute. List-based args pass each element as a literal argument to the subprocess binary. The shell is never invoked. This is the single most important security decision in the design.

### 4. `proc.communicate()` over `proc.wait()`

**Decision:** Use `communicate()` for all subprocess I/O.

**Why:** Python docs explicitly warn that `Process.wait()` can deadlock when using `stdout=PIPE` or `stderr=PIPE` and the child process generates enough output to fill the OS pipe buffer (~64KB on Linux/macOS). `communicate()` reads both streams concurrently into memory, avoiding the deadlock.

**Trade-off:** `communicate()` buffers ALL output in memory. We cap this with `limit=1024*1024` (1MB) on the StreamReader.

### 5. `asyncio.wait_for(proc.communicate(), timeout=T)` with process cleanup

**Decision:** Per-task timeout with explicit terminate → wait → kill cascade.

**Why:** `wait_for` raises `TimeoutError` and cancels the *coroutine*, but the *subprocess* keeps running. Without explicit cleanup, it becomes a zombie consuming resources indefinitely. The cascade:
```
proc.terminate()          # SIGTERM — polite shutdown
await wait_for(proc.wait(), 5)  # 5-second grace period
proc.kill()               # SIGKILL — forced kill if still alive
```
Plus a `try/finally` belt-and-suspenders `proc.kill()` at the end.

### 6. `limit=1024*1024` on StreamReader

**Decision:** Cap StreamReader buffer at 1MB.

**Why:** Without a limit, a misbehaving subagent could exhaust memory by generating unbounded output. 1MB is enough for a substantial assistant response while preventing runaway memory use.

### 7. `CancelledError` capture via `except BaseException`

**Decision:** Catch `BaseException` (not just `Exception`) in the task wrapper. Record `CancelledError` as a result (`exit_code: -5`) instead of re-raising.

**Why:** In Python 3.9+, `CancelledError` is a `BaseException`. A plain `except Exception` misses it, causing silent result loss — the task's result vanishes. By catching `BaseException`, the orchestrator records the cancellation as a structured result. This means the batch collects all results (including cancelled ones) rather than failing fast — a deliberate choice for orchestration where you want to know what happened to every task, not just the first failure.

**Trade-off:** `TaskGroup` will still raise an `ExceptionGroup` if any task failed. The wrapper's catch prevents individual `CancelledError`s from propagating, but `TaskGroup` itself may still raise if there were other exceptions. The `results` list will have been populated by the time that happens, so calling code that catches the `ExceptionGroup` still gets partial results.

## Performance Notes

- **Hermes startup overhead:** ~11 seconds per `hermes chat -q` process on this Mac (as of June 2026). This dominates quick tasks — a 3-second task takes ~14s total. Plan timeouts accordingly.
- **Parallel scaling:** With `Semaphore(3)`, 3 concurrent hermes processes use ~3× memory and API connections but wall-clock time ≈ max(slowest task) + overhead, not sum.
- **Sequential fallback:** `subprocess.run` is simpler but takes sum(all durations) — only use for single tasks or when asyncio is unavailable.

## Word-Boundary Keyword Matching (Pitfall)

When implementing keyword-based inference (like `infer_characteristic`), naive `substring in string` matching produces false positives. Example: the keyword `"test"` matches `"latest"` because `"test"` is a substring. 

**Fix:** Use word-boundary matching for single-word keywords:
```python
goal_lower = goal.lower()
goal_words = set(goal_lower.split())
# Single-word keyword: whole-word match
if kw in goal_words:  # NOT: if kw in goal_lower
    return characteristic
# Multi-word phrase: substring match (OK — phrases are specific enough)
if " " in kw and kw in goal_lower:
    return characteristic
```

This bug was caught during development when `infer_characteristic("find the latest papers on ML")` returned `"coding"` because `"test"` matched inside `"latest"`.
