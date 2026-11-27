# F00 – Agentic Layer Infrastructure

**Status:** implemented (baseline for all further features)

## Architecture assumption

A small, locally hosted LLM (Qwen3.5 4B / 9B, 4-bit MLX via oMLX) can reliably translate natural-language
questions into Cube queries when it gets:

1. the semantic-layer catalog (from Cube `/meta`) in its system prompt, and
2. a tool for running structured queries that validates them and returns errors the model can act on.

The agent only reaches data **through Cube**. It never reads S3 or DuckDB directly.

## Design

```
Browser ──> chat-client (nginx :3000) ──/api──> agent (FastAPI :8080) ──> Cube REST API (:4000) ──> DuckDB ──> s3://silver
                                                      │
                                                      └──> oMLX (host :8000, OpenAI-compatible)
```

| Component | Location | Notes |
|-----------|----------|-------|
| Agent service | `agent/app/` | Haystack 3.5.0 `Agent` + `OpenAIChatGenerator` pointed at oMLX |
| Catalog | `agent/app/catalog.py` | Normalizes Cube `/meta?extended=true` (members, source SQL, joins). Cached for 30s. Also rendered as compact text for the prompt |
| Tools | `agent/app/agent.py` | `run_cube_query` (typed parameters: measures, dimensions, filters, time_dimensions, order, limit), `get_dimension_values` |
| Chat client | `chat-client/` | Static HTML/JS. Tab "Meta-Katalog" (browse/search cubes, members, joins, JSON view, LLM view) and tab "Chat" |

### Agent harness usage

- The catalog is injected on every run as a Jinja variable (`{{ catalog }}`) in the system prompt, so model changes in Cube show up without restarting the agent.
- `run_cube_query` validates member names, member kinds and time dimensions against the catalog **before**
  calling Cube. Validation errors and Cube errors go back to the model as tool results, so it can correct itself.
- Tool outputs are split up with `outputs_to_string` (compact JSON with at most `LLM_RESULT_ROWS` rows goes to the LLM) and `outputs_to_state`. The full result data, the query and the generated SQL go to the state keys `cube_results` and `cube_attempts`, and the API returns them to the client without sending them through the LLM.
- `max_agent_steps=8`, temperature 0.1, exit condition `text`.

### API

| Endpoint | Purpose |
|----------|---------|
| `GET /health` | Agent, Cube, LLM reachability |
| `GET /models` | Allowed models (`LLM_MODELS`), default first |
| `GET /catalog[?refresh=true]` | Normalized meta-catalog |
| `GET /catalog/prompt` | The catalog exactly as the LLM sees it |
| `POST /chat` | `{question, model?, history?}` → `{answer, results[{query, sql, data}], attempts, steps, token_usage, duration_s}` |

## Evaluation (first observations, 2026-11-26)

| Question | 4B | 9B |
|----------|----|----|
| Revenue per region for completed orders, split by category | correct query, ~9s. Also called `get_dimension_values` for the status | correct query, ~12s |
| Orders per month | ~9s. First attempt put the timestamp in `dimensions`, the guardrail rejected it, second attempt was correct | correct on first attempt, ~9s |
| Follow-up "only the cancelled ones?" (with history) | – | correct, ~24s |

Findings:
- Both models use tool calling through oMLX reliably, and both call `get_dimension_values` on their own before filtering on categorical values.
- Without the time-dimension guardrail, both models put `Orders.order_timestamp` into `dimensions`, which returns raw, ungrouped rows. Rejecting this and telling the model what to do instead fixes it.
- Models answer with markdown tables. The client renders them.
- One 9B request (the first after switching from 4B) hung for more than 5 minutes until the client gave up. The cause is unclear; it could be oMLX loading or swapping the model.

## Open questions → candidate features

- Catalog quality: cubes and members have no `description`. How much do descriptions, synonyms or example values improve accuracy?
- Systematic evaluation: a fixed question set with expected Cube queries, run against both models.
- Catalog size: does the prompt-injected catalog still work with many cubes, or do we need retrieval or a catalog-search tool?
- Streaming the agent's steps to the client.
- Authentication: Cube runs in dev mode (any token accepted). JWT and per-user security context are still open.
