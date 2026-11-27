# CLAUDE.md

This file provides guidance to Claude Code (claude.ai/code) when working with code in this repository.

## Purpose

Demo project for evaluating how an AI agent interacts with a **semantic layer** on top of a minimal data lakehouse. The stack is built bottom-up:

1. **Storage**: RustFS (S3-compatible, simulates STACKIT object storage), buckets `bronze` and `silver`
2. **ETL**: Python + DuckDB, turns bronze CSV into silver Parquet
3. **Semantic layer**: Cube (DuckDB driver) reading the silver Parquet files directly from S3
4. **Agentic layer**: a Haystack agent (`haystack-ai` 3.5.0, `Agent` component) running as a FastAPI microservice (`agent/`), plus a static chat client (`chat-client/`). LLMs are served by **oMLX** on the host (`localhost:8000`, OpenAI-compatible). Use `Qwen3.5-9B-MLX-4bit` and `Qwen3.5-4B-MLX-4bit`

On top of this infrastructure, work is organized as **features**. Each one tests a specific architecture assumption and is described in its own markdown file in `features/` (`F<NN>-<slug>.md`, following the structure of `F00-agentic-layer-infrastructure.md`: assumption, design, evaluation, open questions). When you implement a feature, keep its markdown spec in sync with what was built and with the outcome of the evaluation.

Comments, log output and shell messages in the existing code are in German. Follow that style when you edit those files.

## Environment & Commands

Runtime: colima (Apple Silicon) plus Docker Compose. Python 3.12 runs in a conda env named `semantic_layer`. The test scripts activate that env themselves.

```bash
colima start --vm-type vz --vz-rosetta --mount-type virtiofs --cpu 4 --memory 4

docker compose up -d rustfs          # S3 API :9000, console :9001 (stackitadmin / stackitsecret123)
docker compose up -d cube            # Playground/REST :4000, SQL API (Postgres protocol) :15432
docker compose run --rm duckdb-cli   # optional ad-hoc DuckDB shell (never used or tested; mounts ./duckdb, which does not exist yet)

# Full ETL + end-to-end check (creates the conda env, starts colima and RustFS, runs ETL, asserts row counts and a star-schema join)
cd etl && ./run_pipeline.sh

# Run the ETL steps individually (from etl/, RustFS must be running)
python generate_bronze.py    # creates buckets and writes 4 semicolon-delimited CSVs to s3://bronze/
python transform_silver.py   # DuckDB: cleans and casts them, writes Snappy Parquet to s3://silver/

# Cube integration test (starts the cube container, waits for /readyz, runs a REST query)
./cube/test_cube.sh

# Agent + chat client (oMLX must be running on the host)
docker compose up -d --build agent chat-client   # agent API :8080, chat client http://localhost:3000
./agent/test_agent.sh ["optional question"]       # health, catalog, one NL question per model

# Run the agent locally with reload (defaults point at localhost for Cube and oMLX)
cd agent && uvicorn app.main:app --port 8080 --reload
```

The chat client is served from a read-only bind mount, so a browser reload picks up changes. Changes to the agent need `--build`.

There is no unit-test framework, linter or build step yet. Tests are the integration shell scripts above.

## Architecture Notes

- **Data model is a star schema**: `fact_orders` joined to `dim_products` (product_id) and `dim_employers` (employer_id), and `dim_employers` joined to `dim_service_centers` (`service_center_id` → `center_id`). Bronze CSVs deliberately contain dirty data (whitespace, mixed case). `transform_silver.py` normalizes it with TRIM/UPPER and casts types. `total_amount_eur` is computed there as quantity × unit price.
- **Cube models** (`cube/model/*.yml`, mounted into the container at `/cube/conf/model`) point straight at the Parquet files with `read_parquet('s3://silver/...')`. Joins between cubes reproduce the star schema, so a query can combine e.g. `Orders.total_revenue` with `ServiceCenters.region` and `Products.category`. Cube runs with `CUBEJS_DEV_MODE=true`, so the REST API (`/cubejs-api/v1/load`) accepts any `Authorization` header value.
- **Two S3 endpoints**: host-side code (ETL scripts, tests) uses `localhost:9000`. Containers use `rustfs:9000`. S3 settings are path-style, SSL off, region `eu01`. Credentials are hardcoded dev values repeated in `docker-compose.yml`, the ETL scripts and the test scripts. Change them in every place at once.
- **Agentic layer**: the agent reaches data **only through Cube's REST API**, never through S3 or DuckDB directly. That separation is the point of the demo. Request flow: browser → nginx (`chat-client/nginx.conf` proxies `/api/` → `agent:8080`) → FastAPI (`agent/app/main.py`) → Haystack `Agent` (`agent/app/agent.py`) → tools → `CubeClient` → Cube.
  - The catalog (`agent/app/catalog.py`) normalizes `GET /meta?extended=true` and is used for three things: the `/catalog` endpoint behind the client's catalog tab, the compact text injected into the system prompt as the Jinja variable `{{ catalog }}` on every run, and the member index used to validate tool calls.
  - `run_cube_query` validates queries against the catalog before calling Cube and returns errors as tool results so the model can correct itself. It splits its output: `outputs_to_string` sends at most `LLM_RESULT_ROWS` rows to the LLM, and `outputs_to_state` writes the full data and SQL to the state keys `cube_results` and `cube_attempts`, which `/chat` returns to the client.
  - Config is set through env vars in `agent/app/config.py`. In Docker, oMLX is reached at `host.docker.internal:8000` (via `extra_hosts: host-gateway`).
