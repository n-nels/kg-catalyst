# Phase 1: Foundation — Implementation Checklist

## Status: Complete
## Last updated: 2026-07-13

### 1.1 Project scaffold
- [x] Create directories per tree_diagram.md
- [x] Update pyproject.toml with deps (pydantic, pyyaml, openai, neo4j)
- [x] Add __init__.py files

### 1.2 schemas/versions.py
- [x] SCHEMA_VERSION constant
- [x] CANONICALIZATION_VERSION constant
- [x] EXTRACTION_VERSION constant

### 1.3 schemas/ids.py
- [x] DOI slug helper (`_doi_slug`)
- [x] Free-text slug helper (`_text_slug`)
- [x] SHA-256 hash helper (`_hash12`, `_hash8`)
- [x] Numeric rounding (`_round_loading`, `_round_temp`, `_round_pressure`)
- [x] paper_id, author_id, element_id, support_id
- [x] feed_id (composite hash — sorted components, mol_pct 2dp)
- [x] prep_id (method_slug + param_hash8)
- [x] catalyst_id (metals sorted by role+element, support_id)
- [x] reactor_id, testcond_id, experiment_id, char_id
- [x] prov_id (1:1 with parent)

### 1.4 schemas/provenance.py
- [x] ProvenancePointer model (inline, in-flight)
- [x] Provenance model (sidecar node)

### 1.5 schemas/parsed.py
- [x] TableGrid model (optional)
- [x] ParsedBlock model (section, byte offsets, text)

### 1.6 schemas/entities/
- [x] Paper
- [x] Author
- [x] Element
- [x] Support
- [x] FeedComposition
- [x] PreparationMethod
- [x] Catalyst
- [x] Reactor
- [x] TestCondition
- [x] Experiment
- [x] Characterization

### 1.7 schemas/graphs.py
- [x] RawExtraction
- [x] NormalizedGraph
- [x] ResolvedGraph

### 1.8 schemas/registry.py
- [x] PaperRegistryEntry

### 1.9 schemas/manifests.py
- [x] Manifest model
- [x] config_hash() function

### 1.10 schemas/review.py
- [x] ReviewQueueEntry

### 1.11 vocab/*.yaml
- [x] elements.yaml (periodic table, atomic numbers)
- [x] units.yaml (input unit → canonical mapping per quantity family)
- [x] supports.yaml + family classification
- [x] prep_methods.yaml
- [x] atmospheres.yaml
- [x] precursors.yaml
- [x] metal_roles.yaml (active, promoter, dopant — OQ-1)
- [x] characterization_techniques.yaml
- [x] sections.yaml

### 1.12 cypher/
- [x] constraints.cypher (uniqueness per label)
- [x] indexes.cypher (composite + full-text)

### 1.13 configs/default.yaml
- [x] Pipeline config skeleton (model, paths, versions)

### 1.14 tests/unit/
- [x] ID generation determinism tests (38 passing)
- [x] Hash function tests (catalyst, feed, prep)
- [x] Slug normalization tests
