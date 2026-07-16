"""PreparationMethod node — global scope, keyed by method + identity params.

Identity-defining params enter the hash; descriptive params live on the node.
"""

from __future__ import annotations

from typing import Optional

from pydantic import BaseModel, Field

from ..provenance import ProvenancePointer


class PreparationMethod(BaseModel):
    id: Optional[str] = Field(default=None, description="prep:{method_slug}:{param_hash8}")
    method_family: str = Field(description="Canonical method: incipient-wetness, co-precipitation, sol-gel, ...")
    calcination_temp_C: Optional[int] = Field(default=None)
    calcination_atmosphere: Optional[str] = Field(
        default=None, description="air, n2, h2, ar, vacuum, ..."
    )
    precursor: Optional[str] = Field(default=None, description="Canonical precursor slug")
    # Descriptive params (do NOT enter hash)
    stirring_rate_rpm: Optional[int] = None
    drying_time_h: Optional[float] = None
    ramp_rate_C_per_min: Optional[float] = None
    ph: Optional[float] = None
    provenance_pointers: list[ProvenancePointer] = Field(default_factory=list)
