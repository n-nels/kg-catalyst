"""Provenance models — inline pointers (in-flight) and sidecar nodes (at rest).

See docs/schema_spec.md §1 and docs/interface_contracts.md §Provenance Lifecycle.
"""

from __future__ import annotations

from typing import Literal, Optional

from pydantic import BaseModel, Field

from .versions import SCHEMA_VERSION


class ProvenancePointer(BaseModel):
    """Inline provenance attached to each fact during EXTRACTION → NORMALIZATION → RESOLUTION.

    Travels with the entity; materialized into Provenance sidecar nodes at GRAPH_LOADING.
    """

    block_id: str = Field(description="ParsedBlock this fact was extracted from")
    char_start: int = Field(description="Character offset within block text (inclusive)")
    char_end: int = Field(description="Character offset within block text (exclusive)")
    confidence: float = Field(ge=0.0, le=1.0, description="Extraction confidence 0-1")
    status: Literal["extracted", "extraction_failed", "ambiguous", "manual"] = "extracted"
    field_name: Optional[str] = Field(
        default=None,
        description="Property name on the parent node this provenance covers",
    )
    raw_value: Optional[str] = Field(default=None, description="Original value as reported in source")
    raw_unit: Optional[str] = Field(default=None, description="Original unit as reported in source")
    conversion_note: Optional[str] = Field(
        default=None,
        description="Human-readable note on unit conversion applied during normalization",
    )
    range_check: Optional[str] = Field(
        default=None,
        description="Range check result: 'ok' o r description of violation",
    )


class Provenance(BaseModel):
    """Provenance sidecar node — materialized at GRAPH_LOADING time.

    1:1 with parent node. Linked via HAS_PROVENANCE edge.
    """

    id: str = Field(description="prov:{parent_id}")
    parent_id: str = Field(description="ID of the node this provenance is about")
    paper_id: str = Field(description="Paper this provenance belongs to")
    source_location: Optional[str] = Field(
        default=None,
        description="Byte-offset range in source document, e.g. '{block_id}:[120..340)'",
    )
    confidence: float = Field(ge=0.0, le=1.0, description="Aggregate confidence")
    status: Literal["extracted", "extraction_failed", "ambiguous", "manual", "validated"] = "extracted"
    raw_value: Optional[str] = None
    raw_unit: Optional[str] = None
    conversion_note: Optional[str] = None
    range_check: Optional[str] = None
    field_name: Optional[str] = None
    schema_version: str = Field(default=SCHEMA_VERSION)
