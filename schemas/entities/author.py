"""Author node — global scope, keyed by Semantic Scholar authorId."""

from __future__ import annotations

from typing import Optional

from pydantic import BaseModel, Field

from ..provenance import ProvenancePointer


class Author(BaseModel):
    id: Optional[str] = Field(default=None, description="author:{semantic_scholar_authorId}")
    name: str
    semantic_scholar_id: str
    provenance_pointers: list[ProvenancePointer] = Field(default_factory=list)
