"""Review queue and resolution log entries.

ReviewQueueEntry: items flagged for human review during VALIDATION_QC.
ResolutionLogEntry: append-only dedup log from ENTITY_RESOLUTION.

Append-only to data/registry/review_queue.jsonl and
data/registry/resolution_log.jsonl respectively.
"""

from __future__ import annotations

from typing import Literal, Optional

from pydantic import BaseModel, Field


class ReviewQueueEntry(BaseModel):
    """A single item queued for human review."""

    paper_id: str
    node_id: str = Field(description="ID of the node needing review")
    node_type: str = Field(description="Entity type, e.g. 'Experiment', 'Catalyst'")
    reason: Literal[
        "extraction_failed",
        "ambiguous",
        "low_confidence",
        "range_check_failed",
        "coherence_check_failed",
        "completeness_check_failed",
    ]
    field_name: Optional[str] = Field(default=None, description="Specific property triggering review")
    detail: Optional[str] = Field(default=None, description="Human-readable explanation")
    confidence: Optional[float] = Field(default=None, ge=0.0, le=1.0)
    status: Literal["pending", "reviewed", "accepted", "rejected"] = "pending"


class ResolutionLogEntry(BaseModel):
    """Single entry in data/registry/resolution_log.jsonl.

    Records a dedup merge decision made during ENTITY_RESOLUTION.
    Distinct from ResolutionDecision (graphs.py) which is per-paper inline;
    this is the cross-paper append-only log.
    """

    paper_id: str
    original_id: str
    canonical_id: str
    method: str = Field(description="exact, fuzzy, manual")
    confidence: float = Field(ge=0.0, le=1.0)
    timestamp: str = Field(description="ISO-8601 timestamp")
