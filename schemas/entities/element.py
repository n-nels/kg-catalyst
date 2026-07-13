"""Element node — global scope, keyed by atomic symbol.

Canonical vocabulary seeded from periodic table.
"""

from __future__ import annotations

from pydantic import BaseModel, Field


class Element(BaseModel):
    id: str = Field(description="element:{symbol_lower}")
    symbol: str = Field(description="Atomic symbol, e.g. 'Pt', 'Pd'")
    name: str = Field(description="Element name, e.g. 'Platinum'")
    atomic_number: int
