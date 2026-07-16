"""Paper node — global scope, keyed by DOI."""

from __future__ import annotations

from typing import Optional

from pydantic import BaseModel, Field

from ..provenance import ProvenancePointer


class Paper(BaseModel):
    id: Optional[str] = Field(default=None, description="paper:{doi_slug}")
    doi: str
    title: str
    abstract: Optional[str] = None
    year: Optional[int] = None

    # Semantic Scholar identifiers
    semantic_scholar_paper_id: Optional[str] = None
    semantic_scholar_corpus_id: Optional[int] = None
    mag_id: Optional[str] = None

    # Publication metadata
    venue: Optional[str] = None
    citation_count: Optional[int] = None
    influential_citation_count: Optional[int] = None

    # Access metadata
    is_open_access: Optional[bool] = None
    open_access_status: Optional[str] = None
    open_access_url: Optional[str] = None
    license: Optional[str] = None

    # Graph edges
    authors: list[str] = Field(
        default_factory=list,
        description="List of author node IDs (author:{s2_id})",
    )
    provenance_pointers: list[ProvenancePointer] = Field(default_factory=list)
