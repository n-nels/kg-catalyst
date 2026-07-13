"""Paper registry entry — output of CORPUS_INGESTION.

One line per paper in data/registry/papers.jsonl.
"""

from __future__ import annotations

from typing import Optional

from pydantic import BaseModel, Field


class AuthorInfo(BaseModel):
    """Author info extracted from Semantic Scholar metadata."""

    name: str
    semantic_scholar_id: str


class PaperRegistryEntry(BaseModel):
    """Anchor record for a paper, linking DOI to Semantic Scholar metadata and local paths."""

    doi: str
    paper_id: str = Field(description="paper:{doi_slug}")
    semantic_scholar_id: Optional[str] = None
    corpus_id: Optional[str] = None
    md_path: Optional[str] = Field(default=None, description="Path to pre-converted .md file")
    metadata_path: Optional[str] = Field(default=None, description="Path to Semantic Scholar JSON")
    title: Optional[str] = None
    abstract: Optional[str] = None
    year: Optional[int] = None
    is_open_access: Optional[bool] = None
    authors: list[AuthorInfo] = Field(default_factory=list)
