"""Aggregate graph payload models — one per paper, per stage.

RawExtraction → NormalizedGraph → ResolvedGraph
"""

from __future__ import annotations

from typing import Optional

from pydantic import BaseModel, Field

from .entities import (
    Catalyst,
    Characterization,
    Experiment,
    FeedComposition,
    Paper,
    PreparationMethod,
    Reactor,
    Support,
    TestCondition,
)
from .provenance import ProvenancePointer
from .versions import CANONICALIZATION_VERSION, EXTRACTION_VERSION, SCHEMA_VERSION


class ResolutionDecision(BaseModel):
    """Record of a dedup merge decision."""

    original_id: str
    canonical_id: str
    method: str = Field(description="exact, fuzzy, manual")
    confidence: float = Field(ge=0.0, le=1.0)


class EntitySet(BaseModel):
    """Collection of all entity types extracted from a single paper."""

    catalysts: list[Catalyst] = Field(default_factory=list)
    supports: list[Support] = Field(default_factory=list)
    feeds: list[FeedComposition] = Field(default_factory=list)
    prep_methods: list[PreparationMethod] = Field(default_factory=list)
    reactors: list[Reactor] = Field(default_factory=list)
    test_conditions: list[TestCondition] = Field(default_factory=list)
    experiments: list[Experiment] = Field(default_factory=list)
    characterizations: list[Characterization] = Field(default_factory=list)


class RawExtraction(BaseModel):
    """EXTRACTION_PIPELINE output — one JSON per paper.

    IDs and canonical values are NOT yet assigned.
    """

    paper_id: str
    extraction_version: str = Field(default=EXTRACTION_VERSION)
    schema_version: str = Field(default=SCHEMA_VERSION)
    entities: EntitySet = Field(default_factory=EntitySet)
    # Inline provenance on each entity travels through normalization
    provenance_pointers: list[ProvenancePointer] = Field(default_factory=list)


class NormalizedGraph(BaseModel):
    """NORMALIZATION_LAYER output — one JSON per paper.

    Deterministic IDs assigned. Canonical values + conversion notes.
    """

    paper_id: str
    extraction_version: str = Field(default=EXTRACTION_VERSION)
    canonicalization_version: str = Field(default=CANONICALIZATION_VERSION)
    schema_version: str = Field(default=SCHEMA_VERSION)
    entities: EntitySet = Field(default_factory=EntitySet)
    provenance_pointers: list[ProvenancePointer] = Field(default_factory=list)


class ResolvedGraph(BaseModel):
    """ENTITY_RESOLUTION output — one JSON per paper.

    Global-scoped IDs remapped to canonical IDs where dedup fired.
    """

    paper_id: str
    extraction_version: str = Field(default=EXTRACTION_VERSION)
    canonicalization_version: str = Field(default=CANONICALIZATION_VERSION)
    schema_version: str = Field(default=SCHEMA_VERSION)
    entities: EntitySet = Field(default_factory=EntitySet)
    provenance_pointers: list[ProvenancePointer] = Field(default_factory=list)
    resolution_decisions: list[ResolutionDecision] = Field(default_factory=list)
