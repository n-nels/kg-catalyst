"""Orchestrator configuration — Pydantic model wrapping configs/default.yaml.

Loads the YAML config, resolves paths relative to the project root,
and provides typed access to all pipeline configuration.
"""

from __future__ import annotations

import hashlib
import json
import os
from pathlib import Path
from typing import Any, Optional

import yaml
from pydantic import BaseModel, Field


_PROJECT_ROOT = Path(__file__).resolve().parents[2]


class Neo4jConfig(BaseModel):
    uri: str = "bolt://localhost:7687"
    database: str = "neo4j"
    auth: Optional[tuple[str, str]] = None


class PathsConfig(BaseModel):
    data_root: str = "data"
    raw_dir: str = "data/raw"
    parsed_dir: str = "data/parsed"
    extracted_dir: str = "data/extracted"
    normalized_dir: str = "data/normalized"
    resolved_dir: str = "data/resolved"
    loaded_dir: str = "data/loaded"
    qc_dir: str = "data/qc"
    embeddings_dir: str = "data/embeddings"
    registry_dir: str = "data/registry"
    export_dir: str = "data/export"

    def resolve(self, root: Path = _PROJECT_ROOT) -> PathsConfig:
        """Return a copy with all paths resolved relative to *root*."""
        resolved = {}
        for k, v in self.model_dump().items():
            resolved[k] = str(root / v) if not Path(v).is_absolute() else v
        return PathsConfig(**resolved)


class VersionsConfig(BaseModel):
    schema_version: str = "0.1.0"
    canonicalization_version: str = "0.1.0"
    extraction_version: str = "0.1.0"
    embedding_version: str = "0.1.0"


class LLMConfig(BaseModel):
    model_name: str = Field(
        default_factory=lambda: os.environ.get("OPENAI_MODEL", "openai/gpt-4o")
    )
    api_base: Optional[str] = Field(
        default_factory=lambda: os.environ.get("OPENAI_BASE_URL")
    )
    temperature: float = 0.1
    top_p: float = 0.95
    max_tokens: int = 4096


class EmbeddingConfig(BaseModel):
    model_name: str = Field(
        default_factory=lambda: os.environ.get(
            "OPENAI_EMBEDDING_MODEL", "openai/text-embedding-3-small"
        )
    )
    api_base: Optional[str] = Field(
        default_factory=lambda: os.environ.get("OPENAI_BASE_URL")
    )
    dimensions: int = 1536
    batch_size: int = 64
    narrative_summary_template: str = ""


class ValidationConfig(BaseModel):
    selectivity_sum_tolerance: float = 5.0
    metal_loading_max: float = 100.0
    feed_sum_tolerance: float = 5.0
    confidence_threshold: float = 0.5


class ExtractionConfig(BaseModel):
    pass1_template: str = "prompts/pass1_paper_entities.md"
    pass2_template: str = "prompts/pass2_results_tables.md"


class PipelineConfig(BaseModel):
    name: str = "h2scr-kg"
    version: str = "0.1.0"


class OrchestratorConfig(BaseModel):
    """Top-level pipeline configuration."""

    pipeline: PipelineConfig = Field(default_factory=PipelineConfig)
    versions: VersionsConfig = Field(default_factory=VersionsConfig)
    llm: LLMConfig = Field(default_factory=LLMConfig)
    embedding: EmbeddingConfig = Field(default_factory=EmbeddingConfig)
    validation: ValidationConfig = Field(default_factory=ValidationConfig)
    extraction: ExtractionConfig = Field(default_factory=ExtractionConfig)
    paths: PathsConfig = Field(default_factory=PathsConfig)
    neo4j: Neo4jConfig = Field(default_factory=Neo4jConfig)

    def config_hash(self) -> str:
        """SHA-256 (first 12 hex) over semantic config fields.

        Follows the spec in docs/interface_contracts.md §Config Hash Definition.
        """
        vocab_dir = _PROJECT_ROOT / "vocab"
        hasher = hashlib.sha256()

        # Collect semantic fields
        semantic = {
            "model_name": self.llm.model_name,
            "temperature": self.llm.temperature,
            "top_p": self.llm.top_p,
            "max_tokens": self.llm.max_tokens,
            "model_version": None,
            "prompt_template_hash": self._prompt_template_hash(),
            "schema_version": self.versions.schema_version,
            "canonicalization_version": self.versions.canonicalization_version,
            "extraction_version": self.versions.extraction_version,
            "controlled_vocab_hash": self._vocab_hash(vocab_dir),
        }
        serialized = json.dumps(semantic, sort_keys=True, separators=(",", ":"))
        hasher.update(serialized.encode("utf-8"))
        return hasher.hexdigest()[:12]

    @staticmethod
    def _prompt_template_hash(prompt_dir: Path = _PROJECT_ROOT / "prompts") -> str:
        """Compute combined hash of prompt templates."""
        hasher = hashlib.sha256()
        for name in sorted(["pass1_paper_entities.md", "pass2_results_tables.md"]):
            path = prompt_dir / name
            if path.exists():
                hasher.update(path.read_bytes())
        return hasher.hexdigest()[:12]

    @staticmethod
    def _vocab_hash(vocab_dir: Path) -> str:
        """Compute SHA-256 hash of vocabulary YAML files."""
        hasher = hashlib.sha256()
        for name in sorted(["units", "elements", "prep_methods", "supports"]):
            path = vocab_dir / f"{name}.yaml"
            if path.exists():
                hasher.update(path.read_bytes())
        return hasher.hexdigest()[:12]


def load_config(path: str | Path | None = None) -> OrchestratorConfig:
    """Load pipeline config from a YAML file.

    Args:
        path: Path to YAML config file.  Defaults to ``configs/default.yaml``
            relative to the project root.

    Returns:
        An :class:`OrchestratorConfig` instance.
    """
    if path is None:
        path = _PROJECT_ROOT / "configs" / "default.yaml"
    path = Path(path)

    with open(path, encoding="utf-8") as f:
        raw: dict[str, Any] = yaml.safe_load(f)

    # Environment variables override YAML for provider-specific settings.
    raw.setdefault("llm", {})
    raw.setdefault("embedding", {})
    if model := os.environ.get("OPENAI_MODEL"):
        raw["llm"]["model_name"] = model
    if embedding_model := os.environ.get("OPENAI_EMBEDDING_MODEL"):
        raw["embedding"]["model_name"] = embedding_model
    if base_url := os.environ.get("OPENAI_BASE_URL"):
        raw["llm"]["api_base"] = base_url
        raw["embedding"]["api_base"] = base_url

    # Resolve paths relative to project root
    raw.setdefault("paths", {})
    paths_raw = raw["paths"]
    resolved_paths = {}
    for k, v in paths_raw.items():
        full_path = _PROJECT_ROOT / v
        resolved_paths[k] = str(full_path)

    raw["paths"] = resolved_paths

    return OrchestratorConfig(**raw)
