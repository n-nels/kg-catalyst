# Session Notes — 2026-07-20

## Where We Left Off

Completed **EXTRACTION_PIPELINE** (stage 4 of 12) and migrated from `openai` SDK to **LiteLLM**. All 133 tests passing. **Uncommitted changes** exist (see below). Next stage is **NORMALIZATION_LAYER** (stage 5).

## What Was Done This Session

- Built the full extraction pipeline: `src/extraction/` (extract.py, parser.py, prompts.py, llm_client.py)
- Built document parsing: `src/parsing/document.py`
- Authored prompt templates: `prompts/pass1_paper_entities.md`, `prompts/pass2_results_tables.md`
- Wrote 41 extraction tests + 30 parsing tests — all pass
- **Migrated `llm_client.py` from `openai` SDK to `litellm`** — model name format is now `{provider}/{model}` (e.g. `openai/gpt-4o`)
- Updated `configs/default.yaml` and `docs/interface_contracts.md` to reflect LiteLLM format
- Installed `litellm` in `.venv`

## Uncommitted Changes

**Modified:** `.opencode/commands/brief.md`, `configs/default.yaml`, `docs/interface_contracts.md`, `docs/plan.md`, `pyproject.toml`
**Untracked:** `.opencode/skills/`, `prompts/`, `src/extraction/` (all 4 files), `src/parsing/document.py`, `tests/unit/test_extraction.py`, `tests/unit/test_parsing.py`

**→ Commit these before starting NORMALIZATION_LAYER.**

## OQ-1 Resolved

Metal role vocabulary stays as `{active, promoter, dopant}` — no expansion needed. The `MetalEdge.role` field in `schemas/entities/catalyst.py` and extraction prompts are aligned.

## Next Stage: NORMALIZATION_LAYER (stage 5)

**Inputs:** `data/extracted/{doi_slug}.raw.json` (RawExtraction)
**Outputs:** `data/normalized/{doi_slug}.normalized.json` (NormalizedGraph)

Key work items:
1. **Unit conversion functions** — ~12 quantity families defined in `vocab/units.yaml`. Each function returns `(canonical_value, conversion_note)`.
2. **Name canonicalization** — Match support names → `vocab/supports.yaml` canonical names. Match prep methods → `vocab/prep_methods.yaml`. Element symbols → lowercase.
3. **ID assignment** — Use deterministic functions from `schemas/ids.py` (e.g. `catalyst_id()`, `support_id()`, `feed_id()`, `testcond_id()`, `experiment_id()`).
4. **Range checks** — Validate numeric fields (loadings ≤ 100%, selectivity sums ≈ 100%, etc.). Flag violations in `ProvenancePointer.range_check`.
5. **Stamp** `canonicalization_version` on output.

**Reference files for NORMALIZATION_LAYER:**
- `schemas/ids.py` — all ID generation functions
- `vocab/units.yaml` — conversion rules per quantity family
- `vocab/supports.yaml`, `vocab/prep_methods.yaml` — name canonicalization
- `docs/interface_contracts.md` — NormalizedGraph payload spec
- `schemas/versions.py` — `CANONICALIZATION_VERSION = "0.1.0"`

**Test command:** `.venv\Scripts\python.exe -m pytest tests/unit/ -v`

## Relevant File Paths

```
src/extraction/llm_client.py   — LiteLLM client (LLMConfig, LLMClient)
src/extraction/parser.py       — Raw JSON → entity objects
src/extraction/prompts.py      — Prompt formatting + vocab loading
src/extraction/extract.py      — Two-pass extraction orchestrator
src/parsing/document.py        — Markdown → ParsedBlock JSONL
schemas/ids.py                 — Deterministic ID functions
schemas/versions.py            — Version stamps
vocab/units.yaml               — Unit conversion rules
vocab/supports.yaml            — Support canonical names
vocab/prep_methods.yaml        — Prep method canonical names
configs/default.yaml           — Pipeline config (model, paths, validation thresholds)
docs/interface_contracts.md    — Inter-stage artifact specs
docs/plan.md                   — Project plan (mark stage 4 ✅)
```
