"""Author node — global scope, keyed by Semantic Scholar authorId."""

from __future__ import annotations

from pydantic import BaseModel, Field


class Author(BaseModel):
    id: str = Field(description="author:{semantic_scholar_authorId}")
    name: str
    semantic_scholar_id: str
