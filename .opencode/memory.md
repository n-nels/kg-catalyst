# Session Notes — 2026-07-22

## Where We Left Off

Completed **VALIDATION_QC** (stage 8 of 12). All 348 tests passing (293 existing + 55 new QC tests). Next stage is **EMBEDDING_LAYER** (stage 9).

## What Was Done This Session

- Built `src/qc/cypher.py` — Cypher fetch queries for QC validation: `FETCH_CATALYSTS_WITH_METALS`, `FETCH_CATALYSTS_SUPPORTED_ON`, `FETCH_EXPERIMENTS`, `FETCH_TEST_CONDITIONS`, `FETCH_PROVENANCE`, `FETCH_FACT_NODES`, `FETCH_VERSION_STAMPS`.
- Built `src/qc/checks.py` — 15 check functions operating on plain data dicts:
  - **Range checks**: `check_loading_ranges`, `check_selectivity_ranges`, `check_conversion_ranges`, `check_yield_ranges`, `check_dispersion_ranges`
  - **Coherence checks**: `check_selectivity_sums`, `check_metal_loading_sums`, `check_feed_sums`
  - **Completeness checks**: `check_catalyst_has_active_metal`, `check_catalyst_supported_on`, `check_experiment_has_temperature`, `check_experiment_linked_testcondition`, `check_fact_nodes_have_provenance`
  - **Space-velocity**: `check_space_velocity_values`
  - **Version-integrity**: `check_version_stamps`
- Built `src/qc/qc.py` — `QCRunner` class with `run_paper(receipt) → (QCReport, list[ReviewQueueEntry])`. Orchestrates Neo4j fetch, runs all checks, builds report, identifies review queue entries from provenance status/confidence and check failures.
- Built `src/qc/__init__.py` — Public API exports `QCRunner`.
- Wrote 55 tests in `tests/unit/test_qc.py` — covering all 15 check functions (43 tests) and the QCRunner orchestrator (12 tests: empty graph, all checks run, failing checks, review entries for low confidence/extraction_failed/ambiguous, custom config, doi_slug propagation, version stamp checks).

## Design Decisions

- **Check functions are pure** — Accept plain data dicts (from Cypher results), return `CheckResult` lists. No Neo4j dependency in check logic. This makes unit testing trivial with mock data.
- **QCRunner handles Neo4j** — The orchestrator executes Cypher queries, transforms results into dicts, and passes them to check functions. Tests mock Neo4j at the session level.
- **Review queue mapping** — `_check_name_to_reason()` uses explicit sets for range, coherence, and completeness check names rather than substring matching, preventing false positives.
- **Feed components parsed from JSON** — `check_feed_sums` parses `components_json` from the TestCondition record (stored as JSON string in Neo4j by GraphLoader), handling JSON decode errors gracefully.
- **Catalyst support_id merged from two queries** — `FETCH_CATALYSTS_WITH_METALS` returns support_id from the Catalyst node, but `FETCH_CATALYSTS_SUPPORTED_ON` confirms the SUPPORTED_ON edge. QCRunner merges both for completeness checks.

## Uncommitted Changes

**New files:** `src/qc/__init__.py`, `src/qc/cypher.py`, `src/qc/checks.py`, `src/qc/qc.py`, `tests/unit/test_qc.py`

**Modified files:** `docs/plan.md` (marked stage 8 ✅), `.opencode/memory.md`

**→ Commit these before starting EMBEDDING_LAYER.**

## Next Stage: EMBEDDING_LAYER (stage 9)

**Key work items:**
1. Three embedding targets: Paper (title + abstract), TestCondition (narrative summary), ParsedBlock (every block independently).
2. Compositional embeddings on Catalyst nodes via role-typed metal edges + SUPPORTED_ON.
3. Neo4j 5.x vector indexes keyed on deterministic node IDs.
4. Embedding model version tracked alongside `extraction_version`.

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
schemas/ids.py                  — Deterministic ID functions
schemas/versions.py             — Version stamps
vocab/units.yaml                — Unit conversion rules
vocab/supports.yaml             — Support canonical names
vocab/prep_methods.yaml         — Prep method canonical names
vocab/elements.yaml             — Element canonical vocabulary (periodic table)
configs/default.yaml            — Pipeline config (model, paths, validation thresholds)
docs/interface_contracts.md     — Inter-stage artifact specs
docs/plan.md                    — Project plan (mark stage 8 ✅)
```
