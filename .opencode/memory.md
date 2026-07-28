# Session Notes — 2026-07-22

## Where We Left Off

Completed **EMBEDDING_LAYER** (stage 9 of 12). All 389 tests passing (293 existing + 55 QC tests + 41 new embedding tests). Next stage is **RETRIEVAL_INTERFACE** (stage 10).

## What Was Done This Session

- Built `src/embeddings/cypher.py` — Cypher queries for embedding pipeline:
  - **Fetch queries**: `FETCH_PAPER`, `FETCH_FIRST_BLOCK`, `FETCH_TEST_CONDITIONS`, `FETCH_TEST_CONDITION_CATALYST`, `FETCH_TEST_CONDITION_FEED`, `FETCH_PARSED_BLOCKS`, `FETCH_CATALYSTS_WITH_METALS`
  - **Set queries**: `SET_PAPER_EMBEDDING`, `SET_TEST_CONDITION_EMBEDDING`, `SET_PARSED_BLOCK_EMBEDDING`, `SET_CATALYST_EMBEDDING` — write embedding vectors onto existing nodes
  - **Index queries**: `CREATE_VECTOR_INDEX`, `DROP_VECTOR_INDEX` — Neo4j 5.x vector index management
- Built `src/embeddings/text.py` — Pure text composition functions (no Neo4j dependency):
  - `compose_paper_text(paper, first_block_text)` — title + abstract, fallback to first-section text
  - `compose_testcondition_text(tc, catalyst, feed)` — narrative summary from linked entities (catalyst name, support, metals, conditions, feed composition)
  - `compose_parsedblock_text(block)` — raw block text for narrative retrieval
  - `compose_catalyst_text(catalyst)` — compositional description from role-typed metal edges + SUPPORTED_ON
- Built `src/embeddings/embed.py` — `EmbeddingRunner` class with `run_paper(paper_id, doi_slug) → EmbeddingReceipt`. Orchestrates all four embedding targets, calls LiteLLM embedding API (or injectable `embed_fn` for testing), writes vectors back to Neo4j. Includes `ensure_indexes()` for vector index creation.
- Built `src/embeddings/__init__.py` — Public API exports `EmbeddingRunner`.
- Added `EmbeddingReceipt` model to `schemas/manifests.py` — tracks paper_id, doi_slug, counts per target, model_name, dimensions, embedding_version, wall_time_s.
- Added `EMBEDDING_VERSION = "0.1.0"` to `schemas/versions.py`.
- Updated `configs/default.yaml` — added `embedding` section (model_name, dimensions, batch_size, narrative_summary_template) and `embeddings_dir` to paths.
- Wrote 41 tests in `tests/unit/test_embeddings.py`:
  - **Text composition** (24 tests): `TestComposePaperText` (6), `TestComposeTestconditionText` (9), `TestComposeParsedblockText` (3), `TestComposeCatalystText` (6)
  - **EmbeddingRunner orchestrator** (12 tests): empty graph, paper embedding, abstract fallback, test conditions, parsed blocks, empty blocks skipped, catalysts, full pipeline, write verification, custom config, multiple TCs, TC without catalyst/feed
  - **ensure_indexes** (1 test): verifies 4 vector indexes created
  - **EmbeddingReceipt model** (2 tests): construction and defaults

## Design Decisions

- **Text composition is pure** — Like QC check functions, text composition functions accept plain data dicts and return strings. No Neo4j dependency. This makes unit testing trivial with mock data.
- **EmbeddingRunner handles Neo4j** — The orchestrator executes Cypher queries to fetch node data, passes results to text composition functions, calls the embedding API, and writes vectors back via SET queries. Tests inject a mock `embed_fn` instead of calling the API.
- **LiteLLM for embeddings** — Uses `litellm.embedding()` (same dependency as extraction), consistent with the provider-agnostic `{provider}/{model}` format. No new dependencies needed.
- **Injectable embed_fn** — `EmbeddingRunner` accepts an optional `embed_fn: (list[str]) → list[list[float]]` for testing. Production path uses LiteLLM.
- **Catalyst embeddings are global scope** — Catalyst nodes are embedded once (across all papers) since they're deduped at ENTITY_RESOLUTION. The runner fetches all catalysts, not paper-scoped ones.
- **Vector indexes use cosine similarity** — Standard for semantic search over text embeddings.
- **Mock session uses dispatch-based routing** — Test helper `_EmbeddingMockSession` routes queries by content keywords rather than the substring matching used in QC tests, avoiding false-positive keyword collisions.

## Uncommitted Changes

**New files:** `src/embeddings/__init__.py`, `src/embeddings/cypher.py`, `src/embeddings/text.py`, `src/embeddings/embed.py`, `tests/unit/test_embeddings.py`

**Modified files:** `docs/plan.md` (marked stage 9 ✅), `.opencode/memory.md`, `schemas/manifests.py` (added EmbeddingReceipt), `schemas/versions.py` (added EMBEDDING_VERSION), `configs/default.yaml` (added embedding section + embeddings_dir)

**→ Commit these before starting RETRIEVAL_INTERFACE.**

## Next Stage: RETRIEVAL_INTERFACE (stage 10)

**Key work items:**
1. Dual-strategy retrieval: Structured (GraphRAG) path and Narrative (traditional RAG) path.
2. Query router selects strategy per query (LLM classifier or heuristic).
3. Structured path: NL query → semantic match on Paper/TestCondition embeddings → Cypher traversal to Experiment nodes.
4. Narrative path: NL query → semantic match on ParsedBlock embeddings → ranked text chunks with provenance.
5. Results optionally join Provenance sidecars for confidence, source location, raw values.

## Relevant File Paths

```
src/extraction/llm_client.py    — LiteLLM client (LLMConfig, LLMClient)
src/extraction/parser.py        — Raw JSON → entity objects
src/extraction/prompts.py       — Prompt formatting + vocab loading
src/extraction/extract.py       — Two-pass extraction orchestrator
src/parsing/document.py         — Markdown → ParsedBlock JSONL
src/normalization/units.py      — UnitConverter (12+ quantity families)
src/normalization/canonicalize.py — Support/prep method name canonicalization
src/normalization/range_checks.py — Range validation functions
src/normalization/normalize.py  — NormalizationLayer orchestrator
src/resolution/registry.py      — EntityRegistry (cross-paper entity tracking)
src/resolution/dedup.py         — ExactDedup + FuzzyDedup
src/resolution/resolve.py       — resolve() + resolve_batch() orchestrators
src/loading/cypher.py           — Cypher query templates + element vocab loader
src/loading/loader.py           — GraphLoader (idempotent Neo4j MERGE)
src/qc/cypher.py                — Cypher fetch queries for QC validation
src/qc/checks.py                — 15 check functions (range/coherence/completeness/SV/version)
src/qc/qc.py                    — QCRunner orchestrator (run_paper → QCReport + ReviewQueueEntry)
src/embeddings/cypher.py        — Cypher fetch/set queries for embedding pipeline
src/embeddings/text.py          — Pure text composition functions (4 targets)
src/embeddings/embed.py         — EmbeddingRunner orchestrator (run_paper → EmbeddingReceipt)
schemas/ids.py                  — Deterministic ID functions
schemas/versions.py             — Version stamps (includes EMBEDDING_VERSION)
vocab/units.yaml                — Unit conversion rules
vocab/supports.yaml             — Support canonical names
vocab/prep_methods.yaml         — Prep method canonical names
vocab/elements.yaml             — Element canonical vocabulary (periodic table)
configs/default.yaml            — Pipeline config (model, paths, validation, embedding)
docs/interface_contracts.md     — Inter-stage artifact specs
docs/plan.md                    — Project plan (mark stage 9 ✅)
```
