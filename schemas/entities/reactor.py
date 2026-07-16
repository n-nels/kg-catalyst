"""Reactor node — paper-scoped, keyed by DOI slug + sequence."""

from __future__ import annotations

from typing import Optional

from pydantic import BaseModel, Field

from ..provenance import ProvenancePointer


class Reactor(BaseModel):
    id: Optional[str] = Field(default=None, description="reactor:{doi_slug}:{seq}")
    paper_id: str = Field(description="Owning paper ID")
    seq: int = Field(description="Sequence number by byte offset")
    type: Optional[str] = Field(
        default=None, description="fixed-bed, fluidized-bed, batch, ..."
    )
    bed_geometry: Optional[str] = None
    dimensions: Optional[str] = None
    provenance_pointers: list[ProvenancePointer] = Field(default_factory=list)
