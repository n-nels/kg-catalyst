"""Pipeline orchestrator — config-driven, checkpointed, multi-stage pipeline.

Usage::

    orchestrator = PipelineOrchestrator()
    orchestrator.run_all()                        # full pipeline
    orchestrator.run_all(stages=["DOCUMENT_PARSING", "EXTRACTION_PIPELINE"])
    orchestrator.run_all(force=True)              # re-run everything
"""

from __future__ import annotations

import json
import logging
import time
from pathlib import Path
from typing import Any, Optional

from neo4j import GraphDatabase
from src.ingestion.corpus import ingest_corpus
from src.parsing.document import parse_document

from schemas.graphs import NormalizedGraph, RawExtraction, ResolvedGraph
from schemas.ids import _doi_slug
from schemas.manifests import Manifest
from schemas.parsed import ParsedBlock
from schemas.registry import PaperRegistryEntry
from schemas.versions import (
    CANONICALIZATION_VERSION,
    EMBEDDING_VERSION,
    EXTRACTION_VERSION,
    SCHEMA_VERSION,
)

from src.extraction.extract import extract_paper
from src.extraction.prompts import load_all_vocabs
from src.extraction.llm_client import LLMConfig as ExtLLMConfig

from .config import OrchestratorConfig, load_config

logger = logging.getLogger(__name__)

# ---------------------------------------------------------------------------
# Stage definitions
# ---------------------------------------------------------------------------

# Stages that run once (not per-paper)
GLOBAL_STAGES = frozenset({"CORPUS_INGESTION", "ML_EXPORT"})

# Stages that run once per paper
PER_PAPER_STAGES = frozenset({
    "DOCUMENT_PARSING",
    "EXTRACTION_PIPELINE",
    "NORMALIZATION_LAYER",
    "GRAPH_LOADING",
    "VALIDATION_QC",
    "EMBEDDING_LAYER",
})

# Stages that run as a batch after all papers are normalized
BATCH_STAGES = frozenset({"ENTITY_RESOLUTION"})

ALL_STAGES = GLOBAL_STAGES | PER_PAPER_STAGES | BATCH_STAGES
STAGE_ORDER = [
    "CORPUS_INGESTION",
    "DOCUMENT_PARSING",
    "EXTRACTION_PIPELINE",
    "NORMALIZATION_LAYER",
    "ENTITY_RESOLUTION",
    "GRAPH_LOADING",
    "VALIDATION_QC",
    "EMBEDDING_LAYER",
    "ML_EXPORT",
]


# ---------------------------------------------------------------------------
# PipelineOrchestrator
# ---------------------------------------------------------------------------


class PipelineOrchestrator:
    """Config-driven pipeline with per-paper checkpointing.

    Args:
        config: An :class:`OrchestratorConfig` instance, or a path to a YAML
            config file, or ``None`` to use ``configs/default.yaml``.
        neo4j_auth: Optional ``(username, password)`` tuple for Neo4j auth.
            If not provided, reads from ``NEO4J_USER`` / ``NEO4J_PASSWORD``
            environment variables via the Neo4j driver default.
    """

    def __init__(
        self,
        config: OrchestratorConfig | str | Path | None = None,
        neo4j_auth: tuple[str, str] | None = None,
    ) -> None:
        if config is None or isinstance(config, (str, Path)):
            self.config = load_config(config)
        else:
            self.config = config

        # Resolve paths (already done in load_config, but ensure)
        self.paths = self.config.paths

        # Neo4j driver (lazy — only created when needed)
        self._driver: Any = None
        self._neo4j_auth = neo4j_auth

        # Current config hash (cached)
        self._config_hash: str = self.config.config_hash()

        logger.info(
            "PipelineOrchestrator ready — config_hash=%s, data_root=%s",
            self._config_hash,
            self.paths.data_root,
        )

    # ------------------------------------------------------------------
    # Public API
    # ------------------------------------------------------------------

    def run_all(
        self,
        force: bool = False,
        stages: Optional[list[str]] = None,
    ) -> None:
        """Run the full pipeline on all papers.

        Args:
            force: If ``True``, re-run stages that already have output.
            stages: Subset of stage names to run (e.g. ``["DOCUMENT_PARSING"]``).
                If ``None``, runs all stages.
        """
        active = set(stages) if stages else ALL_STAGES

        # -- Global: CORPUS_INGESTION --
        if "CORPUS_INGESTION" in active:
            self._run_corpus_ingestion(force=force)

        # -- Per-paper stages (parsing → extraction → normalization) --
        papers = self._load_registry()
        if not papers:
            logger.warning("No papers in registry — nothing to process.")
            return

        for entry in papers:
            self.run_paper(
                entry,
                force=force,
                stages=[s for s in (stages or PER_PAPER_STAGES)
                        if s in PER_PAPER_STAGES and s != "GRAPH_LOADING"
                        and s != "VALIDATION_QC" and s != "EMBEDDING_LAYER"],
            )

        # -- Batch: ENTITY_RESOLUTION --
        if "ENTITY_RESOLUTION" in active:
            self._run_entity_resolution(force=force)

        # -- Per-paper stages (loading → QC → embedding) --
        for entry in papers:
            self.run_paper(
                entry,
                force=force,
                stages=[s for s in (stages or PER_PAPER_STAGES)
                        if s in {"GRAPH_LOADING", "VALIDATION_QC", "EMBEDDING_LAYER"}],
                skip_registry_load=True,
            )

        # -- Global: ML_EXPORT --
        if "ML_EXPORT" in active:
            self._run_ml_export(force=force)

    def run_paper(
        self,
        entry: PaperRegistryEntry,
        force: bool = False,
        stages: Optional[list[str]] = None,
        skip_registry_load: bool = False,
    ) -> None:
        """Run per-paper stages for a single paper.

        Args:
            entry: A :class:`PaperRegistryEntry`.
            force: If ``True``, re-run stages that already have output.
            stages: Subset of stage names to run. If ``None``, runs all
                per-paper stages.
            skip_registry_load: If ``True`` (used internally), skips reloading
                the registry for each paper.
        """
        doi_slug = _doi_slug(entry.doi)
        paper_id = entry.paper_id
        active = set(stages or PER_PAPER_STAGES)

        if not skip_registry_load:
            # Ensure we have the latest entry (it might have been enriched)
            try:
                entry = self._load_single_registry_entry(paper_id) or entry
            except Exception:
                pass

        for stage in STAGE_ORDER:
            if stage not in active:
                continue
            self._run_stage(stage, paper_id, doi_slug, entry, force=force)

    # ------------------------------------------------------------------
    # Stage dispatcher
    # ------------------------------------------------------------------

    def _run_stage(
        self,
        stage: str,
        paper_id: str,
        doi_slug: str,
        entry: PaperRegistryEntry,
        force: bool = False,
    ) -> None:
        """Run (or skip) a single stage for one paper/global scope."""
        if stage not in ALL_STAGES:
            logger.warning("Unknown stage: %s — skipping", stage)
            return

        try:
            if stage == "CORPUS_INGESTION":
                self._run_corpus_ingestion(force=force)
            elif stage == "DOCUMENT_PARSING":
                self._run_parsing(entry, doi_slug, force=force)
            elif stage == "EXTRACTION_PIPELINE":
                self._run_extraction(entry, paper_id, doi_slug, force=force)
            elif stage == "NORMALIZATION_LAYER":
                self._run_normalization(paper_id, doi_slug, force=force)
            elif stage == "ENTITY_RESOLUTION":
                self._run_entity_resolution(force=force)
            elif stage == "GRAPH_LOADING":
                self._run_loading(entry, paper_id, doi_slug, force=force)
            elif stage == "VALIDATION_QC":
                self._run_qc(paper_id, doi_slug, force=force)
            elif stage == "EMBEDDING_LAYER":
                self._run_embedding(paper_id, doi_slug, force=force)
            elif stage == "ML_EXPORT":
                self._run_ml_export(force=force)
        except Exception:
            logger.exception("Stage %s failed for %s", stage, doi_slug)
            # Write error file per interface_contracts.md
            self._write_error(stage, doi_slug)

    # ------------------------------------------------------------------
    # Stage implementations
    # ------------------------------------------------------------------

    def _run_corpus_ingestion(self, force: bool = False) -> None:
        """Stage 1 — build paper registry from merged_papers.json."""

        output_path = Path(self.paths.registry_dir) / "papers.jsonl"
        if not force and output_path.exists():
            logger.info("CORPUS_INGESTION: %s exists — skipping", output_path)
            return

        merged_path = Path(self.paths.raw_dir) / "merged_papers.json"
        if not merged_path.exists():
            logger.warning(
                "CORPUS_INGESTION: %s not found — skipping", merged_path,
            )
            return

        t0 = time.monotonic()
        count = ingest_corpus(merged_path, Path(self.paths.raw_dir), output_path)
        elapsed = time.monotonic() - t0

        manifest = Manifest(
            stage="CORPUS_INGESTION",
            doi_slug="",
            config_hash=self._config_hash,
            schema_version=SCHEMA_VERSION,
            wall_time_s=round(elapsed, 3),
            entity_counts={"papers": count},
        )
        self._write_manifest_file(
            Path(self.paths.registry_dir) / "papers.manifest.json", manifest,
        )
        logger.info("CORPUS_INGESTION: %d papers in %.3fs", count, elapsed)

    def _run_parsing(
        self, entry: PaperRegistryEntry, doi_slug: str, force: bool = False,
    ) -> None:
        """Stage 2 — parse a single paper's .md file."""

        output_path = Path(self.paths.parsed_dir) / f"{doi_slug}.parsed.jsonl"
        if self._check_skip(stage="DOCUMENT_PARSING", output_path=output_path, force=force):
            return

        md_path_str = entry.md_path
        if not md_path_str:
            logger.warning("DOCUMENT_PARSING: no md_path for %s — skipping", doi_slug)
            return
        md_path = Path(md_path_str)

        if not md_path.exists():
            logger.warning("DOCUMENT_PARSING: %s not found — skipping", md_path)
            return

        t0 = time.monotonic()
        blocks = parse_document(md_path, entry.doi)
        elapsed = time.monotonic() - t0

        # Write output
        output_path.parent.mkdir(parents=True, exist_ok=True)
        with open(output_path, "w", encoding="utf-8") as f:
            for block in blocks:
                f.write(block.model_dump_json() + "\n")

        # Manifest
        manifest = Manifest(
            stage="DOCUMENT_PARSING",
            doi_slug=doi_slug,
            config_hash=self._config_hash,
            schema_version=SCHEMA_VERSION,
            wall_time_s=round(elapsed, 3),
            entity_counts={"parsed_blocks": len(blocks)},
        )
        self._write_manifest_for(output_path, manifest)
        logger.info(
            "DOCUMENT_PARSING %s: %d blocks in %.3fs",
            doi_slug, len(blocks), elapsed,
        )

    def _run_extraction(
        self,
        entry: PaperRegistryEntry,
        paper_id: str,
        doi_slug: str,
        force: bool = False,
    ) -> None:
        """Stage 3 — run two-pass LLM extraction on one paper."""

        output_path = Path(self.paths.extracted_dir) / f"{doi_slug}.raw.json"
        if self._check_skip(stage="EXTRACTION_PIPELINE", output_path=output_path, force=force):
            return

        parsed_path = Path(self.paths.parsed_dir) / f"{doi_slug}.parsed.jsonl"
        if not parsed_path.exists():
            logger.warning("EXTRACTION_PIPELINE: %s not found — skipping", parsed_path)
            return

        registry_path = Path(self.paths.registry_dir) / "papers.jsonl"

        llm_cfg = ExtLLMConfig(
            model_name=self.config.llm.model_name,
            api_base=self.config.llm.api_base,
            temperature=self.config.llm.temperature,
            top_p=self.config.llm.top_p,
            max_tokens=self.config.llm.max_tokens,
        )

        t0 = time.monotonic()
        # extract_paper already writes output + manifest internally
        extract_paper(
            paper_id=paper_id,
            doi_slug=doi_slug,
            parsed_path=parsed_path,
            output_dir=Path(self.paths.extracted_dir),
            registry_path=registry_path,
            config=llm_cfg,
            vocabs=load_all_vocabs(),
        )
        elapsed = time.monotonic() - t0
        logger.info("EXTRACTION_PIPELINE %s: completed in %.3fs", doi_slug, elapsed)

    def _run_normalization(
        self, paper_id: str, doi_slug: str, force: bool = False,
    ) -> None:
        """Stage 4 — normalize a single paper's extraction output."""
        from src.normalization.normalize import normalize

        output_path = Path(self.paths.normalized_dir) / f"{doi_slug}.normalized.json"
        if self._check_skip(stage="NORMALIZATION_LAYER", output_path=output_path, force=force):
            return

        extracted_path = Path(self.paths.extracted_dir) / f"{doi_slug}.raw.json"
        if not extracted_path.exists():
            logger.warning(
                "NORMALIZATION_LAYER: %s not found — skipping", extracted_path,
            )
            return

        with open(extracted_path, encoding="utf-8") as f:
            raw = RawExtraction.model_validate_json(f.read())

        t0 = time.monotonic()
        normalized = normalize(raw, tolerance=self.config.validation.selectivity_sum_tolerance)
        elapsed = time.monotonic() - t0

        # Write output
        output_path.parent.mkdir(parents=True, exist_ok=True)
        with open(output_path, "w", encoding="utf-8") as f:
            f.write(normalized.model_dump_json(indent=2))

        # Count entities
        counts = _count_entities(normalized.entities)

        manifest = Manifest(
            stage="NORMALIZATION_LAYER",
            doi_slug=doi_slug,
            config_hash=self._config_hash,
            schema_version=SCHEMA_VERSION,
            extraction_version=EXTRACTION_VERSION,
            canonicalization_version=CANONICALIZATION_VERSION,
            wall_time_s=round(elapsed, 3),
            entity_counts=counts,
        )
        self._write_manifest_for(output_path, manifest)
        logger.info(
            "NORMALIZATION_LAYER %s: %d entities in %.3fs",
            doi_slug, sum(counts.values()), elapsed,
        )

    def _run_entity_resolution(self, force: bool = False) -> None:
        """Stage 5 — batch resolve all normalized papers."""
        from src.resolution.resolve import resolve_batch

        normalized_dir = Path(self.paths.normalized_dir)
        resolved_dir = Path(self.paths.resolved_dir)
        registry_dir = Path(self.paths.registry_dir)

        # Collect all normalized files
        norm_paths = sorted(normalized_dir.glob("*.normalized.json"))
        if not norm_paths:
            logger.info("ENTITY_RESOLUTION: no normalized files found — skipping")
            return

        # Check if all resolved files already exist with matching config
        all_done = True
        for np_ in norm_paths:
            doi = np_.stem.replace(".normalized", "")
            rp = resolved_dir / f"{doi}.resolved.json"
            if not self._check_skip(stage="ENTITY_RESOLUTION", output_path=rp, force=force):
                all_done = False
                break

        if all_done:
            logger.info(
                "ENTITY_RESOLUTION: all %d papers already resolved — skipping",
                len(norm_paths),
            )
            return

        # Load all normalized graphs
        graphs: list[NormalizedGraph] = []
        for np_ in norm_paths:
            with open(np_, encoding="utf-8") as f:
                graphs.append(NormalizedGraph.model_validate_json(f.read()))

        t0 = time.monotonic()
        resolved_graphs, _registry, log_entries = resolve_batch(graphs)
        elapsed = time.monotonic() - t0

        # Write per-paper resolved files
        resolved_dir.mkdir(parents=True, exist_ok=True)
        total_entities = 0
        for rg in resolved_graphs:
            doi_slug = _doi_slug_from_paper_id(rg.paper_id)
            out_path = resolved_dir / f"{doi_slug}.resolved.json"
            with open(out_path, "w", encoding="utf-8") as f:
                f.write(rg.model_dump_json(indent=2))

            counts = _count_entities(rg.entities)
            total_entities += sum(counts.values())

            manifest = Manifest(
                stage="ENTITY_RESOLUTION",
                doi_slug=doi_slug,
                config_hash=self._config_hash,
                schema_version=SCHEMA_VERSION,
                extraction_version=EXTRACTION_VERSION,
                canonicalization_version=CANONICALIZATION_VERSION,
                wall_time_s=round(elapsed, 3),
                entity_counts=counts,
            )
            self._write_manifest_for(out_path, manifest)

        # Append resolution log
        if log_entries:
            registry_dir.mkdir(parents=True, exist_ok=True)
            log_path = registry_dir / "resolution_log.jsonl"
            with open(log_path, "a", encoding="utf-8") as f:
                for entry in log_entries:
                    f.write(entry.model_dump_json() + "\n")

        logger.info(
            "ENTITY_RESOLUTION: %d papers, %d log entries in %.3fs",
            len(resolved_graphs), len(log_entries), elapsed,
        )

    def _run_loading(
        self,
        entry: PaperRegistryEntry,
        paper_id: str,
        doi_slug: str,
        force: bool = False,
    ) -> None:
        """Stage 6 — load a resolved graph into Neo4j."""
        from src.loading.loader import GraphLoader

        output_path = Path(self.paths.loaded_dir) / f"{doi_slug}.load_receipt.json"
        if self._check_skip(stage="GRAPH_LOADING", output_path=output_path, force=force):
            return

        resolved_path = Path(self.paths.resolved_dir) / f"{doi_slug}.resolved.json"
        if not resolved_path.exists():
            logger.warning("GRAPH_LOADING: %s not found — skipping", resolved_path)
            return

        with open(resolved_path, encoding="utf-8") as f:
            resolved = ResolvedGraph.model_validate_json(f.read())

        # Load parsed blocks too (for HAS_BLOCK edges)
        parsed_path = Path(self.paths.parsed_dir) / f"{doi_slug}.parsed.jsonl"
        parsed_blocks: Optional[list[ParsedBlock]] = None
        if parsed_path.exists():
            parsed_blocks = _read_parsed_blocks(parsed_path)

        driver = self._driver or self._ensure_driver()
        loader = GraphLoader(driver, database=self.config.neo4j.database)

        t0 = time.monotonic()
        receipt = loader.load_paper(resolved, parsed_blocks=parsed_blocks)
        elapsed = time.monotonic() - t0

        # Write receipt
        self._write_receipt(output_path, receipt.model_dump())
        logger.info(
            "GRAPH_LOADING %s: %d nodes, %d edges in %.3fs",
            doi_slug, receipt.nodes_created + receipt.nodes_updated,
            receipt.edges_created + receipt.edges_updated, elapsed,
        )

    def _run_qc(
        self, paper_id: str, doi_slug: str, force: bool = False,
    ) -> None:
        """Stage 7 — run QC checks for one paper."""
        from src.qc.qc import QCRunner

        output_path = Path(self.paths.qc_dir) / f"{doi_slug}.qc.json"
        if self._check_skip(stage="VALIDATION_QC", output_path=output_path, force=force):
            return

        # Load receipt (needed by QCRunner)
        receipt_path = Path(self.paths.loaded_dir) / f"{doi_slug}.load_receipt.json"
        if not receipt_path.exists():
            logger.warning("VALIDATION_QC: %s not found — skipping", receipt_path)
            return

        with open(receipt_path, encoding="utf-8") as f:
            receipt_data = json.load(f)

        from schemas.manifests import LoadReceipt
        receipt = LoadReceipt(**receipt_data)

        driver = self._driver or self._ensure_driver()
        qc_config = {
            "selectivity_sum_tolerance": self.config.validation.selectivity_sum_tolerance,
            "metal_loading_max": self.config.validation.metal_loading_max,
            "feed_sum_tolerance": self.config.validation.feed_sum_tolerance,
            "confidence_threshold": self.config.validation.confidence_threshold,
        }
        runner = QCRunner(driver, database=self.config.neo4j.database, config=qc_config)

        t0 = time.monotonic()
        report, review_entries = runner.run_paper(receipt)
        elapsed = time.monotonic() - t0

        # Write QC report
        output_path.parent.mkdir(parents=True, exist_ok=True)
        with open(output_path, "w", encoding="utf-8") as f:
            f.write(report.model_dump_json(indent=2))

        # Append review queue entries
        if review_entries:
            registry_dir = Path(self.paths.registry_dir)
            registry_dir.mkdir(parents=True, exist_ok=True)
            review_path = registry_dir / "review_queue.jsonl"
            with open(review_path, "a", encoding="utf-8") as f:
                for re_ in review_entries:
                    f.write(re_.model_dump_json() + "\n")

        manifest = Manifest(
            stage="VALIDATION_QC",
            doi_slug=doi_slug,
            config_hash=self._config_hash,
            schema_version=SCHEMA_VERSION,
            wall_time_s=round(elapsed, 3),
            entity_counts={"checks": len(report.range_checks) + len(report.coherence_checks) + len(report.completeness_checks)},
        )
        self._write_manifest_for(output_path, manifest)
        logger.info(
            "VALIDATION_QC %s: passed=%s in %.3fs",
            doi_slug, report.passed, elapsed,
        )

    def _run_embedding(
        self, paper_id: str, doi_slug: str, force: bool = False,
    ) -> None:
        """Stage 8 — generate embeddings for one paper."""
        from src.embeddings.embed import EmbeddingRunner

        output_path = Path(self.paths.embeddings_dir) / f"{doi_slug}.embedding_receipt.json"
        if self._check_skip(stage="EMBEDDING_LAYER", output_path=output_path, force=force):
            return

        embedding_cfg = {
            "model_name": self.config.embedding.model_name,
            "api_base": self.config.embedding.api_base,
            "dimensions": self.config.embedding.dimensions,
            "batch_size": self.config.embedding.batch_size,
            "embedding_version": EMBEDDING_VERSION,
        }
        driver = self._driver or self._ensure_driver()
        runner = EmbeddingRunner(
            driver, database=self.config.neo4j.database, config=embedding_cfg,
        )

        # Ensure vector indexes
        runner.ensure_indexes()

        t0 = time.monotonic()
        receipt = runner.run_paper(paper_id, doi_slug)
        elapsed = time.monotonic() - t0

        # Write receipt
        self._write_receipt(output_path, receipt.model_dump())
        logger.info(
            "EMBEDDING_LAYER %s: %d vectors in %.3fs",
            doi_slug,
            receipt.papers_embedded
            + receipt.test_conditions_embedded
            + receipt.parsed_blocks_embedded
            + receipt.catalysts_embedded,
            elapsed,
        )

    def _run_ml_export(self, force: bool = False) -> None:
        """Stage 9 — export flat feature table from Neo4j."""
        from src.export.engine import ExportEngine

        output_path = Path(self.paths.export_dir) / "experiments.csv"
        if not force and output_path.exists():
            logger.info("ML_EXPORT: %s exists — skipping", output_path)
            return

        driver = self._driver or self._ensure_driver()
        engine = ExportEngine(driver, database=self.config.neo4j.database)

        t0 = time.monotonic()
        count = engine.export_csv(str(output_path))
        elapsed = time.monotonic() - t0

        manifest = Manifest(
            stage="ML_EXPORT",
            doi_slug="",
            config_hash=self._config_hash,
            schema_version=SCHEMA_VERSION,
            wall_time_s=round(elapsed, 3),
            entity_counts={"experiment_rows": count},
        )
        manifest_path = Path(self.paths.export_dir) / "experiments.manifest.json"
        self._write_manifest_file(manifest_path, manifest)
        logger.info("ML_EXPORT: %d rows in %.3fs", count, elapsed)

    # ------------------------------------------------------------------
    # Checkpoint helpers
    # ------------------------------------------------------------------

    def _check_skip(
        self, stage: str, output_path: Path, force: bool = False,
    ) -> bool:
        """Check whether a stage can be skipped.

        Returns ``True`` if the stage should be skipped (output exists and
        config hash matches).
        """
        if force:
            return False
        if not output_path.exists():
            return False

        # Check manifest for config hash match
        manifest_path = self._manifest_path_for(output_path)
        if not manifest_path.exists():
            return False

        try:
            with open(manifest_path, encoding="utf-8") as f:
                manifest = json.load(f)
            recorded_hash = manifest.get("config_hash", "")
            return recorded_hash == self._config_hash
        except (json.JSONDecodeError, KeyError):
            return False

    @staticmethod
    def _manifest_path_for(output_path: Path) -> Path:
        """Return the manifest path for a given output file."""
        return output_path.with_name(f"{output_path.stem}.manifest.json")

    @staticmethod
    def _write_manifest_for(output_path: Path, manifest: Manifest) -> None:
        """Write a manifest alongside an output file."""
        manifest_path = output_path.with_name(f"{output_path.stem}.manifest.json")
        PipelineOrchestrator._write_manifest_file(manifest_path, manifest)

    @staticmethod
    def _write_manifest_file(path: Path, manifest: Manifest) -> None:
        """Write a manifest JSON file."""
        path.parent.mkdir(parents=True, exist_ok=True)
        with open(path, "w", encoding="utf-8") as f:
            f.write(manifest.model_dump_json(indent=2))

    @staticmethod
    def _write_error(stage: str, doi_slug: str) -> None:
        """Write a .error.json file per interface_contracts.md."""
        from datetime import datetime, timezone

        error_data = {
            "stage": stage,
            "doi_slug": doi_slug,
            "error": f"{stage} failed — see logs for details",
            "timestamp": datetime.now(timezone.utc).isoformat(),
        }
        # Write to data root
        error_path = Path("data") / f"{doi_slug}.{stage.lower()}.error.json"
        error_path.parent.mkdir(parents=True, exist_ok=True)
        with open(error_path, "w", encoding="utf-8") as f:
            json.dump(error_data, f, indent=2)

    @staticmethod
    def _write_receipt(path: Path, data: dict[str, Any]) -> None:
        """Write a receipt JSON file."""
        path.parent.mkdir(parents=True, exist_ok=True)
        with open(path, "w", encoding="utf-8") as f:
            json.dump(data, f, indent=2)

    # ------------------------------------------------------------------
    # Registry helpers
    # ------------------------------------------------------------------

    def _load_registry(self) -> list[PaperRegistryEntry]:
        """Load all papers from the registry JSONL file."""
        registry_path = Path(self.paths.registry_dir) / "papers.jsonl"
        if not registry_path.exists():
            logger.warning("Registry %s not found", registry_path)
            return []
        entries: list[PaperRegistryEntry] = []
        with open(registry_path, encoding="utf-8") as f:
            for line in f:
                line = line.strip()
                if line:
                    entries.append(PaperRegistryEntry.model_validate_json(line))
        return entries

    @staticmethod
    def _load_single_registry_entry(paper_id: str) -> Optional[PaperRegistryEntry]:
        """Load a single paper from the registry by paper_id."""
        registry_path = Path("data/registry/papers.jsonl")
        if not registry_path.exists():
            return None
        with open(registry_path, encoding="utf-8") as f:
            for line in f:
                line = line.strip()
                if line:
                    entry = PaperRegistryEntry.model_validate_json(line)
                    if entry.paper_id == paper_id:
                        return entry
        return None

    # ------------------------------------------------------------------
    # Neo4j driver
    # ------------------------------------------------------------------

    def _ensure_driver(self) -> Any:
        """Create Neo4j driver (lazy)."""
        if self._driver is None:
            auth = self._neo4j_auth
            if auth is None:
                # Try env vars
                import os
                user = os.environ.get("NEO4J_USER")
                password = os.environ.get("NEO4J_PASSWORD")
                if user and password:
                    auth = (user, password)
            self._driver = GraphDatabase.driver(self.config.neo4j.uri, auth=auth)
        return self._driver

    def close(self) -> None:
        """Close the Neo4j driver if open."""
        if self._driver is not None:
            self._driver.close()
            self._driver = None


# ---------------------------------------------------------------------------
# Module-level helpers
# ---------------------------------------------------------------------------


def _doi_slug_from_paper_id(paper_id: str) -> str:
    """Extract DOI slug from ``paper:{doi_slug}``."""
    if paper_id.startswith("paper:"):
        return paper_id[6:]
    return paper_id


def _count_entities(entities: Any) -> dict[str, int]:
    """Count entities in an EntitySet."""
    return {
        "catalysts": len(entities.catalysts) if hasattr(entities, "catalysts") else 0,
        "supports": len(entities.supports) if hasattr(entities, "supports") else 0,
        "feeds": len(entities.feeds) if hasattr(entities, "feeds") else 0,
        "prep_methods": len(entities.prep_methods) if hasattr(entities, "prep_methods") else 0,
        "reactors": len(entities.reactors) if hasattr(entities, "reactors") else 0,
        "test_conditions": len(entities.test_conditions) if hasattr(entities, "test_conditions") else 0,
        "experiments": len(entities.experiments) if hasattr(entities, "experiments") else 0,
        "characterizations": len(entities.characterizations) if hasattr(entities, "characterizations") else 0,
    }


def _read_parsed_blocks(parsed_path: Path) -> Optional[list[ParsedBlock]]:
    """Read parsed blocks from a JSONL file."""
    if not parsed_path.exists():
        return None
    blocks: list[ParsedBlock] = []
    with open(parsed_path, encoding="utf-8") as f:
        for line in f:
            line = line.strip()
            if line:
                blocks.append(ParsedBlock.model_validate_json(line))
    return blocks
