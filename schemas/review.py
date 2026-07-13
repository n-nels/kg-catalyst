"""Review queue entry — items flagged for human review during VALIDATION_QC.

Append-only to data/registry/review_queue.jsonl.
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
