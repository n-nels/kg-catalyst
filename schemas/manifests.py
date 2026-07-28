"""Manifest and stage-output models.

See docs/interface_contracts.md §Config Hash Definition.
"""

from __future__ import annotations

import hashlib
import json
from typing import Any, Optional

from pydantic import BaseModel, Field


def config_hash(config: dict[str, Any]) -> str:
    """SHA-256 (first 12 hex) over sorted-key JSON of semantic config fields.

    Included: model_name, model_version, prompt_template_hash, temperature,
    top_p, max_tokens, schema_version, canonicalization_version,
    extraction_version, controlled_vocab_hash.
    """
    serialized = json.dumps(config, sort_keys=True, separators=(",", ":"))
    return hashlib.sha256(serialized.encode("utf-8")).hexdigest()[:12]


class Manifest(BaseModel):
    """Paired manifest for every stage output file.

    Records input hashes, config hash, version stamps, wall time, counts.
    """

    stage: str = Field(description="Pipeline stage name")
    doi_slug: str = Field(description="Paper DOI slug")
    input_hashes: dict[str, str] = Field(
        default_factory=dict,
        description="Map of input file path → SHA-256 hash",
    )
    config_hash: str = Field(description="12-char SHA-256 of semantic config")
    schema_version: str
    extraction_version: Optional[str] = None
    canonicalization_version: Optional[str] = None
    wall_time_s: Optional[float] = Field(default=None, description="Elapsed seconds")
    entity_counts: dict[str, int] = Field(
        default_factory=dict,
        description="Map of entity type → count",
    )
    error: Optional[str] = Field(default=None, description="Error message if stage failed")


class LoadReceipt(BaseModel):
    """GRAPH_LOADING output — one per paper.

    Records Neo4j merge statistics after idempotent MERGE.
    """

    paper_id: str
    doi_slug: str
    nodes_created: int = 0
    nodes_updated: int = 0
    edges_created: int = 0
    edges_updated: int = 0
    version_stamps: dict[str, str] = Field(
        default_factory=dict,
        description="{schema_version, canonicalization_version, extraction_version}",
    )
    wall_time_s: Optional[float] = None


class CheckResult(BaseModel):
    """A single QC check result."""

    check_name: str
    passed: bool
    detail: Optional[str] = None
    node_id: Optional[str] = None
    field_name: Optional[str] = None


class QCReport(BaseModel):
    """VALIDATION_QC output — one per paper.

    Aggregates range, coherence, and completeness check results.
    """

    paper_id: str
    doi_slug: str
    range_checks: list[CheckResult] = Field(default_factory=list)
    coherence_checks: list[CheckResult] = Field(default_factory=list)
    completeness_checks: list[CheckResult] = Field(default_factory=list)
    passed: bool = Field(description="True only if all checks passed")
    wall_time_s: Optional[float] = None


class EmbeddingReceipt(BaseModel):
    """EMBEDDING_LAYER output — one per paper.

    Records embedding statistics after vector generation and Neo4j write-back.
    """

    paper_id: str
    doi_slug: str
    papers_embedded: int = 0
    test_conditions_embedded: int = 0
    parsed_blocks_embedded: int = 0
    catalysts_embedded: int = 0
    model_name: str = Field(description="LiteLLM embedding model name")
    dimensions: int = Field(description="Vector dimensions")
    embedding_version: str
    wall_time_s: Optional[float] = None
