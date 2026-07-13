# Schema Specification — H₂-SCR Knowledge Graph

Companion to `plan.md`. Consult before writing any code that constructs a node, edge, or property. For deterministicID formats, see `id_spec.md`. For inter-stage handoff shapes, see `interface_contracts.md`.

## Scope

This doc enumerates:
1. **Nodes** — the 12-node inventory with key properties
2. **Edges** — relationship types with edge properties
3. **Canonical units** — the enforced unit per quantity family
4. **Controlled vocabulary families** — what vocabs exist (values live in YAML)
5. **Version stamps** — lifecycle and bump rules

Deliberately excluded: exhaustive property lists, validation-range bounds, vocab values. Those live in Pydantic models and vocab YAML.

---

##1. Node Inventory

| Node | Scope | Identity source | Key properties (non-exhaustive) |
|---|---|---|---|
| `Paper` | global | DOI | `title`, `abstract`, `year`, `doi`, `corpus_id`, `is_open_access` |
| `Author` | global | S2 authorId | `name`, `semantic_scholar_id` |
| `Element` | global | atomic symbol | `symbol`, `name`, `atomic_number` |
| `Support` | global | canonical name | `canonical_name`, `family` (oxide/carbon/zeolite/…) |
| `FeedComposition` | global | component hash | `components: [{species, mol_pct}]` |
| `PreparationMethod` | global | method + identity params | `method_family`, `calcination_temp_C`, `calcination_atmosphere`, `precursor`, + descriptive params (stirring rate, drying time, ramp rate, pH) |
| `Catalyst` | global | metals + support hash | `canonical_name`, characterization properties (particle_size_nm, bet_area_m2_per_g, dispersion) |
| `Reactor` | paper-scoped | seq | `type` (fixed-bed/fluidized/…), `bed_geometry`, `dimensions` |
| `TestCondition` | paper-scoped | seq | `temperature_C`, `pressure_bar`, `space_velocity`, `space_velocity_type` (`GHSV`\|`WHSV`\|`space_time`), links to Feed + Reactor |
| `Experiment` | paper-scoped | (testcond_seq, seq) | `temperature_C`, `conversion_pct`, `selectivity_pct`, `yield_pct`, `time_on_stream_h` |
| `Characterization` | paper-scoped | technique + seq | `technique` (XRD/BET/TEM/XPS/…), `key_finding`, technique-specific fields |
| `Provenance` | paper-scoped | 1:1 with parent | `source_location`, `confidence`, `status`, `raw_value`, `raw_unit`, `conversion_note`, `range_check` |
| `ParsedBlock` | paper-scoped | `{paper_id}:block:{seq}` | `section`, `byte_start`, `byte_end`, `text`, `table_structure` (optional) |

**⚠️ Deserves more thought**:
- `Catalyst` characterization properties — are these copied onto the node or only reached via `HAS_CHARACTERIZATION`? Duplication risk vs. queryergonomics.
- `Experiment` vs `TestCondition` boundary — some papers report T as varying within one "condition"; is T on Experiment, TestCondition, or both?
- `PreparationMethod` descriptive params — schema-free `dict` vs. enumerated columns?

---

## 2. Edge Inventory

| Edge | From → To | Edge properties | Cardinality |
|---|---|---|---|
| `AUTHORED_BY` | Paper → Author | `position` (int) | N:M |
| `REPORTED_IN` | Experiment → Paper | — | N:1 |
| `USES_CATALYST` | Experiment → Catalyst | — | N:1 |
| `MEASURED_UNDER` | Experiment → TestCondition | — | N:1|
| `TESTED_IN` | TestCondition → Reactor | — | N:1 |
| `HAS_FEED` | TestCondition → FeedComposition | — | N:1 |
| `HAS_ACTIVE_METAL` | Catalyst → Element | `loading_wt_pct` | N:M |
| `HAS_PROMOTER` | Catalyst → Element | `loading_wt_pct` | N:M |
| `HAS_DOPANT` | Catalyst → Element | `loading_wt_pct` | N:M |
| `SUPPORTED_ON` | Catalyst → Support | — | N:1 |
| `PREPARED_BY` | Catalyst → PreparationMethod | — | N:M |
| `HAS_CHARACTERIZATION` | Catalyst → Characterization | — | N:M |
| `HAS_PROVENANCE` | any fact-bearing node → Provenance | `field_name` (optional) | 1:1 (per parent per spec) |
| `HAS_BLOCK` | Paper → ParsedBlock | `seq` (int) |1:N |

**⚠️ Deserves more thought**:
- `HAS_PROVENANCE` cardinality — id_spec.md declares1:1 (`prov:{parent_id}`), meaning one Provenance node per parent aggregates all field-level metadata. If weever need per-field Provenance nodes, the ID format and cardinality both change. Related to deferred OQ-2.
- `PREPARED_BY` as N:M — same catalyst material via multiple synthesis routes (perruling #1) implies multiple `PREPARED_BY` edges. Confirm this is intended, not accidental.
- Is there a direct `Paper → Catalyst` edge, or is that always reached via `Experiment → REPORTED_IN → Paper` + `Experiment → USES_CATALYST → Catalyst`? Query ergonomics call.

---

## 3. Canonical Units

Every quantity stored on a primary node is in its canonical unit. Normalization converts from raw → canonical and logs `conversion_note` to Provenance.

| Quantity family | Canonical unit | Notes |
|---|---|---|
| Temperature | °C | Rounded to nearest integer for ID hashing |
| Pressure | bar | 2 sig figs for ID hashing |
| Space velocity (GHSV) | h⁻¹ | Volumetric, STP basis |
| Space velocity (WHSV) | h⁻¹ | Mass basis (g feed / g cat / h) |
| Space time | s | Inverse of space velocity family |
| Mass loading | wt% | 2 decimal places forID hashing |
| Feed composition | mol% | Components sum≈ 100% |
| Volumetric flow | mL/min | STP basis |
| Time on stream | h | |
| Conversion / Selectivity / Yield | % | Bounded [0, 100] |
| Surface area | m²/g | BET convention |
| Particle size | nm | |

**⚠️ Deserves more thought**:
- STP basis for volumetric quantities — which STP? (0°C/1 atm vs. 25°C/1 bar). Papers vary; canonicalization needs to pick one and stick.
- Selectivity basis (C-mol% vs mol% vs mass%) — extraction needs to capture the basis, normalization needs to convert.
- WHSV mass basis definition (feed mass vs. specific reactant mass) — spot-check papers to lock convention.

---

## 4. Controlled Vocabulary Families

Values live in `vocab/*.yaml`. Families:

- **units** — accepted input units + canonical mapping per quantity family
- **elements** — periodic-table symbols (canonical `Element` seed)
- **supports** — canonical support names + family classification
- **prep_methods** — canonical method family names
- **atmospheres** — calcination/reduction atmospheres (`air`, `n2`, `h2`, `ar`, `vacuum`, …)
- **precursors** — canonical precursor slugs (`h2ptcl6`, `pd_no3_2`, …)
- **metal_roles** — role labels (deferred OQ-1: at minimum `{active, promoter, dopant}`)
- **characterization_techniques** — canonical technique names (`xrd`, `bet`, `tem`, `xps`, …)
- **space_velocity_types** — `{GHSV, WHSV, space_time}`
- **sections** — parsing section labels (`abstract`, `experimental`, `results`, `table`, `figure_caption`, `other`)

Each vocab file contributes to `controlled_vocab_hash` in the config hash (per interface_contracts.md).

---

## 5. Version Stamps

Every node carries three version stamps, written at MERGE time by GRAPH_LOADING:

| Stamp | Bumps when | Migration required |
|---|---|---|
| `schema_version` | Node/edge inventory changes; property added/removed/renamed; cardinality changes | Yes if non-additive |
| `canonicalization_version` | Unit conversions,ID hash inputs, rounding rules, or canonical slug rules change | Yes — invalidates existing hashes |
| `extraction_version` | Prompt template, LLM model, or extraction schema changes | No — new extractions coexist with old |

**Bump discipline**:
- Every bump paired with a `CHANGELOG.md` entry
- Non-additive changes require a forward/rollback Cypher script under `migrations/`
- Pre-migration Neo4j dump required, enforced by CI
- Version-integrity check in VALIDATION_QC: no orphan versions, all nodes stamped

**⚠️ Deserves more thought**:
- Coexistence policy for multiple `extraction_version` values in the same graph — do we keep all, retain latest per paper, or version-scope by node? Related to deferred OQ-2(Provenance cardinality).
- Semver interpretation — is `0.1.0→ 0.2.0` additive-only, or is major-version-zero exempt from that discipline?