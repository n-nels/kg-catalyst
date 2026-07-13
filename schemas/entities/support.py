"""Support node — global scope, keyed by canonical name."""

from __future__ import annotations

from typing import Optional

from pydantic import BaseModel, Field


class Support(BaseModel):
    id: str = Field(description="support:{canonical_slug}")
    canonical_name: str
    family: Optional[str] = Field(
        default=None,
        description="Classification: oxide, carbon, zeolite, metal-organic, etc.",
    )
