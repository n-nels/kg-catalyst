"""RETRIEVAL_INTERFACE — dual-strategy semantic search over the knowledge graph.

Public API::

    from src.retrieval import RetrievalEngine

    engine = RetrievalEngine(driver, embed_fn=my_embed_fn)
    response = engine.search("Pt/TiO2 catalysts with >80% conversion")
"""

from .engine import RetrievalEngine
from .models import (
    NarrativeResult,
    SearchProvenance,
    SearchResponse,
    StructuredResult,
)
from .router import LLMRouter, route

__all__ = [
    # Engine
    "RetrievalEngine",
    # Models
    "SearchResponse",
    "StructuredResult",
    "NarrativeResult",
    "SearchProvenance",
    # Router
    "route",
    "LLMRouter",
]
