# Session Notes — 2026-07-22

## Where We Left Off

Completed **GRAPH_LOADING** (stage 7 of 12). All 293 tests passing (255 existing + 38 new loading tests). Next stage is **VALIDATION_QC** (stage 8).

## What Was Done This Session

- Built `src/loading/cypher.py` — Cypher query templates for all 13 node labels (Element, Paper, ParsedBlock, Support, FeedComposition, PreparationMethod, Catalyst, Reactor, TestCondition, Experiment, Characterization, Provenance, Author) and 11 edge types (WROTE, HAS_BLOCK, HAS_ACTIVE_METAL, HAS_PROMOTER, HAS_DOPANT, SUPPORTED_ON, PREPARED_BY, USES_CATALYST, MEASURED_UNDER, REPORTED_IN, HAS_FEED, TESTED_IN, HAS_PROVENANCE). Also includes `load_element_vocab()` helper to load `vocab/elements.yaml` and `ROLE_EDGE_LABEL` mapping (active→HAS_ACTIVE_METAL, promoter→HAS_PROMOTER, dopant→HAS_DOPANT).
- Built `src/loading/loader.py` — `GraphLoader` class with `load_paper()` and `load_batch()`. Idempotent MERGE keyed on `{id: $id}` with per-label constraints. Load order: Elements (from catalyst metals, vocab-backed, deduplicated) → Paper → ParsedBlocks → global satellites (Support, Feed, PrepMethod) → Catalysts (metal edges + SUPPORTED_ON + PREPARED_BY) → Reactors → TestConditions (HAS_FEED, TESTED_IN, REPORTED_IN) → Experiments (USES_CATALYST, MEASURED_UNDER, REPORTED_IN) → Characterizations → Provenance sidecars (HAS_PROVENANCE). Provenance pointers aggregated into 1:1 sidecar nodes (max confidence, worst status, combined source_location). All three version stamps written at MERGE time. Feed components stored as JSON. Edge properties (loading_wt_pct) MERGEd atomically.
- Built `src/loading/__init__.py` — Public API exports `GraphLoader`.
- Wrote 38 tests in `tests/unit/test_loading.py` — covering element vocabulary loading (4 tests), role edge labels (1 test), receipt generation (2 tests), merge statistics (2 tests), query correctness (10 tests), parsed blocks (2 tests), multi-metal catalysts (1 test), batch loading (2 tests), idempotency (1 test), version stamps (1 test), edge properties (2 tests), feed components JSON (1 test), provenance materialization (2 tests), empty entities (2 tests), multiple experiments (1 test), element creation (3 tests).

## Design Decisions

- **Element auto-creation** — Element nodes are created on-the-fly from catalyst metals, backed by `vocab/elements.yaml`. Unknown elements are logged as warnings and skipped. Deduplication within a single paper load via `seen` set.
- **`SET n += $props`** — Properties set via `+=` to merge into existing node properties rather than replacing all, ensuring idempotent re-load preserves extra properties.
- **Provenance aggregation** — Multiple `ProvenancePointer`s on one entity are collapsed into a single `Provenance` sidecar node. Confidence = max across pointers. Status = worst priority. Source location = JSON list of block references when >1 pointer, else simple `{block_id}:[{start}..{end})` format.
- **Feed components as JSON** — `FeedComposition.components` stored as `components_json` string property on the Neo4j node, not as sub-nodes.
- **Cypher templating** — Used `str.replace()` for dynamic labels (edge type, source label) instead of `str.format()` to avoid conflicts with `{id: $id}` Cypher syntax.

## Uncommitted Changes

**New files:** `src/loading/__init__.py`, `src/loading/cypher.py`, `src/loading/loader.py`, `tests/unit/test_loading.py`

**Modified files:** `docs/plan.md` (marked stage 7 ✅), `.opencode/memory.md`

**→ Commit these before starting VALIDATION_QC.**

## Next Stage: VALIDATION_QC (stage 8)

**Inputs:** Neo4j graph + `data/loaded/{doi_slug}.load_receipt.json` (LoadReceipt)
**Outputs:** `data/qc/{doi_slug}.qc.json` (QCReport) + append to `data/registry/review_queue.jsonl`

Key work items:
1. **Range checks** per canonical-unit table.
2. **Coherence checks** — selectivity sums ≈ 100%, metal loadings ≤ 100%, feed sums ≈ 100%.
3. **Completeness checks** — every Catalyst has ≥1 HAS_ACTIVE_METAL and exactly one SUPPORTED_ON; every Experiment has T + linked TestCondition; every fact-bearing node has a HAS_PROVENANCE sidecar.
4. **Space-velocity consistency checks**.
5. **Version-integrity checks**.
6. **Human review queue** — populated from Provenance where status ∈ {extraction_failed, ambiguous}, confidence below threshold, or range check failed.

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
schemas/ids.py                  — Deterministic ID functions
schemas/versions.py             — Version stamps
vocab/units.yaml                — Unit conversion rules
vocab/supports.yaml             — Support canonical names
vocab/prep_methods.yaml         — Prep method canonical names
vocab/elements.yaml             — Element canonical vocabulary (periodic table)
configs/default.yaml            — Pipeline config (model, paths, validation thresholds)
docs/interface_contracts.md     — Inter-stage artifact specs
docs/plan.md                    — Project plan (mark stage 7 ✅)
```
