# Model Mapping Reference

Customize this table to change which model each task characteristic maps to.
Edit both this file AND the `MODEL_MAP` dict in `scripts/orchestrate.py`.

## Default Mapping

| characteristic | model | provider | notes |
|---|---|---|---|
| `coding` | `openrouter/anthropic/claude-sonnet-4` | openrouter | Strong code gen. Requires `OPENROUTER_API_KEY`. |
| `research` | `google/gemini-2.5-flash` | google | Fast, 1M context, cheap. Requires `GOOGLE_API_KEY` or `GEMINI_API_KEY`. |
| `quick` | `deepseek/deepseek-v4-flash` | deepseek | Fast, cheap. Requires `DEEPSEEK_API_KEY`. |
| `reasoning` | `deepseek/deepseek-v4-pro` | deepseek | Deep reasoning. Requires `DEEPSEEK_API_KEY`. |
| `creative` | `openrouter/anthropic/claude-sonnet-4` | openrouter | Design sensibilities. Requires `OPENROUTER_API_KEY`. |

## How to Customize

1. Edit the table above with your preferred models.
2. Open `scripts/orchestrate.py` and update the `MODEL_MAP` dict to match.
3. Ensure the API key for each provider is set in `~/.hermes/.env`.

## Model String Format

Use `<provider>/<model>` exactly as `hermes -m` expects. Run `hermes model` to browse available models.

Examples:
- `deepseek/deepseek-v4-flash`
- `deepseek/deepseek-v4-pro`
- `openrouter/anthropic/claude-sonnet-4`
- `openrouter/openai/gpt-4o`
- `google/gemini-2.5-flash`
- `google/gemini-2.5-pro`
- `groq/llama-4-maverick`

## API Key Requirements

| Provider | Required env var |
|---|---|
| deepseek | `DEEPSEEK_API_KEY` |
| openrouter | `OPENROUTER_API_KEY` |
| google | `GOOGLE_API_KEY` or `GEMINI_API_KEY` |
| groq | `GROQ_API_KEY` |
| openai | `OPENAI_API_KEY` |

## Characteristic Inference Keywords

These keywords in a task's `goal` text trigger each characteristic.
Add your own keywords to extend the mapping.

| characteristic | trigger keywords |
|---|---|
| `coding` | code, implement, debug, refactor, test, review, fix, build, write a function, create a class |
| `research` | research, find, search, summarize, analyze, compare, explain, what is the state of |
| `quick` | quick, check, lookup, what is, how to, syntax, convert, translate, in one sentence |
| `reasoning` | (default — used when no other keywords match) |

## Adding a New Characteristic

1. Add a row to the mapping table above.
2. Add the entry to `MODEL_MAP` in `scripts/orchestrate.py`:
   ```python
   MODEL_MAP["your-new-char"] = "provider/model-name"
   ```
3. Add trigger keywords to the inference table above.
4. Update `ALLOWED_MODELS` in `orchestrate.py` if needed.
