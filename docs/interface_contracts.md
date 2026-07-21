## Interface Contracts (v0.1.0)

### Handoff Artifact Convention

Every workstream:
- Reads from one directory, writes to another (no in-place mutation)
- Emits one primary artifact per paper, named `{doi_slug}.{stage}.{ext}`
- Primary artifact conforms to a named Pydantic v2 model in `schemas/`
- Emits a paired manifest `{doi_slug}.{stage}.manifest.json` recording input hashes, config hash, version stamps, wall time, entity/row counts
- Never partially writes on failure: emits `.error.json` sibling and no primary output

### File Format Convention

- **JSONL**: streams of independent records (`ParsedBlock`, `resolution_log`, `review_queue`, `papers.jsonl`)
- **JSON**: single-object-per-paper aggregates (`RawExtraction`, `NormalizedGraph`, `ResolvedGraph`, `LoadReceipt`, `QCReport`, all manifests)

### Stage-by-Stage Contract

| Stage | Reads | Writes | Payload Model | Format |
|---|---|---|---|---|
| CORPUS_INGESTION | `data/raw/{doi}.md`, `data/raw/{doi}.metadata.json` | `data/registry/papers.jsonl` | `PaperRegistryEntry` (one per line) | JSONL |
| DOCUMENT_PARSING | `data/raw/{doi}.md` | `data/parsed/{doi_slug}.parsed.jsonl` | `ParsedBlock` (one per line) | JSONL |
| EXTRACTION_PIPELINE | `data/parsed/{doi_slug}.parsed.jsonl` | `data/extracted/{doi_slug}.raw.json` | `RawExtraction` | JSON |
| NORMALIZATION_LAYER | `data/extracted/{doi_slug}.raw.json` | `data/normalized/{doi_slug}.normalized.json` | `NormalizedGraph` | JSON |
| ENTITY_RESOLUTION | all `.normalized.json` + current graph state | `data/resolved/{doi_slug}.resolved.json` + append to `data/registry/resolution_log.jsonl` | `ResolvedGraph` + `ResolutionLogEntry` | JSON + JSONL |
| GRAPH_LOADING | `data/resolved/{doi_slug}.resolved.json` | Neo4j + `data/loaded/{doi_slug}.load_receipt.json` | `LoadReceipt` | JSON |
| VALIDATION_QC | Neo4j + `LoadReceipt` | `data/qc/{doi_slug}.qc.json` + append to `data/registry/review_queue.jsonl` | `QCReport` + `ReviewQueueEntry` | JSON + JSONL |

### Payload Model Sketches

**`ParsedBlock`** (DOCUMENT_PARSING output, one per line)
```
block_id: str       # "{paper_id}:block:{seq}"
paper_id: str
section: Literal["abstract","experimental","results","table","figure_caption","other"]
byte_start: int
byte_end: int
text: str
seq: int            # ascending by (byte_start, byte_end)
table_structure: Optional[TableGrid]   # only when section="table"
schema_version: str
```

**`RawExtraction`** (EXTRACTION_PIPELINE output, one JSON per paper)
```
paper_id: str
extraction_version: str
schema_version: str
entities: {
  catalysts: [RawCatalyst],
  supports: [RawSupport],
  feeds: [RawFeed],
  prep_methods: [RawPrep],
  reactors: [RawReactor],
  test_conditions: [RawTestCondition],
  experiments: [RawExperiment],
  characterizations: [RawCharacterization],
}
```
Entity IDs and canonical value fields are left null — ID assignment is the sole responsibility of NORMALIZATION_LAYER. Each entity carries inline `provenance_pointers: [ProvenancePointer]` per fact, keeping fact and source locality-of-reference.

**`NormalizedGraph`** (NORMALIZATION_LAYER output, one JSON per paper)
Same structure as `RawExtraction`, but entities are now the normalized types (`Catalyst`, `Support`, `FeedComposition`, `PreparationMethod`, `Reactor`, `TestCondition`, `Experiment`, `Characterization`), with:
- Deterministic IDs assigned per ID Specification
- Canonical values + `conversion_note` on every quantity
- Range-check flags attached to inline provenance where violations occurred
- `canonicalization_version` stamped on every entity

**`ResolvedGraph`** (ENTITY_RESOLUTION output, one JSON per paper)
Same entity types as `NormalizedGraph`, with:
- Global-scoped entity IDs remapped to canonical IDs where dedup fired
- `resolution_decisions: [{original_id, canonical_id, method, confidence}]` block appended

**`LoadReceipt`** (GRAPH_LOADING output, one JSON per paper)
```
paper_id: str
doi_slug: str
nodes_created: int
nodes_updated: int
edges_created: int
edges_updated: int
version_stamps: {schema_version, canonicalization_version, extraction_version}
wall_time_s: Optional[float]
```

**`QCReport`** (VALIDATION_QC output, one JSON per paper)
```
paper_id: str
doi_slug: str
range_checks: [CheckResult]
coherence_checks: [CheckResult]
completeness_checks: [CheckResult]
passed: bool
wall_time_s: Optional[float]
```

**`ResolutionLogEntry`** (ENTITY_RESOLUTION append to `data/registry/resolution_log.jsonl`)
```
paper_id: str
original_id: str
canonical_id: str
method: str          # "exact", "fuzzy", "manual"
confidence: float
timestamp: str       # ISO-8601
```

### Provenance Lifecycle

- **In flight** (EXTRACTION → NORMALIZATION → RESOLUTION): provenance travels inline on each entity as `provenance_pointers: list[ProvenancePointer]`, keeping fact and source locality-of-reference
- **At rest** (post-GRAPH_LOADING): materialized as `Provenance` sidecar nodes linked via `HAS_PROVENANCE` edges per the schema
- Transformation happens at load time in GRAPH_LOADING

### Cross-Cutting Requirements (every stage)

- **Version stamps**: every emitted entity carries `schema_version`, `canonicalization_version` (post-normalization), `extraction_version` (post-extraction)
- **Determinism**: given identical inputs and config, stages produce byte-identical outputs modulo manifest timestamps
- **Idempotency**: re-running a stage on the same inputs overwrites outputs with byte-identical content
- **Manifests**: every primary output paired with a `.manifest.json` sibling

### Config Hash Definition

The `config_hash` recorded in every manifest is SHA-256 (first 12 hex chars) over a JSON-serialized (sorted keys) dict of these fields only:

**Included (semantic, affects output bytes):**
- `model_name` (LiteLLM format: `{provider}/{model}`, e.g. `openai/gpt-4o` — provider encoded in string, no separate provider field)
- `model_version` (if known; otherwise model name alone suffices)
- `prompt_template_hash`
- `temperature`, `top_p`, `max_tokens`
- `schema_version`
- `canonicalization_version`
- `extraction_version`
- `controlled_vocab_hash` (SHA-256 of the vocabulary YAML files: units, elements, prep methods, supports)

**Excluded (operational, no output effect):**
- Log level, log format
- Worker/concurrency counts
- Retry counts, timeout values
- Output paths, cache paths
- API keys, credentials
- Progress bar / TUI settings

Rule for adding new config fields: if changing this field produces different output bytes, add it to the allowlist; otherwise leave it excluded.