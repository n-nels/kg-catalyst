# Session Notes — 2026-07-29

## Where We Left Off

All **12 stages complete**. 532 tests passing (487 prior + 45 orchestration). Next step: production pipeline runs.

## What Was Done This Session

- Built `src/orchestration/` — `PipelineOrchestrator` (9-stage dispatch via `run_all`/`run_paper`), `OrchestratorConfig` Pydantic model wrapping YAML config with deterministic SHA-256 `config_hash()`, checkpointing (skip stage if output + manifest hash match), manifest/error writing, lazy Neo4j driver. Added `main.py` CLI (`--config`, `--stages`, `--force`, `--verbose`, `list-stages`). 45 tests in `tests/unit/test_orchestration.py`.

- Built `src/retrieval/` — dual-path retrieval: structured (vector search on Paper + TestCondition indexes → Cypher traversal to Experiments) and narrative (ParsedBlock chunks). Heuristic query router (quantitative/catalyst/domain patterns), `RetrievalEngine` with injectable `embed_fn`. 50 tests in `tests/unit/test_retrieval.py`.

## Design Decisions

- **Checkpoint = output file + manifest config_hash** — A stage is skipped if its output file exists AND the manifest next to it records a config_hash matching the current pipeline config. If either the output is missing or the config has drifted (different model, different vocab, different extraction version), the stage re-runs.

- **Two-pass per-paper processing** — The pipeline runs per-paper stages in two loops: (1) parsing → extraction → normalization, then (2) loading → QC → embedding. Entity resolution sits between them as a batch stage that reads all normalized outputs. This allows cross-paper dedup before loading.

- **Orchestrator writes manifests** — Rather than modifying every stage module to write manifests, the orchestrator does it centrally via `_write_manifest_for()`. The extraction stage is the exception — it already writes its own detailed manifest (with LLM usage stats).

- **Stages that write to Neo4j cache receipts to disk** — Loading, QC, and embedding stages connect to Neo4j but also write their receipt/report to disk as JSON. This enables checkpointing (the receipt file is the check marker) and provides a local audit trail.

- **Lazy Neo4j driver** — The driver is only created when a Neo4j-dependent stage runs. Tests that never touch Neo4j don't need one running.

- **Dual-index structured search** — `search_structured` queries both Paper and TestCondition vector indexes and deduplicates results by `experiment_id`, catching matches from paper-level or condition-level semantics.

- **Metal descriptions built in Python** — Built in `_build_metals_description()` instead of `apoc.text.join` in Cypher to avoid the APOC plugin dependency.

- **Word-boundary matching for short keywords** — The router separates short element symbols (≤3 chars, e.g., "Pt", "Ni") into word-boundary regex while keeping longer phrases as substring checks, preventing false positives like "ni" in "mechanism".

- **Router is heuristic-only for now** — No LLM-based classifier. Can be extended or replaced via a custom `route_fn`.

- **No `api/` module yet** — Retrieval lives in `src/retrieval/` following the same convention as `src/embeddings/`. Public API exported through `src/retrieval/__init__.py`.

## Relevant File Paths

```
src/orchestration/__init__.py   — Public API exports
src/orchestration/config.py     — OrchestratorConfig model + YAML loader
src/orchestration/pipeline.py   — PipelineOrchestrator with stage dispatch + checkpointing
main.py                          — CLI entry point (--config, --stages, --force)
src/retrieval/__init__.py       — Public API (RetrievalEngine, models, route)
src/retrieval/models.py         — Pydantic result models (StructuredResult, NarrativeResult, SearchResponse)
src/retrieval/cypher.py         — Cypher queries for vector search + graph traversal
src/retrieval/router.py         — Heuristic query router
src/retrieval/engine.py         — RetrievalEngine orchestrator
tests/unit/test_orchestration.py — 45 tests
tests/unit/test_retrieval.py    — 50 tests
```

## Next: Production pipeline runs

The pipeline is fully implemented. To run:
```
python main.py                           # full pipeline
python main.py --stages DOCUMENT_PARSING,EXTRACTION_PIPELINE  # subset
python main.py --force                   # re-run everything
python main.py --verbose                 # debug logging
```

Note: the orchestration files (`src/orchestration/`, `main.py`, `tests/unit/test_orchestration.py`) are not yet committed.
