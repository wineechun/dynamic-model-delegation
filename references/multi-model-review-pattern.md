# Multi-Model Review Pattern

A reusable review pattern that spawns 4 independent subagents, each with a different model optimized for their review perspective. All run in parallel via `dynamic-model-delegation`.

## The Pattern

| Reviewer | Model | Characteristic | Focus |
|---|---|---|---|
| Code review | Claude Sonnet 4 | `coding` | Bugs, anti-patterns, missing edge cases, style issues |
| Security audit | DeepSeek Pro | `reasoning` | Injection, path traversal, credential leaks, hardening gaps |
| Docs review | Gemini Flash | `research` | Consistency, broken references, confusing sections, frontmatter validity |
| UX/onboarding | DeepSeek Flash | `quick` | First-time install clarity, assumptions, missing steps |

## Task JSON Template

```json
[
  {
    "goal": "Code review: read <repo>/scripts/*.py. Report: 1) Critical bugs, 2) Anti-patterns, 3) Missing edge cases. Cite line numbers. Verdict: PASS/NEEDS FIX/BLOCKER. 300 words max.",
    "characteristic": "coding"
  },
  {
    "goal": "Security audit: read all files in <repo>/. Check for: shell injection, hardcoded credentials, path traversal, unsafe subprocess. Report by severity. Verdict: PASS/NEEDS FIX/BLOCKER. 200 words max.",
    "characteristic": "reasoning"
  },
  {
    "goal": "Docs review: read all .md files in <repo>/. Check consistency, broken refs, confusing parts. Verify SKILL.md frontmatter. Verdict: PASS/NEEDS FIX/BLOCKER. 300 words max.",
    "characteristic": "research"
  },
  {
    "goal": "UX review: read README.md in <repo>/. First-time install assessment. What is confusing? What assumptions? Is Mode 1 vs Mode 2 clear? Verdict: READY/NEEDS WORK. 150 words max.",
    "characteristic": "quick"
  }
]
```

## Usage

```bash
cd ~/.hermes/skills/autonomous-ai-agents/dynamic-model-delegation
python3 scripts/orchestrate.py '<json-tasks-from-above>' > /tmp/review.json
```

## Why Different Models?

- **Claude** (coding) — recognized as strongest code reviewer; catches subtle logic bugs
- **Pro** (reasoning) — deep reasoning excels at threat modeling and finding attack chains
- **Gemini** (research) — long context (1M tokens) handles reading all docs in one pass; good at spotting inconsistencies
- **Flash** (quick) — fast, cheap sanity check; catches obvious UX gaps that experts overlook

## Post-Review Process

1. Categorize findings: CRITICAL → HIGH → MEDIUM → LOW
2. Fix all CRITICAL and HIGH before publishing
3. Document MEDIUM in CHANGELOG [Unreleased]
4. Re-run unit tests after code fixes
5. Re-verify skill loads after doc fixes

## When to Use

- Before publishing a skill/tool to public GitHub
- Before releasing a public API or open-source library
- When the user says "red team it" or "adversarial review before publishing"
- For any deliverable where bugs or security gaps would be publicly visible

## When to Skip

- Internal-only tools
- Throwaway prototypes
- Single-script utilities with no security surface
