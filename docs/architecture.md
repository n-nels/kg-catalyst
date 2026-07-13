# System Architecture — Three-Graph Reasoning Substrate

Companion to `plan.md`. Defines the boundary between this package and its downstream consumers. Consult before adding any code that reaches outside the KG's own concerns (reactor state, campaign decisions, agent reasoning).

## Vision

The knowledge graph built by this package is one of three graphs that together form the substrate for agent-driven catalyst discovery:

```
┌─────────────────┐    ┌─────────────────┐    ┌─────────────────┐
│  Knowledge Graph││  Data Graph     │    │ Decision Graph│
│  (this package) │    ││    │                 │
││    │ │    │                 │
│Literature-    │    │Reactor│    │  Hypotheses,    │
│  derived facts  │    │telemetry,     ││  campaigns,     │
│  with provenance│    │  in-house│    │  agent context│
│ │    │  synthesis      │    │ │
│Semi-static,   │    │ │    │Live, evolves│
│  batch-built│    │Streaming,     │    │with reasoning │
│ │    │  high-write│    │                 │
└────────┬────────┘    └────────┬────────┘    └────────┬────────┘
         ││                      │
         └──────────────────────┼──────────────────────┘
                                │┌───────────▼───────────┐    │ Reasoning Agent│
                    │ (in Decision package) │
                    ││
                    │ "What's the next best │
                    │  catalyst to test?"   │
                    └───────────────────────┘
```

The KG is the **literature substrate**. It never knows about reactors. It never knows about decisions. It publishes typed, provenance-rich facts and lets consumers reason over them.

## Package Boundaries

| Package | Owns | Imports | Neo4j Scope |
|---|---|---|---|
| `kg-h2scr` (this) | Literature nodes: Paper, Author, KG-Catalyst, Element, Support, FeedComposition, PreparationMethod, Experiment, TestCondition, Reactor, Characterization, Provenance [1] | (none) | Literature subgraph |
| `data-h2scr` | Reactor-Catalyst (synthesis batches), Run, Sample, InstrumentReading | `kg-h2scr` (composition-hash function only) | Reactor subgraph |
| `orchestrator-h2scr` | Hypothesis, Campaign, DecisionNode,ContextSnapshot; hosts the reasoning agent | `kg-h2scr` SDK, `data-h2scr` SDK | Decisions subgraph |

**Import direction is strictly downstream.** KG imports nothing. Data imports KG (for hash utilities). Orchestrator imports both. No cycles, no reverse dependencies.

## Neo4j Deployment

**One instance, three logical subgraphs.** Separation is by Neo4j label namespace (or named database if using Neo4j 4+ multi-DB):

- Literature nodes carry `:Literature` secondary label alongside their primary label (`:Catalyst:Literature`)
- Reactor nodes carry `:Reactor` secondary label (`:Catalyst:Reactor`)
- Decision nodes carry `:Decision` secondary label

Cross-graph queries are Cypher-native — no federation, no network hop. Package boundaries live in Python code, not in Neo4j.

## Cross-Graph Identity: Composition Hash

The core integration primitive is the **composition hash** — a stable identifier for "what material is this?" regardless of provenance.

Per `id_spec.md`, `Catalyst.id = catalyst:{hash12}` is computed from `{metals, support_id}` [2]. This project extracts the hash portion and publishes it as a **first-class node property**, not just an embedded substring of the ID:

```
(:Catalyst:Literature {
  id: "catalyst:5e8a1c3b7f2d",
  composition_hash: "5e8a1c3b7f2d",← queryable, indexed
  ...
})

(:Catalyst:Reactor {
  id: "catalyst:rx:batch_2024_11_15_A",
  composition_hash: "5e8a1c3b7f2d",← same value, different node
  batch_id: "2024_11_15_A",
  ...
})
```

Cross-graph joins become simple Cypher:

```cypher
MATCH (lit:Catalyst:Literature)-[:REPORTED_IN]-(:Paper),(rx:Catalyst:Reactor {batch_id: $batch})
WHERE lit.composition_hash = rx.composition_hash
RETURN lit, rx
```

**Two catalysts with the same nominal composition (e.g., "0.1 wt% Pt/Al₂O₃") share a composition_hash regardless of where they came from.** This is the seam the orchestrator's agent reasons over.

Same pattern applies to `feed_hash` and `prep_hash` — extract from the ID, expose as queryable property, index it.

## Public API Surface

External consumers of this package **never touch Cypher directly**. They import from a typed SDK:

```
kg_h2scr/
├── api/← public surface (external consumers use this)
│   ├── __init__.py
│├── retrieval.py← search_structured(), search_narrative(), search()
│├── catalysts.py← get_catalyst, search_catalysts_by_composition
│├── experiments.py← search_experiments, get_experiment_provenance
│   ├── papers.py← get_paper, search_papers
│├── hashes.py           ← composition_hash(), feed_hash(), prep_hash()
│   └── types.py            ← re-exports Pydantic models as public types
└── src/← internal implementation
    └── ...← pipeline, loading, extraction, etc.
```

**Rules:**
- `api/` returns Pydantic v2 models [3], never raw Neo4j records
- `api/` accepts only typed inputs, never raw Cypher strings
- `src/` is not importable from outside the package (enforced by `__init__.py` convention)
- Hash functions in `api/hashes.py` are the **only** utilities `data-h2scr` imports — they need to be pure, stateless, dependency-free

## Consequences for the Current Build

Three implications for the 2–3 paper prototype phase:

**1. Expose `composition_hash` as a Catalyst property, indexed.**
Not just embedded in the `id` string. Add to Pydantic `NormalizedCatalyst` model, add to Cypher `CREATE INDEX` on `Catalyst(composition_hash)`. Same for `feed_hash` on FeedComposition and `prep_hash` on PreparationMethod.

**2. Apply `:Literature` secondary label at GRAPH_LOADING.**
Every node this pipeline creates gets `:Literature` alongside its primary label. Cost: one line in each MERGE template. Benefit: future-proofs cross-graph coexistence in one Neo4j instance.

**3. Define the `api/` module skeleton now, even unimplemented.**
Write the function signatures and docstrings. Leave bodies as `raise NotImplementedError`. This forces the "what does the outside world need?" question before pipeline internals harden. The signatures become the contract the orchestrator eventually codes against.

## Non-Goals

The following are **explicitly outside this package's scope**:

- Reactor telemetryingestion or storage
- In-house synthesis batch tracking
- Live experimental campaign state
- Hypothesis representation or decision logging
- Agent reasoning, planning, or LLM orchestration for decisions
- Any write path from external consumers into KG nodes (KG is read-only from outside; only its own pipeline writes)
- Reconciliation between literature-Catalyst and reactor-Catalyst beyond publishing `composition_hash`

If a feature request touches any of these, it belongs in `data-h2scr` or `orchestrator-h2scr`, not here.

## Deserves More Thought

- **Multi-DB vs. label namespacing for Neo4j.** Named databases give harder isolation but require Enterprise; labels are Community-friendly. Decide before first cross-graph query gets written.
- **Composition-hash stability across `canonicalization_version` bumps.** If canonicalization changes (e.g., rounding rules), the hash changes, and cross-graph joins break silently for previously-linked pairs. Migration policy needs to address this — probably by retaining prior hashes on nodes as `composition_hash_history`.
- **Read isolation model.** Should orchestrator queries see only nodes at a specific `schema_version` / `canonicalization_version` [1] to avoid mixing across incompatible extraction batches? Filter-in-SDK or filter-in-Cypher?
- **Whether `data-h2scr` needs its own copy of the Pydantic type modules** for Catalyst-shaped things, or imports them from `kg-h2scr`. Trade-off between coupling and duplication.