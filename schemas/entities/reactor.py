"""Reactor node — paper-scoped, keyed by DOI slug + sequence."""

from __future__ import annotations

from typing import Optional

from pydantic import BaseModel, Field


class Reactor(BaseModel):
    id: str = Field(description="reactor:{doi_slug}:{seq}")
    paper_id: str = Field(description="Owning paper ID")
    seq: int = Field(description="Sequence number by byte offset")
    type: Optional[str] = Field(
        default=None, description="fixed-bed, fluidized-bed, batch, ..."
    )
    bed_geometry: Optional[str] = None
    dimensions: Optional[str] = None
