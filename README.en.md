<div align="center">
  <h1>EvidenceOps</h1>
  <p><strong>Evidence-driven Agent workbench for software incident diagnosis</strong></p>
  <p>LangGraph workflow · controlled tool runtime · traceable Evidence · offline quality evaluation</p>
  <p>
    <a href="README.md">简体中文</a> ·
    <a href="#quick-start">Quick start</a> ·
    <a href="docs/README.en.md">Documentation</a> ·
    <a href="#architecture">Architecture</a> ·
    <a href="#testing">Tests</a>
  </p>
  <p>
    <img alt="Python 3.14" src="https://img.shields.io/badge/Python-3.14-3776AB?logo=python&logoColor=white">
    <img alt="Next.js" src="https://img.shields.io/badge/Next.js-16-000000?logo=next.js">
    <img alt="C++20" src="https://img.shields.io/badge/C%2B%2B-20-00599C?logo=c%2B%2B">
    <img alt="License Apache 2.0" src="https://img.shields.io/badge/License-Apache--2.0-blue">
  </p>
</div>

> **When the assistant tells you "the root cause is a config change in order-service" — how do you prove to your team that it did not guess it?**

**Every diagnosis claim is bound to evidence captured within the same Run** — source, observation time, location, version, content hash, and an archived snapshot — so conclusions can be re-checked after the fact, even after the original log files rotate.

<p align="center"><img src="docs/assets/evidenceops-console-demo.gif" alt="Animated EvidenceOps frontend tour showing the workbench, model selection, connection form and evaluation page" width="880"/></p>

*This animation shows frontend screens and navigation. It does not run a diagnosis or generate a report.*

A local workbench for diagnosing software incidents. The Agent queries logs, metrics, configuration, and troubleshooting references through bounded, read-only tools, then links diagnosis claims to Evidence collected during the same Run. The web console provides execution traces, evidence inspection, model connection management, and persisted Run history.

The repository includes a deterministic Mock provider and sample `order-service` data. Mock returns fixed demonstration findings and does not interpret user input; reports label its output as a demonstration. The web console can also configure a real OpenAI-compatible diagnosis model.

**Current deployment boundaries**

- It is not a multi-tenant service: no remote identity, no multi-user authorization, no distributed coordination — one local machine, one API worker.
- Text pasted or imported into the diagnosis input is a problem description, never auto-uploaded log evidence. Log files are registered by the operator on the server and read through a bounded C++20 parser pipeline; this grants no arbitrary path access or general runtime parsing.
- Citation checks verify Evidence identity and Run ownership. Semantic support requires separate review.
- The Inno Setup recipe has not been built and accepted as a release installer; run from source.

## Documentation map

| Topic | Document | What it covers |
| --- | --- | --- |
| Index | [Documentation hub](docs/README.en.md) | Find maintained docs by role and topic |
| Current architecture | [Architecture status](docs/architecture-status.md) | Current workflow, module boundaries, operating limits, and evaluation scope |
| Local operation | [Installation and storage](CUSTOMER_INSTALLATION.md) | Setup, data, model configuration, backup, and restore |
| Development | [Contributing](CONTRIBUTING.md) | Environment, tests, and review checklist |
| Semantic evaluation | [Human review workflow](docs/evaluation-human-review-v1.md) | Frozen batches, claim review, and metrics |
| Frontend contract | [Model connection API](frontend/MODEL_CONNECTIONS_CONTRACT.md) | API behavior and security boundaries |
| Log parser | [C++20 log parser CLI](cpp/log_evidence_engine/README.md) | Build, resource limits, output, and failures |

## Capabilities

<details>
<summary><strong>15 capability groups</strong> — bounded tool execution, evidence-backed reports, offline retrieval evaluation (click to expand)</summary>

| Capability | Behavior |
| --- | --- |
| Orchestration | LangGraph staged workflow by default, AgentLoop fallback, OpenAI-compatible adapter, deterministic Mock |
| Controlled tools | Allowlisted registration, argument validation, bounded execution, call correlation, cooperative cancellation |
| Log parsing | C++20 CLI parses supported formats; Python adapter validates versioned JSON and builds traceable log Evidence |
| Evidence-backed reports | Source, observation time, location, version, content hash, Run-scoped reference checks, archived snapshots |
| Web console | Diagnosis workspace, searchable history, evidence drawer, execution timeline, offline evaluation viewer |
| Model connections | Encrypted credentials, model catalogs, explicit capability validation, defaults and per-Run selection |
| Durable history | Installed mode uses SQLite by default; PostgreSQL is available for managed storage |
| Installation and storage | First-run setup, connection checks, storage switching, logical backup import/export and restore |
| Streaming and replay | SSE lifecycle events and cursor replay without re-executing the diagnosis |
| Context governance | Input estimates, output and safety reservations, per-Run budgets, provider usage records, and archived context audits |
| Execution control | Shared time budget, individual timeouts, and cooperative cancellation |
| Startup reconciliation | Single-instance lock; orphaned Runs atomically fail with a terminal event |
| Diagnosis evaluation | 20-case offline suite, automated rules, resumable CLI human review |
| Knowledge retrieval | Document versions, ChunkSets, EmbeddingSets, persisted vectors, exact cosine, keyword/BM25 and RRF comparisons |
| Retrieval evaluation | Fragment-level Precision, Recall, MRR and required-fragment hit comparisons |

</details>

## Quick start

Use Python 3.14, Node.js 20.9 or later, and PowerShell 7. Run commands from the repository root. Docker Compose is only needed for the optional PostgreSQL development service; the installed app uses SQLite by default.

### Start the complete application (recommended)

**Use this entry point to start both the web console and the backend.** After downloading the repository, install dependencies and build the frontend from the repository root:

```powershell
python -m venv .venv
.venv/Scripts/python.exe -m pip install -r requirements.txt
cd frontend
npm.cmd ci
npm.cmd run build
cd ..
pwsh -File scripts/start_installed.ps1
```

Open [EvidenceOps](http://127.0.0.1:3013). The launcher runs the installed API on `8014` and the web console on `3013`, sharing a data directory and a server-side management token. A fresh installation defaults to SQLite and Mock. First-run setup checks storage, model configuration and the sample data-source boundary.

### First use

On first launch, a setup flow checks diagnosis storage, model connections and the current data-source boundary. It is a basic configuration guide, not an interactive tour of every feature.

1. Add and validate a model under **Settings → Model Connections**, or use Mock to inspect a fixed sample report marked as a demonstration.
2. Enter the incident symptoms in the diagnosis workbench, select a configured model and start a Run.
3. Review the execution timeline, Evidence references and report. Text in the input is a problem description. It does not automatically read or upload local logs or manuals.
4. To retrieve company manuals, read **Knowledge retrieval and company documents** below. The web console does not currently provide manual upload, knowledge-base management or publication screens.

Once dependencies and the build are ready, subsequent starts require only this command from the repository root:

```powershell
pwsh -File scripts/start_installed.ps1
```

Keep this terminal running. Press `Ctrl+C` to stop both services; closing the terminal ends web access, and the launcher does not configure startup at login. Run the same command to start again. Reusing the data directory preserves history and configuration. After frontend source updates, stop the services, rerun `npm.cmd ci` and `npm.cmd run build` in `frontend`, then start the launcher again.

| Service | Default address | Purpose |
| --- | --- | --- |
| Web console | `http://127.0.0.1:3013` | User-facing entry point |
| Installed API | `http://127.0.0.1:8014` | Web backend and storage management |

The launcher sets the web proxy target and data directory. No separate `npm run start` or manual frontend proxy change is required. The development API commands below start only the backend, without the web console.

### Windows installer status

An Inno Setup recipe is present at `installer/EvidenceOps.iss`, but it has not yet been compiled and verified as a customer installer. Use the source installation above for now. Customer installation, data locations, backups, and operating limits are described in [CUSTOMER_INSTALLATION.md](CUSTOMER_INSTALLATION.md).

| Startup issue | Action |
| --- | --- |
| `pwsh` not found | Install PowerShell 7 and reopen the terminal |
| `node` or `npm.cmd` not found | Install a compatible Node.js version and reopen the terminal |
| Missing dependencies or frontend build | Complete the installation commands above and confirm `npm.cmd run build` succeeds |
| Port already in use | Stop the existing instance, or choose different `-ApiPort` and `-WebPort` values and open the new web port |
| Browser reports connection refused | Check that the launcher terminal is still running; if it exited, inspect its error output and restart |

Use `-DataDirectory D:/EvidenceOpsData -ApiPort 8014 -WebPort 3013` to change the launcher settings. This is a source-based installation, not a packaged installer. See [local installation and storage](CUSTOMER_INSTALLATION.md) for migration and backup details.

### Run the development API separately

The development API retains explicit memory/PostgreSQL modes and does not expose installation storage management. Runtime dependencies are pinned in `requirements.txt`; test dependencies are in `requirements-dev.txt`.

```powershell
.venv/Scripts/python.exe -m pip install -r requirements-dev.txt
$env:PYTHONPATH=(Join-Path $PWD.Path 'src')
$env:EVIDENCEOPS_PROVIDER='mock'
$env:EVIDENCEOPS_PERSISTENCE='memory'
.\.venv\Scripts\python.exe -m uvicorn evidenceops.api.agent_app:app --host 127.0.0.1 --port 8000
```

Open [API documentation](http://127.0.0.1:8000/docs). This mode needs no database or model credentials; persisted history and replay are unavailable.

For separate frontend development, run `npm ci` in `frontend`, set `EVIDENCEOPS_API_URL` to this API in the frontend shell, then run `npm run dev`. The default web port is `3000`. Use the installed API when developing storage management. The proxy target is server-side configuration, never a browser-supplied URL.

### Enable PostgreSQL for the development API

Stop the API before changing modes. Create a local, untracked `.env` containing `POSTGRES_PASSWORD=<your-local-password>`. Compose reads that file; Python reads environment variables.

```powershell
$env:POSTGRES_PASSWORD=((Get-Content .env | Where-Object { $_ -match '^POSTGRES_PASSWORD=' } | Select-Object -First 1) -replace '^POSTGRES_PASSWORD=','')
docker compose up -d postgres
docker compose ps
$env:EVIDENCEOPS_PERSISTENCE='postgres'
.\.venv\Scripts\python.exe -m alembic upgrade head
.\.venv\Scripts\python.exe -m uvicorn evidenceops.api.agent_app:app --host 127.0.0.1 --port 8000
```

Wait for PostgreSQL to become healthy before migrating. The host connects to `127.0.0.1:5433`; the container listens on `5432`. The named volume retains database files across container replacement. Deleting it deletes the data. Changing the initialization password later does not change the existing database role password. The development API requires explicit migration; the installed application manages SQLite migrations and offers confirmed PostgreSQL initialization/upgrades in its storage page.

### Configure a real model

In the web console, use **Settings → Model connections** to save and validate a user connection, then select it near the diagnosis input. Alternatively, set these variables in the API shell and restart to provide a read-only system connection:

```powershell
$env:EVIDENCEOPS_PROVIDER='openai-compatible'
$env:EVIDENCEOPS_MODEL_BASE_URL='https://your-provider.example/compatible-mode/v1'
$env:EVIDENCEOPS_MODEL_NAME='your-tool-capable-model'
$model_secret=Read-Host 'Model API key' -AsSecureString
$env:EVIDENCEOPS_MODEL_API_KEY=[System.Net.NetworkCredential]::new('', $model_secret).Password
Remove-Variable model_secret
$env:EVIDENCEOPS_MODEL_TIMEOUT_SECONDS='120'
$env:EVIDENCEOPS_RUN_TIMEOUT_SECONDS='180'
```

Replace the URL/model with provider configuration. The adapter uses Chat Completions tool calls and JSON-object output; compatibility naming alone does not guarantee support. Real requests incur provider charges.

## Architecture

```mermaid
flowchart LR
    Browser["Web console"] --> Proxy["Same-origin proxy / SSE"] --> API["FastAPI"] --> Service["DiagnosisService"]
    Client["HTTP client"] --> API
    Service --> Workflow
    subgraph Workflow["LangGraph · single-Agent staged workflow"]
        Plan["tool_planning"] --> Observation["Observation subgraph"] --> KnowledgeStage["Knowledge subgraph"] --> Merge["Evidence merge"] --> Report["Report generation"]
        Plan --> Context["Context Planner"]
        Report --> Context
        Context --> Gateway["LLM Gateway"]
        Gateway --> Provider["Mock / OpenAI-compatible model"]
        Provider --> Plan
        Provider --> Report
    end
    Runtime["ToolRuntime"] --> Connectors["Logs / metrics / config"]
    Observation --> Runtime
    KnowledgeStage --> Runtime
    Runtime --> Parser["Python adapter"] --> CLI["C++20 parser CLI"] --> Files["Server-registered logs"]
    Runtime --> Retrieval["Knowledge retrieval"] --> Corpus["PostgreSQL + pgvector"]
    Connectors --> Evidence["Evidence factory"]
    Parser --> Evidence
    Retrieval --> Evidence --> Merge
    Report --> Service --> Store[("SQLite / PostgreSQL")]
    API --> History["History and event replay"] --> Store
    Proxy --> Connections["Model connections / encrypted credentials"] --> Provider
    Eval["Offline evaluation / human review"] --> Service
    classDef app fill:#e8f1ff,stroke:#3267a8,color:#13243a,stroke-width:1.5px
    classDef agent fill:#e8f7f4,stroke:#188477,color:#102c2a,stroke-width:1.5px
    classDef data fill:#fff4df,stroke:#bd8525,color:#38290f,stroke-width:1.5px
    class Browser,Proxy,API,Service,History,Connections,Eval app
    class Plan,Observation,KnowledgeStage,Merge,Report,Context,Gateway,Provider,Runtime agent
    class Connectors,Parser,CLI,Files,Retrieval,Corpus,Evidence,Store data
```

The API defaults to a LangGraph workflow for planning, Observation, Knowledge, Evidence merge, and report stages. `EVIDENCEOPS_EXECUTION_ENGINE=agent_loop` keeps the AgentLoop fallback available. Observation and Knowledge are planned tool-execution subgraphs without independent reasoning loops, so the current system is a single-Agent staged workflow. The model proposes tool requests; ToolRuntime executes only registered capabilities after validation. Log files pass through the C++ CLI and Python boundary checks before becoming Evidence; knowledge fragments remain separately identified as troubleshooting references. DiagnosisService owns the Run lifecycle, cancellation, terminal validation, and transaction commit.

### Log evidence pipeline

`query_parsed_logs` accepts only a `source_id` from a server-side manifest; the model cannot supply a file path. The C++20 parser covers glog, ZooKeeper, muduo, and plain-text patterns found in the project's RPC samples. Unmatched or malformed lines are retained as `unknown` events with warnings. Muduo UTC timestamps are parsed; formats without an explicit timezone remain unknown rather than receiving a guessed timezone. Format recognition is deliberately bounded and does not imply support for arbitrary languages, frameworks, or log platforms.

The Python adapter bounds input size, process time, stdout/stderr, event count, and result JSON. It validates the source identity, line ranges, counters, and event formats. Each query rereads a registered file; one call returns at most 20 events under a character budget, and oversized events are skipped rather than truncated. The adapter computes SHA-256 for the complete input snapshot. Log Evidence archives that hash, a versioned parser snapshot, line ranges, parser status, selection cursor, and import observation time; the standalone C++ CLI reports its hash as not computed. Continuation occurs in a later call; compare the input hash before combining results so file changes are not mistaken for one snapshot.

Enable the log tool by setting both `EVIDENCEOPS_LOG_SOURCES_FILE` and `EVIDENCEOPS_LOG_PARSER_BINARY`. The manifest is a server-managed JSON file, for example:

```json
[
  {"source_id":"rpc-server","path":"C:/logs/server.log","role":"server"},
  {"source_id":"rpc-client","path":"C:/logs/client.log","role":"client"}
]
```

Manifest paths are controlled by the operator; roles are `server`, `client`, or `unknown`. Text imported into the diagnosis input does not register a source. There is no customer-facing log upload, path-management UI, log-retention platform, or general parser marketplace.

### Context window and token budgets

Before each model request, the shared AgentLoop execution component estimates the current message history, tool definitions, and response format, then reserves output capacity and a safety margin. Defaults are a `32768`-token context window, `2048` output tokens per call, a `256`-token safety margin, and a `32768`-token cumulative budget per Run. Model connections can store limits per model, and each Run retains the configuration snapshot.

`heuristic-json-v1` estimates from serialized text length. It is not a provider tokenizer and does not guarantee exact capacity. When the provider reports usage, input, output, and total token counts are recorded; missing or invalid usage remains explicitly marked. If a request exceeds its context budget or the Run budget, it fails before being sent to the model; history is not silently truncated or discarded. **Automatic summarization, priority-based evidence pruning, chunk compression, and provider tokenizer adapters are not implemented.** The frontend timeline displays per-call estimates, output reservations, and provider usage when available. SSE streams execution events, not generated model tokens.

With context governance and persistence enabled, each assembled model request records its round, request ID, payload hash, actual estimator identifier, input-token estimate, output reservation, visible evidence IDs, deduplication map, and omission records. Audits commit in the same transaction as the terminal archive for succeeded, failed, or cancelled Runs; repeated writes for the same Run and model request ID do not create duplicate rows. The audit table does not store full message bodies, and a payload hash cannot reconstruct them; knowledge text snapshots are stored separately with Evidence. No frontend-facing context audit query endpoint is currently available.

Visible-evidence-ID audits currently cover knowledge retrieval and parsed-log results with bound evidence projections. Ordinary `query_service_logs`, `query_service_metrics`, and `query_service_config` results still enter the model's tool history, but do not yet bind the corresponding audit projections, so their visible-ID records may be empty. An empty record does not mean the model received no tool data. Context audits collected in memory can be lost if the process crashes before the terminal transaction commits.

### Knowledge retrieval and company documents

The knowledge layer prepares reference material separately from incident observations. A logical document has content-addressed versions; each version can have multiple chunk sets bound to a splitting algorithm and configuration. Chunks retain original text ranges, heading paths and content hashes. Local loading requires an explicit knowledge purpose and accepts UTF-8 Markdown/TXT within a configured directory and byte limit.

The SQLAlchemy repository stores documents, immutable versions, chunk sets, encoding configurations and vectors. Each document publication requires a ChunkSet and may optionally reference a complete, ready EmbeddingSet. BM25/keyword retrieval reads published text directly and requires neither vectors nor Embedding credentials; cosine and hybrid retrieval require a vector set matching that ChunkSet. PostgreSQL stores embeddings in a native pgvector column and performs cosine queries in the database; HNSW indexes are isolated by dimensions and encoding-configuration fingerprint. The legacy JSON vector is retained for exact comparison and rollback after migration. Publication validates the complete pointer in a short transaction, and failed Embedding builds leave the previous publication intact. Ingestion, build and publication use the internal CLI; there are no knowledge administration HTTP endpoints or console controls.

**Company-manual status: the backend has a controlled ingestion and retrieval pipeline, but the frontend does not yet provide upload, document management, rebuild or publish screens.** The current loader accepts UTF-8 `.md` and `.txt` files up to 2 MiB each. The internal CLI reads a JSON manifest from a document directory and supports up to 16 documents. It connects to PostgreSQL through `POSTGRES_*` settings, separate from the installed app's default SQLite data directory. This is not yet a complete customer self-service workflow for importing company manuals from the web console. Do not commit company documents to Git. A customer-facing flow still needs data-directory-aware ingestion APIs, UI controls, and progress/error reporting.

The independent OpenAI-compatible Embedding adapter supports real encoding. Enable `search_knowledge` explicitly with SQLAlchemy persistence; it searches an operator-configured allowlist of up to 16 documents. BM25/keyword reads published text directly, while cosine/hybrid validates encoding compatibility and encodes the query once; all modes share the candidate budget and global ranking. Each returned fragment receives an Evidence ID before the next model request. The exact visible text, content hash, source version, chunk identity, score and retrieval configuration identity are archived and returned by diagnosis/history responses, including failed runs. Empty search results create no Evidence; retrieval failures retain the existing fail-run policy. The default mock scenario does not invoke this tool automatically.

Configuration: set `EVIDENCEOPS_KNOWLEDGE_ENABLED=true` and `EVIDENCEOPS_KNOWLEDGE_DOCUMENT_IDS` (comma-separated IDs; the singular `EVIDENCEOPS_KNOWLEDGE_DOCUMENT_ID` remains supported). Only cosine/hybrid retrieval requires `EMBEDDING_PROVIDER`, `EMBEDDING_ENDPOINT` (full HTTPS `/embeddings` URL), `EMBEDDING_MODEL`, `EMBEDDING_DIMENSIONS` and `EMBEDDING_API_KEY` (or `DASHSCOPE_API_KEY`); BM25/keyword does not require Embedding credentials. Optional revision and document/query prefixes must match the published encoding configuration. Apply `alembic upgrade head` before enabling the tool. Diagnostic model credentials remain separate. `scripts/verify_knowledge_agent.py` verifies real Embedding, PostgreSQL, citations and failure retention with a deterministic generation provider.

The practice corpus in `samples/knowledge/manifest.json` covers RPC timeouts, Python imports, PostgreSQL connections, SQLAlchemy pools, Java heap failures, Go races and Rust panics. These original summaries reference official documentation; they are learning material, not incident observations or a comprehensive language support guarantee. Vector/hybrid retrieval requires Embedding settings. For lexical-only preparation, the internal CLI accepts `--lexical-only` and publishes text chunks without calling the Embedding service.

```powershell
python -m evidenceops.application.knowledge_corpus_cli prepare samples/knowledge/manifest.json --publish
python -m evidenceops.application.knowledge_corpus_cli evaluate samples/knowledge/manifest.json
```

Publication is atomic per document, not across the corpus. Repeating an unchanged published build reuses its existing sets. Retrieval supports PostgreSQL exact cosine, PostgreSQL HNSW cosine, keyword, BM25 and RRF comparisons. `EVIDENCEOPS_KNOWLEDGE_VECTOR_SEARCH=auto` uses HNSW on PostgreSQL and exact cosine on SQLite; set it to `exact` for a same-database baseline. HNSW indexes are currently built only for dimensions up to 2,000 and are isolated by dimension and encoding fingerprint. Higher-dimensional configurations fail explicitly in HNSW mode and require exact search. `EVIDENCEOPS_KNOWLEDGE_RETRIEVAL` can opt into `bm25` or `hybrid_bm25`; cosine remains the default. BM25 reads only the published ChunkSet text; hybrid retrieval requires a ready EmbeddingSet for that ChunkSet. Hybrid BM25-RRF fuses ranks rather than adding incomparable raw scores. Without a similarity threshold, unrelated queries can still return Top-K fragments.

### Retrieval evaluation

The internal snapshot covers seven manuals and 37 fragments: 17 development cases (15 positive) and eight developer-authored holdout cases (seven positive). Metrics measure Top-3 retrieval against fragment labels, not report correctness. The holdout set is not a third-party blind test, and its complete cases/results are not all tracked in Git; these numbers are project progress evidence, not a fully reproducible public benchmark.

| Set | Method | Recall@3 | Required-fragment hits |
| --- | --- | ---: | ---: |
| Development | cosine | 72.22% | 13/15 |
| Development | BM25 | 71.11% | 14/15 |
| Development | BM25-RRF | 74.44% | 14/15 |
| Holdout | cosine | 85.71% | 7/7 |
| Holdout | BM25 | 78.57% | 6/7 |
| Holdout | BM25-RRF | 78.57% | 6/7 |

Keep cosine as the default and expose BM25/RRF as explicit comparison methods. No method wins consistently on this small corpus. All three no-applicable-material cases returned candidates under the tested methods, so non-empty retrieval does not establish answerability. Retrieval ranking and semantic support in generated reports require separate evaluation.

When available material does not support a diagnosis, the model may return the explicit `insufficient_evidence` outcome. This is stored as `failed / EVIDENCE_INSUFFICIENT`, with `report=null`, retained observations and `error_detail` containing the reason and `missing_information`. Diagnosis, terminal SSE and history responses expose that explanation. A malformed outcome remains `MODEL_PROTOCOL_ERROR`; normal reports still require valid evidence references. Reference validity does not establish semantic support.

Search is bounded to five fragments and 16,000 characters per call. Without a similarity threshold, unrelated queries can still return Top-K; empty-result handling is not an automatic no-answer classifier. HNSW is approximate, with PostgreSQL exact cosine and legacy JSON exact cosine retained for comparison; candidate and filter results remain bounded. Reference text is untrusted data and cannot establish incident causality. Citation existence checks and prompt boundaries do not guarantee semantic correctness or prevent all prompt injection. Reranking, MMR, and parent-child retrieval are not implemented. Runtime cancellation stops waiting and rejects late results; a running synchronous Embedding HTTP request is not forcibly terminated.

| Directory | Responsibility |
| --- | --- |
| `src/evidenceops/domain/` | Run lifecycle, Evidence and report invariants |
| `src/evidenceops/application/` | Orchestration, contracts, collection, history, reconciliation |
| `src/evidenceops/infrastructure/` | SQLAlchemy repositories and model providers |
| `src/evidenceops/connectors/` | Local read-only data sources |
| `src/evidenceops/api/` | HTTP endpoints and SSE transport |
| `src/evidenceops/evaluation/` | Offline checks and review CLI |
| `frontend/src/components/` | Diagnosis, history, evaluation, model connections and storage pages |
| `frontend/src/lib/`, `frontend/src/app/api/` | Typed contracts, Run state, SSE parsing and controlled same-origin proxy |
| `scripts/` | Local service launcher |
| `alembic/`, `tests/`, `samples/` | Migrations, regression tests, reproducible fixtures |

## Web console

The frontend uses Next.js 16 App Router, React 19, TypeScript, AI SDK 6, assistant-ui, Radix Dialog and Tailwind CSS 4. Its five pages share graphite navigation and a neutral workspace, with content organized around diagnosis, records, configuration and evaluation. Status colors reflect actual outcomes.

| Page | Responsibilities |
| --- | --- |
| Diagnosis workspace | Text input/local text import, per-Run model selection, streaming timeline, cancellation, report and clickable evidence references |
| Run history | Server-side search, status filtering, pagination, Run ID lookup and URL-based reload |
| Evaluation results | Read-only local import of schema-version-1 JSON, validated statistics, rule checks and human-review status |
| Model connections | Add/edit/delete, credential replacement, model catalogs, explicit validation and independent global defaults |
| Data and storage | First-run setup, actual storage state, database checks, maintenance progress, backups and restore |

The browser sends provider traffic through the controlled backend. Credentials are submitted only when creating or replacing them; reads do not return API keys. Keys do not enter browser persistent storage, URLs or logs. Model catalogs, recommendations and manually entered IDs do not imply account access or Agent readiness. Validation separately checks authentication, model calls, tool/result correlation and structured reports, and may incur provider charges.

Per-Run selection does not change the global default. Each Run records its connection name, provider, requested/actual model and configuration version; later connection edits or deletion do not rewrite history. Older Runs without model information display “Not recorded.” Embedding and Rerank are separate concerns; selecting a diagnosis model does not reconfigure them or rebuild an index.

`POST /api/diagnosis` adapts AI SDK messages to one backend diagnosis. Once a Run ID is known, interrupted observation retries GET with bounded backoff, without repeating creation. Events are deduplicated by Run ID and sequence; gaps and cross-Run data are rejected. Transport failure and business failure are separate states. Closing an observation connection does not cancel the backend Run; cancellation requires an explicit request.

Evidence views expose the saved summary, location, time, version and hash, not original log files. Offline evaluation imports stay in the browser and do not start online evaluation. See the [model connection API contract](frontend/MODEL_CONNECTIONS_CONTRACT.md).

The UI, proxy and backend validate input structure: blank, punctuation-only, symbol-only and over-100000-character descriptions are rejected; short error codes and multilingual logs are accepted. Character checks cannot establish meaningful fault context. Mock uses fixed tool calls and reports without interpreting input. Reports use the Run snapshot to display a Mock demo label and sample confidence. Mock can still run from the workbench; a separate demo entry point is not implemented.

### Frontend development and file responsibilities

| Directory | Responsibility |
| --- | --- |
| `frontend/src/components/` | Workbench, history, evaluation, connections and storage pages |
| `frontend/src/lib/` | Contracts, event parsing, Run state, evidence numbering and API clients |
| `frontend/src/app/api/diagnosis/` | AI SDK message and backend SSE adaptation |
| `frontend/src/app/api/backend/` | Fixed target, route allowlist and management-token forwarding |
| `frontend/src/app/layout.tsx`, `frontend/src/app/redesign.css` | Page shell, navigation, design tokens and responsive styles |
| `frontend/src/app/globals.css` | Styles, states, focus and responsive layouts |
| `frontend/tests/` | Unit tests, isolated backend and Playwright CLI scenarios |

For frontend-only development, start FastAPI as described above, then run in another terminal:

```powershell
cd frontend
npm.cmd ci
$env:EVIDENCEOPS_API_URL='http://127.0.0.1:8000'
npm.cmd run dev
```

The development web port defaults to 3000; `npm.cmd run start -- --port 3013` specifies a production port. When starting installed services separately, both must share `EVIDENCEOPS_DATA_DIR`; the Next.js server reads the management token from it. Prefer the root launcher for the complete application to keep configuration consistent.

The first-run setup flow checks storage, model connections and the sample-data boundary before opening the workbench. There is no interactive product tour for diagnosis, log onboarding and knowledge-base management yet. Company manuals cannot currently be uploaded or selected in the web console; see **Knowledge retrieval and company documents** below.

## Data and storage

Installed mode separates application files from persistent data. Windows defaults to `%LOCALAPPDATA%/EvidenceOps`; other platforms use `$XDG_DATA_HOME/evidenceops` or `~/.local/share/evidenceops`. The directory is resolved on the running host and may be overridden with `EVIDENCEOPS_DATA_DIR`.

Runs, reports, evidence summaries, execution records, events and model snapshots are stored in the selected diagnosis database. Model connections use a separate encrypted configuration store. SQLite starts without an external database. PostgreSQL requires an administrator-provided dedicated database and account; the application does not install a database server or provision roles.

Storage maintenance waits for active diagnoses and model validations while rejecting new diagnoses. Switching backs up the source, imports into an empty target and verifies contents before publishing configuration. Database failures keep the management interface available and pause diagnosis; they do not silently fall back to memory.

Logical backups can be created, downloaded, imported and restored, up to 100 MB. Restore requires explicit confirmation and preserves Run identities and references. SQLite restore uses a new file; PostgreSQL restore requires an empty target. API keys are excluded by default. Portable credentials require a separate passphrase of at least 12 characters and are reprotected by the destination account; restored connections require validation. Windows DPAPI-protected key files alone are not portable to another user.

The installation entry point resolves the current schema from the migration chain and rejects unknown or multiple-head database revisions. Knowledge capability reflects actual tool registration and storage readiness. Backups include knowledge versions, chunks, encoding sets, vectors, publication pointers and archived Run text snapshots. Legacy archives are validated against their declared shape before conversion; missing historical text is not invented.

## Configuration

| Variable | Default | Purpose |
| --- | --- | --- |
| `EVIDENCEOPS_PROVIDER` | `mock` | `mock` or `openai-compatible` |
| `EVIDENCEOPS_PERSISTENCE` | Development: `memory`; fresh installation: SQLite | Development `memory`/`postgres`; installed mode manages the selected storage |
| `EVIDENCEOPS_API_URL` | `http://127.0.0.1:8000` | Next.js server proxy target; the launcher sets its API port |
| `EVIDENCEOPS_DATA_DIR` | Platform data directory | Installed application data and management token directory |
| `EVIDENCEOPS_ADMIN_TOKEN_FILE` | `<data directory>/admin.token` | Optional Next.js management-token file override |
| `EVIDENCEOPS_CONNECTIONS_DIR` | Installed: `<data directory>/model-connections`; development: `output/model-connections` | Encrypted connection store |
| `EVIDENCEOPS_CONNECTIONS_KEY` | Locally generated/protected key | Optional externally supplied Fernet key |
| `EVIDENCEOPS_MODEL_ALLOWED_HOSTS` | `maas.qianwenaiapi.com,dashscope.aliyuncs.com` | Allowed provider hosts, including custom services |
| `EVIDENCEOPS_MODEL_ALLOW_HTTP` | Disabled | Explicit administrator opt-in for HTTP provider endpoints |
| `EVIDENCEOPS_MODEL_BASE_URL` | — | Provider base URL |
| `EVIDENCEOPS_MODEL_API_KEY` | — | Provider credential |
| `EVIDENCEOPS_MODEL_NAME` | — | Provider model |
| `EVIDENCEOPS_MODEL_TIMEOUT_SECONDS` | `60` | Individual real-model timeout |
| `EVIDENCEOPS_RUN_TIMEOUT_SECONDS` | `180` | API diagnosis budget |
| `EVIDENCEOPS_KNOWLEDGE_ENABLED` | Disabled | Explicitly enable knowledge search |
| `EVIDENCEOPS_KNOWLEDGE_DOCUMENT_IDS` | — | Comma-separated document allowlist |
| `EVIDENCEOPS_KNOWLEDGE_RETRIEVAL` | `cosine` | `cosine`, `keyword`, `bm25`, `hybrid`, or `hybrid_bm25` |
| `EVIDENCEOPS_CONTEXT_WINDOW_TOKENS` | `32768` | Context window snapshot/default |
| `EVIDENCEOPS_MAX_OUTPUT_TOKENS` | `2048` | Per-request output reservation |
| `EVIDENCEOPS_CONTEXT_SAFETY_MARGIN_TOKENS` | `256` | Input estimate safety margin |
| `EVIDENCEOPS_MAX_RUN_TOKENS` | `32768` | Cumulative Run token budget |
| `EVIDENCEOPS_TOKEN_ESTIMATOR_ID` | `heuristic-json-v1` | Token estimate implementation identifier |
| `EVIDENCEOPS_CONTEXT_LIMITS_SOURCE` | `local_conservative` | Source label for resolved context limits; not provider verification |
| `EVIDENCEOPS_LOG_SOURCES_FILE` | — | Server-managed allowlist of local log sources |
| `EVIDENCEOPS_LOG_PARSER_BINARY` | — | Path to the C++20 log parser executable |
| `POSTGRES_HOST` / `POSTGRES_PORT` | `127.0.0.1` / `5433` | Host database endpoint |
| `POSTGRES_DB` / `POSTGRES_USER` | `evidenceops` / `evidenceops` | Database and role |
| `POSTGRES_PASSWORD` | — | Required for PostgreSQL mode |

Restart after changing environment variables. API budgets do not automatically apply to direct assembly or offline Eval callers.

## HTTP API

| Method | Endpoint | Purpose |
| --- | --- | --- |
| POST | `/api/v1/agent/diagnosis` | Create a diagnosis and return its result |
| POST | `/api/v1/agent/diagnosis/stream` | Create a diagnosis and stream lifecycle events |
| GET | `/api/v1/agent/runs/{run_id}` | Read persisted status and artifacts |
| GET | `/api/v1/agent/runs/{run_id}/events` | Read ordered event pages |
| GET | `/api/v1/agent/runs/{run_id}/events/stream` | Replay and observe an existing Run |
| POST | `/api/v1/agent/runs/{run_id}/cancel` | Request cancellation |
| GET | `/api/v1/agent/capabilities` | Query actual service capabilities |
| GET | `/api/v1/agent/runs` | Search/filter and paginate persisted Runs |
| GET | `/api/v1/agent/model-services` | Supported service presets |
| GET / POST | `/api/v1/agent/model-connections` | List or create connections |
| GET / PATCH / DELETE | `/api/v1/agent/model-connections/{id}` | Read, edit or delete a connection |
| PUT | `/api/v1/agent/model-connections/default` | Set the global default connection/model |
| POST | `/api/v1/agent/model-connections/{id}/catalog` | Fetch the model catalog |
| POST | `/api/v1/agent/model-connections/{id}/validation` | Validate connection/model capabilities |
| GET | `/api/v1/agent/setup/status`, `/api/v1/agent/storage/status` | Installed setup/storage state |
| POST | `/api/v1/agent/storage/check` | Check a target database connection |
| POST / GET | `/api/v1/agent/storage/operations`, `/api/v1/agent/storage/operations/{id}` | Start maintenance/read progress |
| GET / POST | `/api/v1/agent/storage/backups/{id}`, `/api/v1/agent/storage/backups/import` | Download/import a logical backup |

Send the included request from another shell:

```powershell
curl.exe -N -X POST "http://127.0.0.1:8000/api/v1/agent/diagnosis/stream" -H "Content-Type: application/json" --data-binary "@samples/requests/sse-diagnosis.json"
```

Diagnosis requests accept `description` plus optional `connection_id`, `model_id` and `expected_version`. Results include IDs, status, timestamps, error code, Evidence, report, execution records and nullable `model_config`. Synchronous failed diagnoses currently return HTTP 503; history can return HTTP 200 with `status=failed`. HTTP and diagnostic success are separate. Setup/storage routes require the installed entry point; maintenance writes use a server-side management token.

SSE publishes Run, model, and tool lifecycle events, optional cancellation requests, and a terminal `run_completed`, `run_failed`, or `run_cancelled`. It streams execution events, not model tokens.

```powershell
$run_id=(Read-Host 'Run ID').Trim()
curl.exe "http://127.0.0.1:8000/api/v1/agent/runs/$run_id"
curl.exe "http://127.0.0.1:8000/api/v1/agent/runs/$run_id/events?after=0&limit=100"
curl.exe -N "http://127.0.0.1:8000/api/v1/agent/runs/$run_id/events/stream?after=2"
curl.exe -i -X POST "http://127.0.0.1:8000/api/v1/agent/runs/$run_id/cancel"
```

Replay starts strictly after the cursor. Alternatively send `Last-Event-ID: <run_id>:2`; header and query cursors must agree if both supplied. Pages expose `events`, `next_sequence`, `max_sequence`, `has_more`, and `status`, with limits of 1–1000. GET does not create a diagnosis. Clients retain complete event IDs and deduplicate; browser EventSource clients should close on terminal events.

Cancellation HTTP 202 acknowledges a request, not a committed terminal state. Repeated requests are idempotent; finalization conflicts return 409. A cancelled Run has `status=cancelled`, `error_code=null`, and no report.

## Reliability and operating limits

- **Persistence:** business events commit before delivery. Final Run state, artifacts, and terminal event commit atomically. Transport failure does not undo commits; transport-only `stream_failed` has no durable SSE ID.
- **Replay:** history and new events share a database cursor. Short sessions close before delivery/waiting. Poll interval is 0.5 seconds; heartbeats are 15 seconds.
- **Capacity:** four POST streaming diagnoses and sixteen GET observation connections per process, with separate admission limits. These are not a global limit for synchronous POST requests.
- **Execution control:** cooperative checks reject late results. Commits, cleanup, and non-cooperative threads can exceed the budget. Local model cancellation does not guarantee upstream generation/billing stops.
- **Startup:** PostgreSQL uses a session advisory lock; installed SQLite uses local file locks. Orphaned `pending/running` Runs atomically become `failed / RUN_INTERRUPTED` with a terminal event; repeated startup is idempotent. Agent execution is not resumed.
- **Crash boundary:** committed artifacts survive. Complete Evidence, execution records, and context audits are primarily archived at finalization, so events can survive while corresponding artifacts and audit records remain absent.
- **Deployment scope:** local, single tenant, one worker, lifespan enabled. Remote login, multi-user authorization, distributed coordination, automated retention/backups and customer data-source configuration are not implemented. The launcher supervises its child processes; stopping it terminates those processes. Long-running service installation requires a separate supervisor and shutdown policy.

History/replay require persistent storage: installed SQLite or PostgreSQL; the development memory mode cannot provide them. Typical replay errors: `RUN_NOT_FOUND` (404), invalid/conflicting cursors (422), `INVALID_EVENT_CURSOR` or `EVENT_HISTORY_GAP` (409), `REPLAY_BUSY` (429). Model protocol failures and tool rejection remain explicit diagnosis results.

## Evaluation

The fixed diagnosis suite runs through the application runtime. Automated checks measure tool contracts, Run-scoped Evidence identity, report references, context visibility, and usage metadata. Human review evaluates each report claim against its cited Evidence and a frozen case standard. Retrieval experiments report fragment-level Recall, Precision, and MRR separately.

```powershell
.\.venv\Scripts\python.exe -X utf8 -m evidenceops.evaluation --mode mock --output eval_result_mock.json
.\.venv\Scripts\python.exe -X utf8 -m evidenceops.evaluation review-freeze `
  eval_result_real.json --cases samples/evaluation/cases.json `
  --references samples/evaluation/semantic_references.json --output eval_review_batch.json
.\.venv\Scripts\python.exe -X utf8 -m evidenceops.evaluation review `
  eval_review_batch.json --reviewer reviewer-a
```

Set provider configuration and use `--mode real` for a real-model run. Freeze the exact output, case set, and semantic references before review. The review workflow supports independent reviewers, dispute tracking, adjudication, and validated JSON import/export. Historical results without a captured model request report Evidence visibility as unknown.

| Metric | Definition |
| --- | --- |
| `rule_pass_rate` | Rule-passed cases / all cases |
| `semantic_quality.root_cause_support_rate` | Root causes rated fully supported / eligible reviewed root causes |
| `semantic_quality.recommendation_evidence_support_rate` | Recommendations rated fully supported / eligible reviewed recommendations |
| `semantic_quality.required_fact_coverage_rate` | Applicable required facts covered / applicable required facts |
| `semantic_quality.evidence_insufficient_correct_refusal_rate` | Appropriate responses / reviewed insufficient-evidence cases |

Runs without a report remain in execution checks and are excluded from claim-quality denominators. Disputed reviews stay outside semantic quality rates until adjudicated. Single-review results do not claim inter-rater agreement. Mock results verify engineering behavior, not real-model accuracy. See the [human semantic review guide](docs/evaluation-human-review-v1.md) for the full workflow.

## Testing

```powershell
.venv/Scripts/python.exe -m pip install -r requirements-dev.txt
$env:PYTHONPATH=(Join-Path $PWD.Path 'src')
.\.venv\Scripts\python.exe -X utf8 -m pytest -q -p no:cacheprovider
```

Coverage includes domain rules, tools, providers, persistence, evaluation, streaming, budgets, cancellation, replay, and startup reconciliation. PostgreSQL tests are opt-in: configure database variables and set `EVIDENCEOPS_TEST_POSTGRES='1'` before pytest, then remove it afterward. They use isolated schemas and test lock keys. Real-provider acceptance is separate from deterministic regression.

The parser requires a C++20 compiler, CMake 3.20 or later, and Python 3 for the CLI contract tests. Build and test it independently:

```powershell
cd cpp/log_evidence_engine
cmake -S . -B build -DCMAKE_BUILD_TYPE=Debug
cmake --build build
ctest --test-dir build --output-on-failure
```

Frontend checks:

```powershell
cd frontend
npm test
npm run typecheck
npm run build
```

Playwright CLI scenarios cover diagnosis/cancellation/reconnect, history, evidence, connection management, installation, backup/restore, failures, file races, keyboard interactions and 320–1440 px layouts. They require isolated services on `3011/8011` and `3015/8015`, deterministic providers and a fresh installation directory for first-run tests. Never run mutation/restore scenarios against customer data. [The test report](frontend/FRONTEND_TEST_REPORT.md) records a dated verification run and its limits.

`frontend/tests/serve_backend.py` provides the isolated backend factory; `EVIDENCEOPS_BROWSER_TEST_ROOT` selects a fresh test directory. Regular scenarios use web 3011 / API 8011. Installed scenarios use web 3015 / API 8015 with the same fresh data directory on both sides, using `create_installed_app` with the `build_test_app` factory. Test providers inject failures and delays without contacting vendors.

After preparing those services, run from the repository root:

```powershell
npx.cmd --yes --package @playwright/cli playwright-cli -s=evidenceops open http://127.0.0.1:3011 --browser msedge
.venv/Scripts/python.exe frontend/tests/run_browser_audit.py
```

First-run scenarios require an uninitialized directory. Select individual groups with, for example, `run_browser_audit.py failures audit-regressions`. Results, logs, screenshots and isolated databases go to the ignored `output/playwright/` directory.

## Contributing

Keep domain rules separate from model/database adapters and frontend transport. Include relevant failure-path tests and matching API/configuration documentation in both READMEs. Do not commit credentials, local databases, personal files, or temporary evaluation runs. Reviewed and traceable evaluation baselines may be committed with their case set and scope documented. Python files pin direct dependencies; frontend installs use `package-lock.json`. See [CONTRIBUTING.md](CONTRIBUTING.md) for the development setup, test commands, and pull-request checklist.

## Security

See [SECURITY.md](SECURITY.md) for how to report vulnerabilities privately. Do not open public issues for suspected security problems.

## License

Released under the [Apache License 2.0](LICENSE).
