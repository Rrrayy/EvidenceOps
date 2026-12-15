# RAG Pgvector Migration and Publication Consistency

## Batch Goal

This batch makes PostgreSQL vector storage usable with multiple embedding dimensions and verifies that a query does not mix a publication selected before a release with chunks from the release published while the query is waiting.

It does not prove that HNSW improves retrieval quality or latency for the current corpus. Those measurements need a representative corpus, a fixed query set, and a recorded pre-migration baseline.

## Failure Scenarios

The vector column is stored as an unbounded pgvector `vector` so multiple embedding profiles can share one table. PostgreSQL cannot build an HNSW index directly on that unbounded type because the index needs a concrete vector dimension. A migration that creates an index on `embedding vector_cosine_ops` fails with `column does not have dimensions`.

A second failure occurs when a request reads a publication, waits for query embedding, and another request changes the active publication. If retrieval reloads the pointer afterward, it can combine an old embedding set with a new chunk set. The publication pointer stores both identities and must be captured as one version.

## Implementation

### Dimension-specific HNSW expression indexes

`0012_pgvector_storage.py` backfills the native vector column from existing JSON vectors. It preserves each stored embedding and does not call an Embedding provider during migration.

For each stored dimension and configuration fingerprint, the migration creates a partial HNSW index over `embedding::vector(dimension)`. The query path uses the same cast, so PostgreSQL can match the query expression to the index. The dimension and fingerprint predicates isolate each index to a compatible embedding space.

The migration rejects malformed configuration fingerprints before composing index DDL. HNSW remains limited to 2,000 dimensions. Higher-dimensional profiles use exact cosine retrieval.

### Query and profile matching

`VectorKnowledgeService` passes the published embedding configuration fingerprint to `VectorRepository`. A multi-document vector query rejects mixed fingerprints. The repository validates the query dimension and fingerprint, then orders by pgvector cosine distance using a dimension-specific cast.

The exact PostgreSQL path remains available as the comparison baseline. The legacy JSON vector also remains available through the explicit JSON exact mode.

### Publication snapshot

The PostgreSQL integration test pauses a query after it has selected the current publication. While the query waits, the test creates and publishes a new ChunkSet and EmbeddingSet. The paused query must return the earlier pair. A subsequent query must return the new pair.

The test also verifies that the active pointer changes atomically, the old data remains queryable for the in-flight request, and a failed or unknown migration does not produce a successful partial startup.

## Files and Responsibilities

| File | Responsibility |
| --- | --- |
| `alembic/versions/0012_pgvector_storage.py` | Backfills native vectors and builds per-dimension, per-fingerprint HNSW expression indexes. |
| `src/evidenceops/infrastructure/database/vector_repository.py` | Validates profiles, builds retryable HNSW indexes for new profiles, and executes exact or HNSW vector queries. |
| `src/evidenceops/application/vector_knowledge.py` | Carries the captured publication identities and enforces one compatible embedding fingerprint per query. |
| `tests/test_installed_knowledge.py` | Tests the 0011-to-0012 PostgreSQL upgrade, query plans, exact/HNSW result agreement, and publication overlap. |
| `tests/test_trace_event_postgres.py` | Runs all migrations in a temporary schema while allowing the pgvector type from `public` to resolve. |

## PostgreSQL Verification

The isolated upgrade test creates a random schema, migrates it from an empty database state to revision 0011, inserts legacy JSON vectors, and upgrades through 0012. It verifies the vector backfill, expected HNSW index, query plan, exact cosine results, HNSW results, and publication consistency while a new ChunkSet is released.

The two explicit PostgreSQL integration tests passed. Temporary `installed_knowledge_*` schemas were removed after the tests. The public application schema remains at revision 0011.

The migration installs the PostgreSQL `vector` extension into `public`. The current local database reports pgvector 0.8.7. The extension is database-level support; application tables and test fixtures stay in their selected schemas.

## Current Corpus Limits

The local database currently contains 21 documents, 21 versions, 21 ChunkSets, 64 chunks, 21 EmbeddingSets, 57 vectors, and 18 publications. The 16 published vector profiles use the test configuration `provider=test`, `model=test-v1`, and 2 dimensions. The document IDs in `samples/knowledge/manifest.json` are not currently present in the database.

The repository-wide suite passed with 565 tests passed, 21 skipped, and 2 existing warnings. The dedicated PostgreSQL migration and event tests passed with 2 tests passed. The full suite skips PostgreSQL-only tests unless explicitly enabled, so the explicit PostgreSQL run is reported separately.

The local PostgreSQL server also reports a collation-version mismatch between the version used to create the database and the version in the current container image. It did not block these tests.

## Learning Notes

The pgvector cast `vector(d)` supplies a concrete dimension to the distance operator and HNSW index. It is a database type constraint for this expression, not a conversion that changes the stored vector values.

The publication pair behaves like an immutable generation handle. A query keeps the pair it read, similar to holding a stable snapshot object while another operation publishes a newer generation.

HNSW is approximate. Equality with exact results on this tiny test fixture verifies wiring and correctness for the tested rows, not recall at production scale. The current 64-chunk test-profile corpus is too small and uses non-production embeddings, so it cannot support a real retrieval-quality or latency claim.

## Next Acceptance

Before applying revision 0012 to the actual application schema, record a reproducible baseline against the intended knowledge documents using the actual Embedding configuration and fixed evaluation cases. The current database does not contain those manifest document IDs or Qwen vectors.

After the baseline is saved and reviewed, run the managed migration against the application schema. Repeat the same cases and compare exact cosine with HNSW for required-chunk recall, ranking, latency, and returned candidate count. Keep quality changes separate from index-path and database migration correctness.
