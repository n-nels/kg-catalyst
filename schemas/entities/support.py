"""Support node — global scope, keyed by canonical name."""

from __future__ import annotations

from typing import Optional

from pydantic import BaseModel, Field

from ..provenance import ProvenancePointer


class Support(BaseModel):
    id: Optional[str] = Field(default=None, description="support:{canonical_slug}")
    canonical_name: str
    family: Optional[str] = Field(
        default=None,
        description="Classification: oxide, carbon, zeolite, metal-organic, etc.",
    )
    provenance_pointers: list[ProvenancePointer] = Field(default_factory=list)
