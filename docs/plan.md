# H₂-SCR Knowledge Graph — Coding Agent Orientation

## Purpose

Extract a queryable,ML-ready knowledge graph of hydrogen-selective catalytic reduction catalysts from ~200papers (Semantic Scholar metadata + pre-converted markdown). Target:~6,000Experiment rows, all in canonical units, every fact provenance-linked to source text.

## Companion Documents

- **`id_spec.md`** — deterministic node ID formats, slug rules, composite hash definitions. Consult before writing any code that constructs an entityID.
- **`interface_contracts.md`** — inter-stage handoff artifacts, directory layout, file formats (JSON vs JSONL), payload model shapes, manifest + config-hash conventions. Consult before writing any code that reads or writes a pipeline artifact.
- **`architecture.md`** — three-graph system context, package boundaries, cross-graph identity via composition-hash. Consult before touching anything with external-consumer implications (the api/ module, label namespacing, hash exposure).
- **`schema_spec.md`**
- **`tree_diagram.md`**

## Pipeline Flow

```
✅ SCHEMA_DEFINITION → ✅ CORPUS_INGESTION → ✅ DOCUMENT_PARSING → ✅ EXTRACTION_PIPELINE → ✅ NORMALIZATION_LAYER → ✅ ENTITY_RESOLUTION → ✅ GRAPH_LOADING → ✅ VALIDATION_QC → ✅ EMBEDDING_LAYER → ✅ RETRIEVAL_INTERFACE → ✅ ML_EXPORT → ✅ ORCHESTRATION
```

✅ **All 12 stages complete.**

## Workstreams

1. ✅ **SCHEMA_DEFINITION** — Formalize the 12-node ontology. Two-tier granularity, Element canonical vocabulary, role-typed metal edges with `loading_wt_pct`, sidecar Provenance nodes, canonical units enforced. Deliverables: Pydantic v2 models under `schemas/`, Cypher constraints, arrows.app diagram, controlled vocabularies YAML (units, elements, supports, prep methods, atmospheres, precursors), exemplar records, `CHANGELOG.md` initialized at v0.1.0.

2. ✅ **CORPUS_INGESTION** — Ingest Semantic Scholar JSON alongside pre-converted `.md` files, keyed by DOI. Build paper registry `{doi, semantic_scholar_id, corpusId, md_path, metadata_json, authors[]}` as anchor for all `paper:{doi_slug}` IDs. Handle null abstracts and closed-access flags.

3. ✅ **DOCUMENT_PARSING** — Parse `.md` into section-tagged blocks (abstract, experimental, results, tables, figure captions) with byte-offset provenance for every span. Markdown-aware sectioning, pipe-table detection, figure/caption extraction. Byte offsets feed `Provenance.source_location`.

4. ✅ **EXTRACTION_PIPELINE** — Two-pass LLM extraction using [LiteLLM](https://docs.litellm.ai/) for provider-agnostic LLM calls. Pass 1: paper-level entities (catalysts with role-tagged metals, supports, feeds, prep methods, reactors). Pass 2: results-table walk emitting paper-scoped TestCondition and Experiment records. Capture raw value + raw unit as reported; conversion happens in normalization. Space-velocity extraction disambiguates GHSV vs WHSV vs space-time via `space_velocity_type` field. Every fact stamped with `extraction_version`. Model string uses LiteLLM format: `{provider}/{model}` (e.g., `openai/gpt-4o`, `anthropic/claude-3-5-sonnet`).

5. ✅ **NORMALIZATION_LAYER** — Canonicalization functions per node type. Unit conversion functions per quantity family (~10 total), each returning `(canonical_value, conversion_note)` logged to Provenance. Range checks flag out-of-range values. Assigns deterministic IDs per `id_spec.md`. Every node stamped with `canonicalization_version`.

6. ✅ **ENTITY_RESOLUTION** — Dedupe global-scope nodes via exact canonical-ID match first, then fuzzy match with human review. Element nodes near-fully-deduped by construction. FeedComposition dedup uses canonical-unit numeric values post-conversion. Paper-scoped nodes never merged across papers. Author disambiguation uses Semantic Scholar `authorId`. Merges preserve all incoming Provenance references.

7. ✅ **GRAPH_LOADING** — Idempotent Cypher `MERGE` keyed on deterministic `id` with per-label uniqueness constraints. Load order: Element canonical vocabulary → Paper → ParsedBlocks (with HAS_BLOCK edges) → global satellites (Support, Feed, PrepMethod) → Catalyst (with role-typed metal edges, `SUPPORTED_ON`, `PREPARED_BY`) → TestCondition → Experiment → Provenance sidecars via `HAS_PROVENANCE`. Edge properties (`loading_wt_pct`) MERGEd atomically with edges. All three version stamps written at MERGE time.

8. ✅ **VALIDATION_QC** — Range checks per canonical-unit table. Coherence checks (selectivity sums ≈ 100%, metal loadings≤ 100%, feed sums ≈ 100%). Completeness checks (every Catalyst has ≥1 `HAS_ACTIVE_METAL` and exactly one `SUPPORTED_ON`; every Experiment has T + linked TestCondition; every fact-bearing node has a `HAS_PROVENANCE` sidecar). Space-velocity consistency checks. Version-integrity checks. Human review queue populated from Provenance where `status ∈ {extraction_failed,ambiguous}`, confidence below threshold, or range check failed.

9. ✅ **EMBEDDING_LAYER** — Three embedding targets: Paper (title + abstract; fallback to first-section text when abstract null), TestCondition (narrative summary from linked entities), andParsedBlock (every parsed text block embedded independently to support narrative retrieval over source text). Compositional embeddings on Catalyst nodes via role-typed metal edges + `SUPPORTED_ON`. Neo4j5.x vector indexes keyed on deterministic node IDs. Embedding model version tracked alongside `extraction_version`.

10. ✅ **RETRIEVAL_INTERFACE** — Dual-strategy retrieval serving complementary query shapes. Structured (GraphRAG) path: embed query → vector search on Paper + TestCondition indexes → Cypher traversal to Experiment nodes with catalyst, support, feed, and performance data, with optional Provenance sidecar joins. Narrative (RAG) path: embed query → vector search on ParsedBlock index → ranked text chunks with section and paper metadata. Heuristic query router classifies by quantitative patterns, catalyst formulas, and domain keywords; routes to structured, narrative, or hybrid strategy. `RetrievalEngine` in `src/retrieval/` with injectable `embed_fn` for testability. 50 unit tests with mocked Neo4j.

11. ✅ **ML_EXPORT** — Cypher query joins Experiment → TestCondition → Catalyst (metal loadings unpacked from role-typed edges), Support, FeedComposition, PreparationMethod. All numerics in canonical units. One row per Experiment (~6,000 rows). Optional Provenance confidence column. Version stamps included as filter columns. `ExportEngine` in `src/export/` with `export_all()` → `list[MlExportRow]`, `export_to_dicts()` → `list[dict]`, `export_csv(path)` → row count. Metal edge types (`HAS_ACTIVE_METAL`, etc.) normalised to role names (`active`, `promoter`, `dopant`) in Python. 37 unit tests with mocked Neo4j.

12. ✅ **ORCHESTRATION** — Config-driven pipeline with per-paper checkpointing keyed on `paper:{doi_slug}`. Resumable: re-running a stage on a paper that already has output skips it unless `--force` is set. Manifest files record input hashes and config hashes for drift detection. `PipelineOrchestrator` in `src/orchestration/` with `run_all(force, stages)` and `run_paper(entry)` methods. Stages dispatch to per-paper runners (parsing, extraction, normalization, loading, QC, embedding) and batch/global stages (corpus ingestion, entity resolution, ML export). Checkpointing checks output file existence + manifest config hash equality. 45 unit tests.

## Design Decisions

### DQ-1: LLM client — LiteLLM
**Status**: decided
**Decision**: Use [LiteLLM](https://docs.litellm.ai/) instead of the OpenAI SDK directly.
**Rationale**: Provider-agnostic LLM calls. Model string format `{provider}/{model}` (e.g. `openai/gpt-4o`, `anthropic/claude-3-5-sonnet`) replaces a separate `provider` config field. LiteLLM reads provider API keys from environment variables automatically. Response format is OpenAI-compatible, so downstream parsing code is unchanged.
**Impact**: `pyproject.toml` depends on `litellm>=1.0` (which includes `openai` as a transitive dependency). Config uses model name as the sole routing key. No separate `provider` field.

## Open Questions

The following design decisions are intentionally deferred. Each is scoped to a specific downstream deliverable and does not block current-stage work.

### OQ-1: Metal role controlled vocabulary
**Status**: deferred to controlled-vocabularies YAML pass (SCHEMA_DEFINITION deliverable [1])
**Question**: Is the role-typed metal edge vocabulary exactly `{active, promoter, dopant}`, or does it extend to include additional roles (e.g., `structural`, `support-modifier`)?
**Impact**: Determines the enumerated edge labels emitted by GRAPH_LOADING (`HAS_ACTIVE_METAL`, `HAS_PROMOTER`, `HAS_DOPANT`, ...) [1]. Also constrains the `role` field in extraction prompts.
**Decide before**: EXTRACTION_PIPELINE prompt authoring; vocab YAML finalization.

### OQ-2: Provenance sidecarID versioning
**Status**: deferred; revisit if multi-version extraction retention becomes a requirement
**Question**: Should `extraction_version` participate in the `Provenance` node ID hash?
**Current behavior**: ProvenanceID is deterministic on `(parent_id)` alone per id_spec.md [2], meaning re-extraction of the same field on the same parent overwrites rather than accumulates.
**Impact**: If we later need to preserve prior extraction attempts (e.g., for cross-version diffing or extraction-model evaluation), the hash must include `extraction_version` and the1:1 relationship with parent becomes1:N.
**Decide before**: First `extraction_version` bump that produces materially different field values on already-loaded papers.

### OQ-3: Metal-level provenance is computed then discarded
**Status**: deferred; needs a full pass through the pipeline output before deciding
**Observation**: `src/extraction/parser.py:89` — `_parse_metal` builds a `ProvenancePointer` (`prov`) via `_make_provenance_pointer(...)`, but the function's return value, `MetalEdge(element=..., role=..., loading_wt_pct=...)`, never includes it. Every other `_parse_*` function (support, feed, prep_method, reactor, test_condition, experiment, characterization) attaches its `prov` to the returned model's `provenance_pointers` field; `_parse_metal` is the only one that computes it and throws it away. `MetalEdge` (schemas/entities/catalyst.py) has no `provenance_pointers` field to attach it to, so today per-metal supporting-text spans, `raw_value`, and `raw_unit` are silently lost after parsing — only the catalyst-level pointer (generic, no raw_value/raw_unit) survives.
**Findings from investigation (not yet acted on)**:
- `Provenance` sidecar nodes are strictly 1:1 with a parent **node** (`prov:{parent_id}`, id_spec.md), and `HAS_PROVENANCE` only connects "any fact-bearing node" → `Provenance` (schema_spec.md §`HAS_PROVENANCE`). `MetalEdge` is a relationship (`HAS_ACTIVE_METAL`, etc. between Catalyst and Element), not a node with its own ID — so a metal can never get its own `Provenance` sidecar under the current schema. Any metal-level pointer could only ever be folded into the **Catalyst's** aggregated `Provenance` node.
- `loader.py:_aggregate_provenance()` already merges a *list* of `ProvenancePointer`s for one parent into a single `Provenance` node, keyed by `field_name` (loader.py:601-610), JSON-encoding per-field `raw_value`/`raw_unit`/etc. into the node's `raw_value` when there's more than one pointer.
- Risk if metal pointers were ever added and merged this way: every metal's pointer is currently tagged the same generic `field_name="metals"` (parser.py). Since the aggregation dict is keyed by `field_name` (`field_data[p.field_name] = {...}`), two metals on the same catalyst would collide and overwrite — only the last metal's `raw_value`/`raw_unit` would survive. Any fix would need a distinguishing `field_name` per metal (e.g. including element/role).
- `src/normalization/normalize.py:_normalize_catalysts` (lines ~194-207) rebuilds `MetalEdge` per metal from scratch and would currently drop any per-metal provenance even if `MetalEdge` gained the field. The same loop also computes `provs` (line 196) and `range_check_str` (line 201) per metal without using either — pre-existing dead code adjacent to this issue, noted here for visibility, not fixed.
- Confirmed **no impact on catalyst identity**: `catalyst_id()` (schemas/ids.py) hashes manually-built dicts containing only `element`/`role`/`loading_wt_pct` — adding a field to `MetalEdge` would not change the composition hash.
- `_parse_metal` (parser.py:88) looks up its own `supporting_text` key on the metal's JSON object — it is never passed the catalyst's `supporting_text`. The per-metal schema currently in use (see `SAMPLE_PASS1_OUTPUT` test fixture) has no `supporting_text` key on metal objects, only on the catalyst. Since `_find_span_offset` returns `None` immediately when the search string is empty (before ever consulting `block_text`), metal-level spans are effectively always `None`/`"ambiguous"` today, regardless of whether the correct block was located.
**Decision**: When this is revisited, metal-level `supporting_text` should be its own fine-grained field (a distinct quote for that metal's value), not a reuse of the catalyst's `supporting_text`. Reusing the catalyst's span was considered and rejected — every metal would then point at the same span as its parent catalyst, silencing the "ambiguous" status without adding real per-metal traceability. This requires prompt-engineering changes (the currently-missing `prompts/pass1_paper_entities.md` must instruct the LLM to include a per-metal quote), not just a parser change, so implementation is deferred alongside the rest of OQ-3.
**Impact**: Currently a minor, silent data-loss (per-metal raw_value/raw_unit/span never reach any output — raw JSON, normalized JSON, or Neo4j). Deciding whether/how to fix requires understanding what downstream QC/review/export currently assumes about catalyst-level vs metal-level provenance granularity, which needs inspecting actual pipeline output first.
**Decide before**: Any work that depends on per-metal provenance (e.g., human review queue drill-down to a specific metal's loading value, or QC flagging a single metal's out-of-range loading back to its source span).

### OQ-4: Extraction confidence is a hardcoded constant, not a real signal
**Status**: deferred; same root blocker as OQ-3 (requires prompt authoring)
**Observation**: Every `_parse_*` function in `src/extraction/parser.py` (metal, catalyst, support, feed, prep_method, reactor, test_condition, experiment, characterization) passes `confidence=0.8` as a hardcoded literal into `_make_provenance_pointer`. The only place confidence ever changes is inside `_make_provenance_pointer` itself, which lowers it to `min(confidence, 0.3)` when `supporting_text` isn't found verbatim in the block. So confidence is effectively binary (span found vs. not found) — it reflects nothing about whether the LLM was actually certain about the fact itself.
**Impact**: `ValidationConfig.confidence_threshold = 0.5` (config.py) drives the VALIDATION_QC human review queue (per plan.md, review entries are populated where confidence is below threshold). Under the current scheme, that can only trigger on a failed span lookup — never on genuine LLM uncertainty about a correctly-quoted-but-wrong value.
**Decision**: Confidence should come from the LLM itself (a per-field self-reported score in its JSON output), not a hardcoded literal. This requires prompt-schema changes — the same blocker as OQ-3 (`prompts/` is currently empty) — not just a parser change.
**Decide before**: Any reliance on the confidence-threshold-driven review queue actually catching low-confidence extractions rather than just extraction-span mismatches.

### OQ-5: Composition-only catalyst identity can merge distinct catalysts (review articles)
**Status**: deferred; needs a decision on whether identity should incorporate more than composition
**Observation**: `catalyst_id()` (schemas/ids.py:134-157) hashes only `{metals: [(element, role, loading_wt_pct)], support_id}`. Two catalyst mentions with the same nominal composition get the same ID and become the same `Catalyst` node — even if they are actually two different physical catalysts (e.g., cited from two different original studies in a review article) with different particle size, dispersion, or prep method. This is by design (`schemas/entities/catalyst.py:1-4`: "Instance properties... do NOT enter the hash"), since `Catalyst` is a global-scope entity meant to be deduped across papers.
**Findings**:
- The LLM has no explicit instruction/mechanism to disambiguate same-composition-but-different-source catalysts during extraction — each mention is extracted independently from its own `supporting_text`/context; whether two mentions end up "the same" is decided entirely by whether their extracted loading/support values happen to match.
- `_remap_catalysts` (resolve.py:248-280) relabels a paper's catalyst to a canonical ID but does not merge property values across colliding catalysts from different papers.
- The loader's MERGE is unconditional: `MERGE (n:Catalyst {id: $id}) SET n += $props` (loading/cypher.py:74-77) — no `ON CREATE`/`ON MATCH` split. Whichever paper loads last for a given composition hash overwrites `particle_size_nm`, `bet_area_m2_per_g`, `dispersion`, `canonical_name`, etc. on the shared node — a silent, load-order-dependent overwrite of the very properties that were deliberately excluded from identity.
**Impact**: Distinct compositions (different loadings/supports) are correctly modeled as distinct nodes. Same-nominal-composition catalysts that are actually different physical samples (most likely in review articles citing many studies) are merged into one node, and their non-identity instance properties are subject to last-write-wins overwrite rather than being preserved per source.
**Decide before**: Any reliance on `particle_size_nm`/`bet_area_m2_per_g`/`dispersion` being trustworthy for a `Catalyst` node that could plausibly be reported by more than one paper — review articles are the most likely trigger.

### OQ-6: Consider removing particle_size_nm, bet_area_m2_per_g, dispersion from Catalyst
**Status**: deferred; proposal to consider, motivated by OQ-5
**Observation**: `Catalyst` (schemas/entities/catalyst.py:36-41) carries three "instance properties" — `particle_size_nm`, `bet_area_m2_per_g`, `dispersion` — explicitly documented as not identity-defining and excluded from `catalyst_id()`'s hash. Because `Catalyst` is a global-scope node deduped by composition across every paper (OQ-5), these fields are per-sample measurements sitting on a node that is shared across all papers reporting that same nominal composition.
**Why this is a problem in practice**: as found in OQ-5, the loader's unconditional `MERGE ... SET n += $props` (loading/cypher.py:74-77) means whichever paper loads last silently overwrites these three fields on the shared node — there is no accumulation and no per-paper attribution. A single scalar cannot faithfully represent a property that legitimately differs paper-to-paper (e.g., particle size measured by TEM in one study vs. XRD in another) for what the graph treats as "the same" catalyst.
**A paper-scoped home already exists**: `Characterization` (schemas/entities/characterization.py, `char:{doi_slug}:{technique_slug}:{seq}`) already carries near-equivalent fields — `crystallite_size_nm`, `bet_surface_area_m2_per_g`, `particle_size_nm`, `dispersion_pct` — and is paper-scoped, so it doesn't have the shared-node overwrite problem.
**Confirmed current dependents of `Catalyst.particle_size_nm`/`bet_area_m2_per_g`/`dispersion`** (would need updating if removed):
- `src/normalization/normalize.py:241,254-256` — `check_dispersion_range(cat.dispersion)`; carries all three into the normalized `Catalyst`.
- `src/resolution/resolve.py:273-275` — carries all three through ID remapping.
- `src/loading/loader.py:500-502` — writes all three as `Catalyst` node properties (separately from `char.particle_size_nm` at line 565, which is the `Characterization` node's own copy).
- `src/qc/checks.py:101` (`check_dispersion_ranges`, used via `src/qc/qc.py:122`) — reads `dispersion` off the `catalysts` list for QC range checks.
**Impact**: Removing these would eliminate the last-write-wins overwrite risk for these three fields entirely (since they would no longer live on the shared node), at the cost of updating every dependent listed above and deciding how/whether `Catalyst`-level QC dispersion checks move to `Characterization` instead.
**Decide before**: Any schema/version bump work — removing fields from `Catalyst` changes `schema_version` and requires a migration decision for already-loaded graphs.

### OQ-7: raw_value/raw_unit are only populated for metals, and even that path isn't fully faithful
**Status**: deferred; same root blocker as OQ-3/OQ-4 (needs prompt-schema + parser consistency work)
**Observation**: `ProvenancePointer.raw_value`/`raw_unit` (schemas/provenance.py:30-31) exist to preserve the value/unit exactly as reported in source text, independent of later unit conversion — per plan.md EXTRACTION_PIPELINE: "Capture raw value + raw unit as reported; conversion happens in normalization." Of the 8 `_make_provenance_pointer` call sites in `src/extraction/parser.py`, only `_parse_metal` (lines 95-96) supplies non-`None` values. Every other entity type (catalyst, support, feed, prep_method, reactor, test_condition, experiment, characterization) omits both arguments, so their provenance pointers always have `raw_value=None`/`raw_unit=None` — despite several of them (test_condition's temperature/pressure/space_velocity, experiment's conversion/selectivity/yield_pct, characterization's crystallite_size/bet_surface_area/dispersion_pct) having obvious reported-value-with-unit fields.
**Additional wrinkle**: even the one path that does populate it isn't fully faithful — `raw_value=str(raw.get("raw_value", loading))` (parser.py:95) falls back to the already-coerced/canonical `loading` float (not the true original string) whenever the LLM's metal JSON omits its own `"raw_value"` key. In that fallback case the field silently stops meaning "as reported" and just restates the parsed number.
**Impact**: `raw_value`/`raw_unit` are effectively dead/unpopulated for every entity type except metals, and even for metals they can silently degrade to a non-raw value. Any downstream consumer (QC, human review, export) expecting these fields to hold the original reported quantity for audit or unit-conversion review would find them empty or inaccurate for most entity types.
**Decide before**: Any work that relies on `raw_value`/`raw_unit` for audit trails, unit-conversion review, or debugging normalization — currently only partially trustworthy for metals, and unpopulated everywhere else.