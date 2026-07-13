"""Paper node — global scope, keyed by DOI."""

from __future__ import annotations

from typing import Optional

from pydantic import BaseModel, Field


class Paper(BaseModel):
    id: str = Field(description="paper:{doi_slug}")
    doi: str
    title: str
    abstract: Optional[str] = None
    year: Optional[int] = None
    semantic_scholar_id: Optional[str] = None
    corpus_id: Optional[str] = None
    is_open_access: Optional[bool] = None
    authors: list[str] = Field(
        default_factory=list,
        description="List of author node IDs (author:{s2_id})",
    )
