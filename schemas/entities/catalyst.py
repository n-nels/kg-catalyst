"""Catalyst node — global scope, keyed by composition hash.

Identity = metals (element + role + loading) + support.
Instance properties (particle size, BET area, dispersion) do NOT enter the hash.
"""

from __future__ import annotations

from typing import Literal, Optional

from pydantic import BaseModel, Field

from ..provenance import ProvenancePointer


class MetalEdge(BaseModel):
    """Role-typed metal edge properties."""

    element: str = Field(description="Atomic symbol, lowercase")
    role: Literal["active", "promoter", "dopant"] = Field(
        description="Functional role of this metal in the catalyst"
    )
    loading_wt_pct: float = Field(ge=0.0, le=100.0, description="Mass loading in wt%")


class Catalyst(BaseModel):
    id: Optional[str] = Field(default=None, description="catalyst:{hash12}")
    composition_hash: Optional[str] = Field(default=None, description="Same as the :{hash12} suffix in id")
    canonical_name: Optional[str] = Field(default=None, description="Human-readable name")
    support_id: Optional[str] = Field(default=None, description="SUPPORTED_ON target: support:{canonical_slug}")
    metals: list[MetalEdge] = Field(description="Role-typed metal edges")
    prep_method_ids: list[str] = Field(
        default_factory=list,
        description="PREPARED_BY targets: prep:{slug}:{hash}",
    )
    # Instance properties (not identity-defining)
    particle_size_nm: Optional[float] = None
    bet_area_m2_per_g: Optional[float] = None
    dispersion: Optional[float] = Field(
        default=None, description="Metal dispersion fraction [0,1]"
    )
    provenance_pointers: list[ProvenancePointer] = Field(default_factory=list)
