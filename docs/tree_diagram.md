# Repository Layout — H₂-SCR Knowledge Graph

Companion to `plan.md`. Directory tree with purpose annotations. Paths referenced in `interface_contracts.md` are marked with →.

```
h2scr-kg/
├── plan.md# north-star orientation
├── id_spec.md# nodeID formats
├── interface_contracts.md# inter-stage handoff shapes
├── schema_spec.md# node/edge/unit inventory
├── tree_diagram.md# this file
├── CHANGELOG.md# version bumps, all three stamps
│
├── schemas/# Pydantic v2 models
│   ├── __init__.py
│├── versions.py# schema/canon/extraction version constants
│   ├── ids.py# deterministic ID functions
│   ├── provenance.py
│├── parsed.py# ParsedBlock, TableGrid
│   ├── entities/# one module per node type
│├── graphs.py      # RawExtraction, NormalizedGraph, ResolvedGraph
│   ├── registry.py# PaperRegistryEntry
│   ├── manifests.py# Manifest, LoadReceipt, QCReport
│   └── review.py# ResolutionLogEntry, ReviewQueueEntry
│
├── vocab/             # controlled vocabularies (YAML)
│   ├── units.yaml
│   ├── elements.yaml
│   ├── supports.yaml
│   ├── prep_methods.yaml
│├── atmospheres.yaml
│├── precursors.yaml
│   ├── metal_roles.yaml
│   ├── characterization_techniques.yaml
│   └── sections.yaml
│
├── cypher/                            # Neo4j-side artifacts
│   ├── constraints.cypher# per-label uniqueness on id
│   ├── indexes.cypher# vector indexes + property indexes
│   └── load_templates/# parameterized MERGE templates per node type
│
├── migrations/                        # version-scoped migrations
│   ├── 0.1.0__initial/
│   │   ├── forward.cypher
│   │├── rollback.cypher
│   │   └── README.md
│   └── .../
│
├── prompts/# LLM extraction prompts
│   ├── pass1_paper_entities.md
│   ├── pass2_results_tables.md
│└── prompt_template_hashes.json# feeds config_hash
│
├── configs/# pipeline configs
│   ├── default.yaml
│   ├── models.yaml# model_name, model_version, sampling params
│   └── paths.yaml# I/O directories
│
├── src/# workstream implementations
│   ├── ingestion/
│├── parsing/
│   ├── extraction/
│   ├── normalization/
│   ├── resolution/
│├── loading/
│├── validation/
│   ├── embedding/
│├── retrieval/
│   ├── export/
│   └── orchestration/
│
├── scripts/                           # one-shotops
│   ├── seed_element_vocab.py
│   ├── dump_neo4j.sh# pre-migration
│   ├── replay_paper.py                # targeted reprocessing
│   └── rebuild_review_queue.py
│
├── tests/
│   ├── unit/
│   ├── contract/# payload model round-trips
│├── integration/                   # end-to-end per fixture paper
│   └── fixtures/
│└── papers/# small set of gold-standard papers
│
├── data/                              # → interface_contracts.md
│   ├── raw/# → CORPUS_INGESTION input
│   │├── {doi}.md
│   │   └── {doi}.metadata.json
│   ├── parsed/# → DOCUMENT_PARSING output
│   │   └── {doi_slug}.parsed.jsonl
│├── extracted/     # → EXTRACTION_PIPELINE output
│   │├── {doi_slug}.raw.json
│   │   └── {doi_slug}.raw.manifest.json
│├── normalized/    # → NORMALIZATION_LAYER output
│   │├── {doi_slug}.normalized.json
│   │   └── {doi_slug}.normalized.manifest.json
│   ├── resolved/# →ENTITY_RESOLUTION output
││   ├── {doi_slug}.resolved.json
│   │   └── {doi_slug}.resolved.manifest.json
│   ├── loaded/# → GRAPH_LOADING output
│   │├── {doi_slug}.load_receipt.json
│   │   └── {doi_slug}.load_receipt.manifest.json
│   ├── qc/            # → VALIDATION_QC output
││   ├── {doi_slug}.qc.json
│   │   └── {doi_slug}.qc.manifest.json
│   └── registry/# append-only global logs
│       ├── papers.jsonl
│       ├── resolution_log.jsonl
│       └── review_queue.jsonl
│
└── docs/                              # extended notes,ADRs, diagrams├── adr/# architecture decision records
    └── arrows/# arrows.app diagram exports
```

## Directory Conventions

- **Every workstream reads from one `data/` subdir, writes to another.** No in-place mutation.
- **Manifests are siblings**, never nested — `{doi_slug}.{stage}.manifest.json` next to the primary output.
- **`registry/` holds append-only cross-paper logs** — never rewritten, only appended.
- **`migrations/` directories are immutable once merged** — new changes get a new versioned subdir.
- **`vocab/` files feed `controlled_vocab_hash`** — any edit is a `canonicalization_version` bump candidate.

##⚠️ Deserves more thought

- Where do embedding artifacts live? Neo4j vector index is authoritative, but do we need a `data/embeddings/` cache for reproducibility of embedding runs?
-ML export outputs — `data/exports/{version}/features.parquet`? Not yet in tree.
- Prompt versioning — currently a flat `prompts/` dir. If prompts diverge per model or per extraction pass version, this needs sub-structure.
