"""Experiment node — paper-scoped, the core quantitative record.

Links to TestCondition (MEASURED_UNDER), Catalyst (USES_CATALYST), and Paper (REPORTED_IN).
"""

from __future__ import annotations

from typing import Optional

from pydantic import BaseModel, Field

from ..provenance import ProvenancePointer


class Experiment(BaseModel):
    id: Optional[str] = Field(default=None, description="exp:{doi_slug}:{testcond_seq}:{seq}")
    paper_id: str
    testcond_seq: int
    seq: int
    temperature_C: Optional[int] = None
    conversion_pct: Optional[float] = Field(default=None, ge=0.0, le=100.0)
    selectivity_pct: Optional[float] = Field(default=None, ge=0.0, le=100.0)
    yield_pct: Optional[float] = Field(default=None, ge=0.0, le=100.0)
    time_on_stream_h: Optional[float] = None
    catalyst_id: Optional[str] = Field(
        default=None, description="USES_CATALYST target: catalyst:{hash12}"
    )
    test_condition_id: Optional[str] = Field(
        default=None, description="MEASURED_UNDER target: testcond:{doi_slug}:{seq}"
    )
    provenance_pointers: list[ProvenancePointer] = Field(default_factory=list)
