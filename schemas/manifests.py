"""Manifest model — one per stage output, records lineage and config hash.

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
