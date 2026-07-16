"""FeedComposition node — global scope, keyed by component hash.

Identity is the set of species + mol_pct values (canonical units).
"""

from __future__ import annotations

from typing import Optional

from pydantic import BaseModel, Field

from ..provenance import ProvenancePointer


class FeedComponent(BaseModel):
    species: str = Field(description="Chemical species formula, e.g. 'NO', 'NH3', 'O2'")
    mol_pct: float = Field(ge=0.0, le=100.0, description="Mole percent in feed")


class FeedComposition(BaseModel):
    id: Optional[str] = Field(default=None, description="feed:{hash12}")
    components: list[FeedComponent] = Field(description="Feed species with mol%")
    provenance_pointers: list[ProvenancePointer] = Field(default_factory=list)
