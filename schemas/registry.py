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

    # Semantic Scholar identifiers
    semantic_scholar_paper_id: Optional[str] = None
    semantic_scholar_corpus_id: Optional[int] = None
    mag_id: Optional[str] = None

    # Local file paths
    md_path: Optional[str] = Field(default=None, description="Path to pre-converted .md file")
    metadata_path: Optional[str] = Field(default=None, description="Path to Semantic Scholar JSON")

    # Publication metadata
    title: Optional[str] = None
    abstract: Optional[str] = None
    year: Optional[int] = None
    venue: Optional[str] = None
    citation_count: Optional[int] = None
    influential_citation_count: Optional[int] = None

    # Access metadata
    is_open_access: Optional[bool] = None
    open_access_status: Optional[str] = None
    open_access_url: Optional[str] = None
    license: Optional[str] = None

    # Authors
    authors: list[AuthorInfo] = Field(default_factory=list)
