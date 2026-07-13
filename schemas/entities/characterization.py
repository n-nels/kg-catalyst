"""Characterization node — paper-scoped, technique-specific analysis results."""

from __future__ import annotations

from typing import Optional

from pydantic import BaseModel, Field


class Characterization(BaseModel):
    id: str = Field(description="char:{doi_slug}:{technique_slug}:{seq}")
    paper_id: str
    technique: str = Field(description="xrd, bet, tem, xps, ...")
    seq: int
    key_finding: Optional[str] = None
    # Technique-specific fields (populated when available)
    crystallite_size_nm: Optional[float] = None
    bet_surface_area_m2_per_g: Optional[float] = None
    particle_size_nm: Optional[float] = None
    dispersion_pct: Optional[float] = None
