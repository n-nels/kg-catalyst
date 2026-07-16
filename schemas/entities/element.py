"""Element node — global scope, keyed by atomic symbol.

Canonical vocabulary seeded from periodic table.
"""

from __future__ import annotations

from typing import Optional

from pydantic import BaseModel, Field

from ..provenance import ProvenancePointer


class Element(BaseModel):
    id: Optional[str] = Field(default=None, description="element:{symbol_lower}")
    symbol: str = Field(description="Atomic symbol, e.g. 'Pt', 'Pd'")
    name: str = Field(description="Element name, e.g. 'Platinum'")
    atomic_number: int
    provenance_pointers: list[ProvenancePointer] = Field(default_factory=list)
