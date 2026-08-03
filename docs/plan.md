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