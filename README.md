# Semantic layer

The semantic layer is a demonstration of how a agent uses a semantic layer based on a very simple lakehouse.

## Prerequistes

- We use colima as open source container engine for mac os (apple silicon M5)

```bash
colima start --vm-type vz --vz-rosetta --mount-type virtiofs --cpu 4 --memory 4
```

| parameter | meaning |
| --------- | ------- |
| --vm-type vz | Nutzt Apples eigenes Virtualization Framework (vz) statt der langsameren Open-Source-Emulation QEMU. Dadurch startet die VM in wenigen Sekunden, verbraucht im Leerlauf kaum CPU/Akku und hat direkten Zugriff auf die M5-Hardware.|
| --vz-rosetta | Aktiviert Apple Rosetta 2 innerhalb der Linux-VM. Falls ein Docker-Image mal nicht für Apple Silicon (arm64) gebaut wurde, sondern nur als klassisches Intel-Image (amd64) vorliegt, übersetzt Rosetta es nahezu verlustfrei in Echtzeit. |
| --mount-type virtiofs | Bestimmt, wie Ordner von deinem Mac (z. B. ./cube/model) in die Container eingebunden werden. virtiofs ist das modernste, schnellste Dateisystem-Protokoll von Apple – deutlich schneller als ältere Methoden (sshfs oder 9p), was besonders bei vielen kleinen Dateien oder DuckDB-Zugriffen spürbar ist. |
| --cpu 4 | Weist der VM maximal 4 CPU-Kerne deines M5-Chips zu (die Kerne werden nur bei Last belegt, nicht dauerhaft blockiert). |
| --memory 4 | Reserviert 4 GB RAM für die VM und alle darin laufenden Container (RustFS + Cube + DuckDB). |


- colima should be running and docker and docker compose should be accessible

Look at docker-compose.yaml

## Layered Architecture

We use [RustFS](https://github.com/rustfs/rustfs) as S3-Bucket for data storage. 

### Data Lakehouse

#### Unstructured Data
- Bronze: Our demo application starts with an extract of some documents and corresponding metadata stored as json.
- Silver: There must be a service converging documents and metadata into parquet files.

#### Structured Data
- Bronze: Our demo application starts with an extract of some business data and corresponding metadata stored as csv.
- Silver: There must be a service converging csv and metadata into parquet files.

#### ETL

```bash
pip install duckdb boto3
cd etl
python generate_bronze.py   # the service generating the csv files
python transform_silver.py  # the service converging csv into parquet
```

Open http://localhost:9001 und log with stackitadmin / stackitsecret123. There should be nw 2 Buckets:
- bronze with 4 CSV files (employers.csv, orders.csv, products.csv, service_centers.csv)
- silver with 4 Parquet files (dim_employers.parquet, fact_orders.parquet, dim_products.parquet, dim_service_centers.parquet)

### Semantic Layer

The first semantic layer is build with Cube. The data catalogs for the cube engine are stored in ./cube/model

### Agentic Layer

There should be a agentic layer that uses an easy chat frontend connected to the agent. For the agent we use [HayStack](https://github.com/deepset-ai/haystack) >= 3.5. The agent should be startet as a microservice build with FastAPI.

LLMs are served locally by [oMLX](http://localhost:8000/v1/models) (OpenAI-compatible): `Qwen3.5-9B-MLX-4bit`, `Qwen3.5-4B-MLX-4bit`.

```bash
docker compose up -d --build agent chat-client
./agent/test_agent.sh
```

- Chat client: http://localhost:3000 (tabs "Meta-Katalog" and "Chat")
- Agent API: http://localhost:8080/docs

## Features

Each feature checks one architecture assumption and is documented in `features/`:

- [F00 – Agentic Layer Infrastructure](features/F00-agentic-layer-infrastructure.md)
