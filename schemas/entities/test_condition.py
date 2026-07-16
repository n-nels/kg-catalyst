"""TestCondition node — paper-scoped, links to Feed and Reactor."""

from __future__ import annotations

from typing import Literal, Optional

from pydantic import BaseModel, Field

from ..provenance import ProvenancePointer


class TestCondition(BaseModel):
    id: Optional[str] = Field(default=None, description="testcond:{doi_slug}:{seq}")
    paper_id: str
    seq: int
    temperature_C: Optional[int] = None
    pressure_bar: Optional[float] = None
    space_velocity: Optional[float] = None
    space_velocity_type: Optional[Literal["GHSV", "WHSV", "space_time"]] = None
    feed_id: Optional[str] = Field(
        default=None, description="HAS_FEED target: feed:{hash12}"
    )
    reactor_id: Optional[str] = Field(
        default=None, description="TESTED_IN target: reactor:{doi_slug}:{seq}"
    )
    provenance_pointers: list[ProvenancePointer] = Field(default_factory=list)
