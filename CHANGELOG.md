# Changelog

All notable changes to this project will be documented in this file.

The format is based on [Keep a Changelog](https://keepachangelog.com/en/1.1.0/),
and this project adheres to [Semantic Versioning](https://semver.org/spec/v2.0.0.html).

## [Unreleased]

### Added
- (future additions go here)

## [1.0.0] - 2026-06-23

### Added
- Dual-engine orchestrator (`scripts/orchestrate.py`)
  - Primary: `asyncio.TaskGroup` + `asyncio.Semaphore(3)` for true parallel subprocess execution
  - Fallback: `subprocess.run` for constrained environments and single tasks
- Five characteristic-to-model mappings (coding → Claude, research → Gemini, quick → Flash, reasoning → Pro, creative → Claude)
- Whole-word keyword inference for automatic characteristic detection from goal text
- Zombie-safe timeout handling with terminate → 5s grace → kill cascade
- `parse_result()` for extracting final assistant response from raw hermes output
- Shell-safe command construction via `create_subprocess_exec(*list)` — no injection surface
- 29 unit tests + 7 integration tests (pytest)
- `SKILL.md` with two operating modes (Background fire-and-forget, Synchronous execute_code)
- `references/model-mapping.md` for user-customizable model table
- `references/asyncio-research.md` with design rationale and source citations
- `references/multi-model-review-pattern.md` — 4-reviewer adversarial review template
- `SECURITY.md` with threat model and defense matrix
- `README.md`, `LICENSE` (MIT), `CONTRIBUTING.md`, `.gitignore`, GitHub issue/PR templates
