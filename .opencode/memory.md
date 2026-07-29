# Session Notes — 2026-07-28

## Where We Left Off

Completed **RETRIEVAL_INTERFACE** (stage 10 of 12). 431 tests passing (293 existing + 55 QC + 41 embedding + 50 retrieval). Pre-existing: 8 extraction tests fail due to missing `litellm` dependency (unrelated). Next stage is **ML_EXPORT** (stage 11).

## What Was Done This Session

- Built `src/retrieval/models.py` — Pydantic result models:
  - `StructuredResult`: experiment-level results with catalyst, support, feed, performance data, provenance, and match source (paper/testcondition)
  - `NarrativeResult`: text chunks from ParsedBlock vector search with section and paper metadata
  - `SearchProvenance`: optional provenance sidecar info
  - `SearchResponse`: top-level response with query, strategy, both result lists, wall time

- Built `src/retrieval/cypher.py` — Cypher queries for dual-path retrieval:
  - `SEARCH_PAPER_EMBEDDING`: vector search on Paper index → traverse to Experiments via REPORTED_IN, USES_CATALYST, MEASURED_UNDER, SUPPORTED_ON, HAS_FEED, HAS_PROVENANCE
  - `SEARCH_TESTCONDITION_EMBEDDING`: vector search on TestCondition index → traverse to Experiments via MEASURED_UNDER
  - `SEARCH_PARSEDBLOCK_EMBEDDING`: vector search on ParsedBlock index → text chunks with paper metadata
  - `LOOKUP_CATALYST_BY_ELEMENT`: direct element-level graph query (no embedding needed)
  - Metal descriptions built in Python (no APOC dependency)

- Built `src/retrieval/router.py` — Heuristic query router:
  - Regex for quantitative patterns (comparisons, numbers+units, percentages, ranges)
  - Catalyst formula pattern (e.g., "Pt/TiO2", "5%Pt/CeO2")
  - Word-boundary regex for short element symbols (avoiding false matches like "ni" in "mechanism", "cr" in "describe")
  - Separate phrase matching for longer structured/narrative keywords
  - Returns "structured", "narrative", or "hybrid" strategy

- Built `src/retrieval/engine.py` — `RetrievalEngine` orchestrator:
  - `search(query, top_k) → SearchResponse`: route + execute + combine
  - `search_structured(query, top_k) → list[StructuredResult]`: embeds query, searches both Paper + TestCondition indexes, deduplicates by experiment_id
  - `search_narrative(query, top_k) → list[NarrativeResult]`: embeds query, searches ParsedBlock index
  - Injectable `embed_fn` for testing (same pattern as `EmbeddingRunner`)
  - Injectable `route_fn` for custom routing logic
  - Python builders for metal descriptions and feed descriptions from Neo4j record data

- Updated `src/retrieval/__init__.py` — Public API exports `RetrievalEngine`, result models, `route()`

- Wrote 50 tests in `tests/unit/test_retrieval.py`:
  - **Model construction and defaults** (12 tests): `SearchProvenance`, `StructuredResult`, `NarrativeResult`, `SearchResponse`
  - **Helper builders** (7 tests): metal descriptions, feed descriptions, provenance extraction, `_record_to_structured`
  - **Query router** (12 tests): empty query, quantitative, catalyst pattern, narrative keywords, catalyst pattern trumps narrative, element words, structured keywords alone, generic hybrid, element symbols, SCR keywords, narrative alone, mixed signals
  - **RetrievalEngine** (19 tests): empty results, no embed_fn, paper index, both indexes with dedup, multiple results, full record, null experiment skipped, narrative blocks, empty blocks skipped, top-k, strategy routing (structured/narrative/hybrid), query preservation, wall time

## Design Decisions

- **Dual-index structured search** — `search_structured` queries both Paper and TestCondition vector indexes and deduplicates results by `experiment_id`. This catches matches from either paper-level (title/abstract) or condition-level (narrative summary) semantics. Results are sorted by score and capped at `top_k`.
- **Metal descriptions built in Python** — Unlike an earlier draft that used `apoc.text.join` in Cypher, metal descriptions are now built in `_build_metals_description()`. This avoids the APOC plugin dependency and keeps the Cypher queries portable.
- **Word-boundary matching for short keywords** — The router separates short element symbols (≤3 chars, e.g., "Pt", "Ni", "Cr") into a word-boundary regex (`\bpt\b`, etc.) while keeping longer phrases ("catalyst", "conversion", "temperature") as substring checks. This prevents false positives like "ni" in "mechanism" or "cr" in "describe".
- **Router is heuristic-only for now** — No LLM-based classifier. The heuristic handles the common query shapes and can be extended or replaced by providing a custom `route_fn` to `RetrievalEngine`.
- **No `api/` module yet** — The architecture.md sketches an `api/retrieval.py` surface. For now the engine lives in `src/retrieval/` following the same convention as `src/embeddings/`. The public API is exported through `src/retrieval/__init__.py`.

## Uncommitted Changes

**New files:**
- `src/retrieval/__init__.py`
- `src/retrieval/models.py`
- `src/retrieval/cypher.py`
- `src/retrieval/router.py`
- `src/retrieval/engine.py`
- `tests/unit/test_retrieval.py`

**Modified files:**
- `docs/plan.md` (marked stage 10 ✅, updated pipeline flow)

**→ Commit these before starting ML_EXPORT.**

## Next Stage: ML_EXPORT (stage 11)

**Key work items:**
1. Flat feature table via Cypher joining Experiment → TestCondition → Catalyst (metal loadings unpacked from role-typed edges), Support, FeedComposition, PreparationMethod.
2. All numerics in canonical units.
3. One row per Experiment (~6,000 rows).
4. Optional Provenance join exposes per-field confidence as sample weights.
5. Version stamps available as filter columns.

## Relevant File Paths

```
src/retrieval/__init__.py       — Public API (RetrievalEngine, models, route)
src/retrieval/models.py         — Pydantic result models (StructuredResult, NarrativeResult, SearchResponse)
src/retrieval/cypher.py         — Cypher queries for vector search + graph traversal
src/retrieval/router.py         — Heuristic query router
src/retrieval/engine.py         — RetrievalEngine orchestrator (search, search_structured, search_narrative)
src/embeddings/embed.py         — EmbeddingRunner (vector index creation)
src/embeddings/cypher.py        — Vector index management queries
tests/unit/test_retrieval.py    — 50 tests for retrieval interface
```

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
docs/plan.md                    — Project plan (mark stage 10 ✅)
```
