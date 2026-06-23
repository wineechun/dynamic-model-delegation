# Contributing

Contributions are welcome. This skill bridges a real gap in Hermes Agent's delegation system — per-task model selection.

## Useful Contribution Types

- **Bug reports** — orchestrator crashes, model resolution errors, timeout handling bugs
- **Feature requests** — new characteristics, additional engines, output formats
- **Documentation** — clearer examples, better installation instructions
- **Tests** — edge cases for parsing, concurrency, error handling
- **Model mappings** — new characteristic → model pairs, provider updates

## Guidelines

- Keep skills modular — one skill, one purpose
- No personal details, credentials, or machine-specific paths
- Examples should be generic and reusable
- Follow the existing code style (type hints, docstrings, 100-char lines)
- Update `MODEL_MAP` in both `orchestrate.py` and `references/model-mapping.md`

## Before Submitting

- [ ] `python3 -m pytest scripts/test_orchestrate.py -v -k "not integration"` passes
- [ ] Markdown renders cleanly (SKILL.md, README.md, CHANGELOG.md)
- [ ] `SKILL.md` frontmatter is valid (`skill_view(name='dynamic-model-delegation')` loads)
- [ ] No private or machine-specific details
- [ ] CHANGELOG.md updated under `[Unreleased]`

## Pull Request Template

When opening a PR, include:

```
### What changed
<!-- Brief description -->

### Why
<!-- Problem it solves or gap it fills -->

### How validated
<!-- Tests run, smoke tests, manual verification -->

### Checklist
- [ ] Unit tests pass
- [ ] No personal details
- [ ] CHANGELOG updated
```
