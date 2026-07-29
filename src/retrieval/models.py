"""Pydantic result models for RETRIEVAL_INTERFACE.

These are the typed outputs returned by the retrieval API — never raw
Neo4j records.  See docs/plan.md §RETRIEVAL_INTERFACE and
docs/architecture.md §Public API Surface.
"""

from __future__ import annotations

from typing import Literal, Optional

from pydantic import BaseModel, Field


class SearchProvenance(BaseModel):
    """Optional provenance info attached to a search result.

    Materialised from the ``Provenance`` sidecar node when available.
    """

    source_location: Optional[str] = Field(
        default=None,
        description="Byte-offset range, e.g. '{block_id}:[120..340)'",
    )
    confidence: Optional[float] = Field(default=None, ge=0.0, le=1.0)
    raw_value: Optional[str] = None
    raw_unit: Optional[str] = None
    field_name: Optional[str] = None


class StructuredResult(BaseModel):
    """A single experiment-level result from the structured (GraphRAG) path.

    Semantic match on Paper or TestCondition embeddings → Cypher traversal
    to Experiment nodes with joined catalyst, support, feed, and performance
    data.
    """

    experiment_id: str
    paper_id: str
    paper_title: Optional[str] = None
    doi_slug: Optional[str] = None

    # Catalyst information
    catalyst_id: Optional[str] = None
    catalyst_name: Optional[str] = None
    support_name: Optional[str] = None
    metals: Optional[str] = Field(
        default=None,
        description="Human-readable metal description, e.g. '5.0 wt% Pt (active)'",
    )

    # Test condition information
    test_condition_id: Optional[str] = None
    temperature_C: Optional[int] = None
    pressure_bar: Optional[float] = None
    space_velocity: Optional[float] = None
    space_velocity_type: Optional[str] = None
    feed_description: Optional[str] = None

    # Performance data
    conversion_pct: Optional[float] = None
    selectivity_pct: Optional[float] = None
    yield_pct: Optional[float] = None
    time_on_stream_h: Optional[float] = None

    # Match metadata
    score: float = Field(description="Cosine similarity score from vector search")
    match_source: Literal["paper", "testcondition"] = Field(
        description="Which embedding index produced this match"
    )
    provenance: Optional[SearchProvenance] = None


class NarrativeResult(BaseModel):
    """A text-chunk result from the narrative (traditional RAG) path.

    Semantic match on ParsedBlock embeddings, returning source text with
    section and paper metadata for downstream LLM context assembly.
    """

    block_id: str
    paper_id: str
    paper_title: Optional[str] = None
    section: str
    text: str = Field(description="Full text content of the matched block")
    score: float = Field(description="Cosine similarity score from vector search")
    provenance: Optional[SearchProvenance] = None


class SearchResponse(BaseModel):
    """Top-level response from the retrieval interface.

    Contains results from one or both retrieval paths depending on the
    query strategy selected by the router.
    """

    query: str = Field(description="Original natural-language query")
    strategy: Literal["structured", "narrative", "hybrid"] = Field(
        description="Which retrieval strategy was used"
    )
    structured_results: list[StructuredResult] = Field(
        default_factory=list,
        description="Results from the structured (GraphRAG) path",
    )
    narrative_results: list[NarrativeResult] = Field(
        default_factory=list,
        description="Results from the narrative (RAG) path",
    )
    wall_time_s: Optional[float] = Field(
        default=None, description="Total elapsed seconds"
    )
