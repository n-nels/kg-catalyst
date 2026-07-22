# Session Notes — 2026-07-21

## Where We Left Off

Completed **ENTITY_RESOLUTION** (stage 6 of 12). All 255 tests passing (205 existing + 50 new resolution tests). Next stage is **GRAPH_LOADING** (stage 7).

## What Was Done This Session

- Built `src/resolution/registry.py` — `EntityRegistry` class accumulates global-scope entities (supports, prep_methods, feeds, catalysts) across papers. Methods: `ingest()`, `get_entries()`, `get_canonical_ids()`, `get_name_to_ids()`, `merge_entries()`, `remove_entries()`.
- Built `src/resolution/dedup.py` — `ExactDedup` (detects same canonical IDs across papers, skips self-loops), `FuzzyDedup` (Levenshtein-based name similarity via `difflib.SequenceMatcher`, auto-merge above 0.92, review queue above 0.70), `_name_similarity()` helper. Human review queue entries go to `ReviewQueueEntry` for ambiguous matches.
- Built `src/resolution/resolve.py` — Two public functions: `resolve(graph, merge_map)` applies a pre-built merge map to a single paper; `resolve_batch(graphs)` runs the full pipeline (build registry → exact dedup → fuzzy dedup → build merge map → apply to all papers). Handles transitive merges and higher-confidence-wins tiebreaking. Cross-references from paper-scoped entities (experiment.catalyst_id, test_condition.feed_id) are remapped. Paper-scoped entities (experiments, test conditions, reactors, characterizations) are never merged.
- Built `src/resolution/__init__.py` — Public API exports.
- Wrote 50 tests in `tests/unit/test_resolution.py` — covering EntityRegistry (9 tests), name similarity (6 tests), exact dedup (5 tests), fuzzy dedup (7 tests), resolve single paper (10 tests), merge map building (4 tests), batch resolution (9 tests).

## Design Decisions

- **Self-loop skip** — When two papers share the same canonical ID, no dedup candidate is emitted (the IDs are already identical, no remap needed). This avoids infinite loops in `_build_merge_map` chain resolution.
- **Merge map priority** — Higher-confidence candidates take precedence. The first candidate (sorted by confidence desc) for each original_id wins.
- **Fuzzy matching uses `difflib`** — No external dependency (`rapidfuzz` not added). `SequenceMatcher` provides sufficient accuracy for canonical name comparison.
- **Threshold defaults** — `auto_merge_threshold=0.92`, `review_threshold=0.70`. Below review threshold → ignored. Between review and auto → human review queue. Above auto → auto-merge.

## Uncommitted Changes

**New files:** `src/resolution/__init__.py`, `src/resolution/registry.py`, `src/resolution/dedup.py`, `src/resolution/resolve.py`, `tests/unit/test_resolution.py`

**Modified files:** `docs/plan.md` (marked stage 6 ✅)

**→ Commit these before starting GRAPH_LOADING.**

## Next Stage: GRAPH_LOADING (stage 7)

**Inputs:** All `data/resolved/{doi_slug}.resolved.json` (ResolvedGraph)
**Outputs:** Neo4j + `data/loaded/{doi_slug}.load_receipt.json` (LoadReceipt)

Key work items:
1. **Idempotent Cypher MERGE** — keyed on deterministic `id` with per-label uniqueness constraints.
2. **Load order:** Element canonical vocabulary → Paper → ParsedBlocks (with HAS_BLOCK edges) → global satellites (Support, Feed, PrepMethod) → Catalyst (with role-typed metal edges, `SUPPORTED_ON`, `PREPARED_BY`) → TestCondition → Experiment → Provenance sidecars via `HAS_PROVENANCE`.
3. **Edge properties** — `loading_wt_pct` MERGEd atomically with edges.
4. **Version stamps** — all three version stamps written at MERGE time.
5. **Manifests** — `LoadReceipt` with node/edge counts, version stamps, wall time.

**Reference files for GRAPH_LOADING:**
- `schemas/graphs.py` — `ResolvedGraph` model
- `docs/interface_contracts.md` — LoadReceipt payload spec
- `cypher/` — Constraint definitions

**Test command:** `.venv\Scripts\python.exe -m pytest tests/unit/ -v`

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
schemas/ids.py                  — Deterministic ID functions
schemas/versions.py             — Version stamps
vocab/units.yaml                — Unit conversion rules
vocab/supports.yaml             — Support canonical names
vocab/prep_methods.yaml         — Prep method canonical names
configs/default.yaml            — Pipeline config (model, paths, validation thresholds)
docs/interface_contracts.md     — Inter-stage artifact specs
docs/plan.md                    — Project plan (mark stage 6 ✅)
```
