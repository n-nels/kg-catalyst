"""Pydantic models for ML_EXPORT — flat feature table rows.

Each ``MlExportRow`` corresponds to one Experiment in the graph
(~6,000 rows expected).  All numeric values are in canonical units.
"""

from __future__ import annotations

from typing import Any, Optional

from pydantic import BaseModel, Field


class MlExportRow(BaseModel):
    """A single row in the flat ML export table.

    Represents one Experiment with its catalyst, support, metals,
    test conditions, feed, and optional provenance.
    """

    # ── Identifiers ──────────────────────────────────────────────
    experiment_id: str = Field(description="exp:{doi_slug}:{testcond_seq}:{seq}")
    paper_id: str = Field(description="paper:{doi_slug}")

    # ── Experiment performance (potential ML targets) ────────────
    experiment_temperature_C: Optional[int] = Field(
        default=None, description="Reaction temperature from Experiment node (°C)"
    )
    conversion_pct: Optional[float] = Field(default=None, ge=0.0, le=100.0)
    selectivity_pct: Optional[float] = Field(default=None, ge=0.0, le=100.0)
    yield_pct: Optional[float] = Field(default=None, ge=0.0, le=100.0)
    time_on_stream_h: Optional[float] = Field(default=None, ge=0.0)

    # ── Catalyst ─────────────────────────────────────────────────
    catalyst_id: Optional[str] = Field(default=None, description="catalyst:{hash12}")
    catalyst_name: Optional[str] = Field(default=None, description="Human-readable catalyst name")
    support_name: Optional[str] = Field(default=None, description="Support canonical name")

    # Metals unpacked from role-typed edges.
    # Each dict: {"element": "pt", "role": "active", "loading_wt_pct": 5.0}
    metals: list[dict[str, Any]] = Field(
        default_factory=list,
        description="Role-typed metals with loadings from HAS_ACTIVE_METAL|HAS_PROMOTER|HAS_DOPANT edges",
    )

    # Preparation methods (canonical method_family names)
    prep_methods: list[str] = Field(
        default_factory=list,
        description="Canonical preparation method families",
    )

    # ── Test condition ───────────────────────────────────────────
    test_condition_id: Optional[str] = Field(default=None, description="testcond:{doi_slug}:{seq}")
    tc_temperature_C: Optional[int] = Field(
        default=None, description="Reaction temperature from TestCondition node (°C)"
    )
    pressure_bar: Optional[float] = Field(default=None, ge=0.0)
    space_velocity: Optional[float] = Field(default=None, ge=0.0)
    space_velocity_type: Optional[str] = Field(default=None)

    # Feed composition (list of {species, mol_pct} dicts)
    feed_components: list[dict[str, Any]] = Field(
        default_factory=list,
        description="Feed gas components from FeedComposition node",
    )

    # ── Optional provenance (sample weights) ─────────────────────
    provenance_confidence: Optional[float] = Field(
        default=None, ge=0.0, le=1.0,
        description="Aggregate Provenance confidence for this Experiment",
    )

    # ── Version stamps (available as filter columns) ─────────────
    schema_version: Optional[str] = Field(default=None)
    canonicalization_version: Optional[str] = Field(default=None)
    extraction_version: Optional[str] = Field(default=None)
