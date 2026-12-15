# EvidenceOps Documentation Hub

> This index separates current behavior, operating guides, design history, and phase handoffs. For implementation status, use the source, tests, and [architecture status](architecture-status.md).

<div align="right"><a href="README.md">简体中文</a></div>

## Start here

| Goal | Start with |
| --- | --- |
| Understand the project and run the demo | [Project overview](../README.en.md) · [Quick start](../README.en.md#quick-start) |
| Understand current architecture and limits | [Architecture status](architecture-status.md) |
| Install and operate locally | [Installation and storage](../CUSTOMER_INSTALLATION.md) |
| Set up development and run tests | [Contributing](../CONTRIBUTING.md) |
| Run semantic evaluation | [Human review v1](evaluation-human-review-v1.md) · [Evaluation CLI guide](../samples/evaluation/README.md) |
| Integrate the frontend model settings | [Model connection contract](../frontend/MODEL_CONNECTIONS_CONTRACT.md) |
| Build or run the C++ log parser | [Log parser CLI](../cpp/log_evidence_engine/README.md) |

## Architecture and design

| Document | Status | Contents |
| --- | --- | --- |
| [Architecture status](architecture-status.md) | Maintained | Current implementation, boundaries, risks, and operating limits |

## Evaluation and baselines

| Document or data | Purpose |
| --- | --- |
| [Human semantic review v1](evaluation-human-review-v1.md) | Freeze real batches, review claims independently, resolve disputes, and interpret metrics |
| [Evaluation CLI guide](../samples/evaluation/README.md) | Run the offline suite and continue human review |
| `eval_*.json` | Saved diagnosis evaluation runs |
| `samples/knowledge/rag_*_20261203*.json` | Corpus inventory and retrieval experiments over development and holdout sets |
| `samples/knowledge/fragment_*_result.json` | Fragment-level BM25 and retrieval-fusion results |

JSON files are dated experiment artifacts with a specific corpus and scope. They do not establish current database state, online quality, or large-scale production performance. Use a new output filename for each run and retain prior baselines for comparison.

## Phase handoffs

[`docs/handoffs/`](handoffs/) contains RAG, frontend, and log-Agent teaching and handoff material. Numbering reflects a learning and implementation sequence, while the current work plan may have moved on. Verify implementation against current source, tests, and architecture documentation.

## Dated validation records

- [Frontend acceptance report](../frontend/FRONTEND_TEST_REPORT.md) records browser and frontend validation from 2026-10-15.

These are historical records. Their dates and test counts describe the recorded runs. Re-run the relevant checks to determine current validation status.

## Project governance

- [Contributing](../CONTRIBUTING.md)
- [Security reporting](../SECURITY.md)
- [Code of conduct](../CODE_OF_CONDUCT.md)
- [Changelog](../CHANGELOG.md)
