# EvidenceOps Architecture Status

> Maintained baseline checked against the repository on 2026-12-15. This page describes implemented behavior and known limits. The roadmap is separate from shipped capability.

## System profile

EvidenceOps is a local, evidence-driven Agent workbench for software incident diagnosis. The API uses a LangGraph staged workflow. The system remains a **single Agent**, with deterministic services owning tool execution, Evidence identity, report validation, and Run persistence.

```mermaid
flowchart LR
    Input["Web / HTTP / SSE"] --> API["FastAPI"] --> Service["DiagnosisService"]
    Service --> Plan["Tool planning"] --> Observation["Observation tools"] --> Knowledge["Knowledge retrieval"] --> Merge["Evidence merge"] --> Draft["Report draft"]
    Observation --> Runtime["ToolRuntime"]
    Knowledge --> Runtime
    Runtime --> Evidence["Run-scoped Evidence"]
    Evidence --> Merge
    Plan --> Context["Context assembly and budget"]
    Draft --> Context --> Model["LLM Gateway and provider"]
    Model --> Plan
    Model --> Draft
    Service --> Store[("SQLite / PostgreSQL")]
```

The Observation and Knowledge subgraphs execute tool calls selected during planning. Each subgraph has no independent reasoning loop. LangGraph does not own business transactions or persistent checkpoints. `EVIDENCEOPS_EXECUTION_ENGINE=agent_loop` retains the fallback execution path.

## Ownership boundaries

| Component | Responsibility |
| --- | --- |
| FastAPI | Validate requests and expose diagnosis, cancellation, history, and event replay endpoints |
| DiagnosisService | Own Run lifecycle, cancellation and timeout outcomes, report construction, and terminal persistence |
| LangGraph | Order planning, Observation, Knowledge, evidence merge, and report generation stages |
| ToolRuntime | Enforce registered tools, validate arguments, apply read-only policy, bound execution, and reject late results |
| Context assembly | Estimate each model request, reserve output capacity, select visible Evidence, and record context audits |
| Evidence and report services | Bind source snapshots to the active Run and validate structural references |
| Infrastructure | Provide providers, SQLAlchemy repositories, SSE persistence, PostgreSQL, and SQLite adapters |

Evidence IDs and Run ownership are checked deterministically. Those checks establish reference identity. Semantic support between a claim and its cited text is handled by the separate human review workflow.

## Retrieval and knowledge

- PostgreSQL with pgvector stores vector embeddings. Retrieval supports exact cosine and HNSW cosine paths.
- Lexical retrieval supports the earlier keyword baseline and BM25. BM25 reads published text and works without an Embedding provider.
- Hybrid BM25 and vector retrieval fuse ranks with RRF. It requires a ready EmbeddingSet for the published ChunkSet.
- HNSW is approximate. Exact cosine remains available for comparison. Current corpus experiments are small and do not establish production-scale recall or latency.
- Reranking, MMR, parent-child retrieval, and an automatic no-answer threshold are not implemented.

Knowledge references are troubleshooting material. They can inform investigation steps, while on-run observations provide facts about the current incident.

## Context and model usage

Every model request passes through the shared AgentLoop execution components, including when LangGraph is selected. The request estimator accounts for messages, tools, response format, output reservation, and Run budget. Context audits record the request fingerprint, estimates, visible Evidence identities, omissions, and budget details.

`heuristic-json-v1` is a text-based estimate, not a provider tokenizer. Provider-reported usage is recorded when present. Missing usage remains unknown. The current protocol keeps a fixed output reservation because the request type is not known before the provider responds.

## Persistence and recovery

Runs, reports, Evidence, model snapshots, context audits, and ordered execution events use SQLite in local installation mode or PostgreSQL when configured. SSE history can be replayed by cursor without rerunning the diagnosis. PostgreSQL integration tests use isolated schemas.

LangGraph Checkpoint persistence is disabled. A process restart reconciles an unfinished Run to a terminal failure rather than resuming model work. Cancellation is cooperative. A synchronous Embedding request already in progress may continue at the provider after the local caller stops waiting.

## Evaluation

The diagnosis evaluation suite separates automatic contract checks, runtime/model usage, retrieval measurements, and human claim review. Human review can assess root cause and recommendations per Claim, the relationship of each cited Evidence item, required-fact coverage, completeness, and answerability. Multiple reviewers can record disagreement and adjudication.

The repository contains dated evaluation and RAG experiment snapshots. They preserve comparison baselines for their recorded models, cases, corpus, and source state. A small fixed sample or a passing Mock suite does not establish general diagnostic quality.

## Deployment limits

- The supported deployment boundary is local, single tenant, and one API worker.
- Remote authentication, multi-user authorization, distributed coordination, and tenant isolation are not implemented.
- The sample Mock provider returns fixed demonstration behavior and does not interpret arbitrary user input.
- Pasted diagnosis text is treated as a problem description. It does not register or upload a log file.
- The C++ log parser supports its documented formats and resource bounds. It is not a general parser marketplace.

## Main code paths

| Area | Source |
| --- | --- |
| API wiring and execution-engine selection | `src/evidenceops/api/agent_app.py` and `src/evidenceops/application/agent_diagnosis_factory.py` |
| LangGraph stages | `src/evidenceops/application/langgraph_agent.py` |
| Model-call state and context assembly | `src/evidenceops/application/agent_loop.py` and `src/evidenceops/application/context_assembler.py` |
| Prompt and schema snapshots | `src/evidenceops/application/prompt_contract.py` |
| Tool boundaries | `src/evidenceops/application/tool_runtime.py` |
| Vector and hybrid retrieval | `src/evidenceops/application/vector_knowledge.py` and `src/evidenceops/application/hybrid_knowledge.py` |
| Human semantic review | `src/evidenceops/evaluation/review.py` and `docs/evaluation-human-review-v1.md` |
