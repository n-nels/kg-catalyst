"""Query router — selects retrieval strategy based on query characteristics.

Provides two router implementations:

1. **Heuristic** (:func:`route`): regex + keyword matching. Fast, deterministic,
   no external dependencies.  Suitable as a default fallback.

2. **LLM** (:class:`LLMRouter`): uses LiteLLM to classify queries semantically.
   Better at understanding nuance and ambiguous phrasing.  Injectable as
   ``route_fn`` into :class:`~src.retrieval.engine.RetrievalEngine`.

Usage::

    # Heuristic (default)
    from src.retrieval.router import route
    strategy = route("Pt/TiO2 with >80% conversion")

    # LLM-based
    from src.retrieval.router import LLMRouter
    router = LLMRouter()
    strategy = router.route("explain the deactivation mechanism")
"""

from __future__ import annotations

import logging
import re
from typing import Any, Literal

logger = logging.getLogger(__name__)

Strategy = Literal["structured", "narrative", "hybrid"]

# ---------------------------------------------------------------------------
# Quantitative patterns — presence suggests structured path
# ---------------------------------------------------------------------------

_QUANTITATIVE_RE = re.compile(
    r"""
    # Comparison operators
    [><]=? | \b(between|above|below|over|under|exceeding
             |less\s+than|more\s+than|greater\s+than
             |at\s+least|at\s+most)\b
    |
    # Numbers followed by units
    \d+\s*(°C|C|celsius|bar|atm|h|hr|hours?|min|s|%|percent
           |ghsv|whsv|ml/min|gcat)
    |
    # Percentages
    \d+(\.\d+)?\s*%
    |
    # Number ranges
    \d+\s*[-–to]+\s*\d+
    """,
    re.IGNORECASE | re.VERBOSE,
)

# ---------------------------------------------------------------------------
# Catalyst/element name pattern — e.g., "Pt/TiO2", "5%Pt/CeO2"
# ---------------------------------------------------------------------------

_CATALYST_PATTERN = re.compile(r"\d*\.?\d*\s*%\s*[A-Z][a-z]?/[A-Za-z0-9]+")

# ---------------------------------------------------------------------------
# Word-boundary regex for short keywords (≤3 chars) to avoid substring
# false positives, e.g. "ni" in "mechanism", "cr" in "describe".
# ---------------------------------------------------------------------------

_STRUCTURED_SHORT_RE = re.compile(
    r"\b(?:pt|pd|rh|ru|ir|au|ag|cu|fe|co|ni|mn|ce|zr|ti|v|w|mo|cr|sn|ga|in"
    r"|la|pr|nd|sm|eu|gd|tb|dy|ho|er|yb|no|n2|scr)\b",
    re.IGNORECASE,
)

# ---------------------------------------------------------------------------
# Structured keywords (multi-word / longer phrases, safe for substring match)
# ---------------------------------------------------------------------------

_STRUCTURED_PHRASES: set[str] = {
    # Performance
    "conversion", "selectivity", "yield", "activity", "performance",
    "turnover", "rate", "stability", "deactivation", "lifetime",
    # Catalyst
    "catalyst", "catalysts", "catalytic", "metal", "metals",
    "active", "promoter", "dopant", "loading", "weight",
    # Support
    "support", "supported", "carrier",
    # Conditions
    "temperature", "pressure", "space velocity", "ghsv", "whsv",
    "feed", "feedstock", "reactant",
    # Oxide / support names (long enough to be safe)
    "tio2", "al2o3", "sio2", "ceo2", "zro2", "zsm-5", "zeolite",
    # SCR-specific
    "h2-scr", "denox", "nox", "nh3",
    "hydrogen", "selective", "reduction",
}

# ---------------------------------------------------------------------------
# Narrative keywords — all safe for substring match (≥3 chars, distinct)
# ---------------------------------------------------------------------------

_NARRATIVE_PHRASES: set[str] = {
    "mechanism", "kinetics", "pathway", "step", "intermediate",
    "describe", "explain", "summarize", "overview", "background",
    "how", "why", "what is", "what are", "tell me about",
    "method", "preparation", "synthesis", "characterization",
    "xrd", "bet", "tem", "sem", "xps", "tpr", "tpd", "drifts",
    "spectroscopy", "microscopy", "diffraction",
    "discussion", "conclusion", "introduction",
}


def route(query: str) -> Strategy:
    """Classify a natural-language query into a retrieval strategy.

    Args:
        query: The user's natural-language query.

    Returns:
        One of ``"structured"``, ``"narrative"``, or ``"hybrid"``.
    """
    q = query.strip()
    if not q:
        return "hybrid"

    has_quantitative = bool(_QUANTITATIVE_RE.search(q))
    has_catalyst_pattern = bool(_CATALYST_PATTERN.search(q))

    q_lower = q.lower()

    # Structured: short element/compound symbols via word-boundary regex
    has_structured_short = bool(_STRUCTURED_SHORT_RE.search(q))
    # Structured: longer phrases via substring
    has_structured_phrase = any(kw in q_lower for kw in _STRUCTURED_PHRASES)
    has_structured_kw = has_structured_short or has_structured_phrase

    # Narrative
    has_narrative_kw = any(kw in q_lower for kw in _NARRATIVE_PHRASES)

    # Decision logic
    # 1. Quantitative or catalyst pattern → structured
    if has_quantitative or has_catalyst_pattern:
        return "structured"

    # 2. Strong narrative signal with no structured signal → narrative
    if has_narrative_kw and not has_structured_kw:
        return "narrative"

    # 3. Both signals → hybrid
    if has_narrative_kw and has_structured_kw:
        return "hybrid"

    # 4. Structured keywords alone → structured
    if has_structured_kw:
        return "structured"

    # 5. Default → hybrid
    return "hybrid"


# ---------------------------------------------------------------------------
# LLM-based router
# ---------------------------------------------------------------------------

_CLASSIFY_SYSTEM_PROMPT = """\
You are a query classifier for a catalysis knowledge graph. Your job is to
determine which retrieval strategy best answers the user's question.

Respond with a JSON object containing a single key "strategy" and one of
these three string values:

  "structured"  — The user is asking for specific quantitative data:
                  catalyst compositions, metal loadings, supports,
                  temperatures, conversions, selectivities, yields,
                  space velocities, or comparisons involving numbers.
                  Examples: "Pt/TiO2 with >80% conversion",
                  "catalysts above 400°C", "what is the activity of Pd/CeO2".

  "narrative"   — The user is asking an open-ended, explanatory, or
                  descriptive question: mechanisms, kinetics, reaction
                  pathways, synthesis methods, characterization, or
                  general background.  Examples: "explain the mechanism",
                  "how does hydrogen reduce NOx", "describe the preparation".

  "hybrid"      — The query has both structured and narrative elements,
                  or it is too generic to classify confidently.
                  Examples: "catalysts for H2-SCR", "tell me about
                  platinum catalysts".

Rules:
- Quantitative patterns (numbers, units, >/<, comparisons) strongly
  suggest "structured".
- Catalyst formulas like "Pt/TiO2" or "5%Pd/CeO2" strongly suggest
  "structured".
- Words like "mechanism", "explain", "describe", "how", "why" strongly
  suggest "narrative".
- Element symbols alone (Pt, Pd, Rh, etc.) suggest "structured" only if
  the query is about catalyst performance.  If they appear in a
  general-knowledge question, prefer "hybrid".
- If uncertain, return "hybrid".
"""


class LLMRouter:
    """LLM-based query router using LiteLLM.

    Wraps :class:`~src.extraction.llm_client.LLMClient` with a
    classification prompt that classifies queries into ``"structured"``,
    ``"narrative"``, or ``"hybrid"``.

    Args:
        config: Optional :class:`~src.extraction.llm_client.LLMConfig`.
            Defaults to ``LLMConfig()`` (``openai/gpt-4o``).
        fallback_fn: Optional fallback callable used when the LLM response
            is invalid or an error occurs.  Defaults to :func:`route`
            (the heuristic router).

    Usage::

        router = LLMRouter()
        strategy = router.route("explain the deactivation mechanism")
        # → "narrative"
    """

    def __init__(
        self,
        config: Any | None = None,
        fallback_fn: Any | None = None,
    ) -> None:
        self._config = config
        self._client: Any = None  # lazily created in route()
        self._fallback = fallback_fn or route

    def route(self, query: str) -> Strategy:
        """Classify *query* via the LLM, falling back on error.

        Args:
            query: The user's natural-language query.

        Returns:
            One of ``"structured"``, ``"narrative"``, or ``"hybrid"``.
        """
        q = query.strip()
        if not q:
            return "hybrid"

        try:
            if self._client is None:
                from src.extraction.llm_client import LLMClient, LLMConfig

                self._client = LLMClient(self._config or LLMConfig())
            result = self._client.chat_json(_CLASSIFY_SYSTEM_PROMPT, q)
            strategy = result.get("strategy")
            if strategy not in ("structured", "narrative", "hybrid"):
                logger.warning(
                    "LLM returned invalid strategy %r — falling back", strategy
                )
                return self._fallback(q)
            return strategy  # type: ignore[return-value]
        except Exception:
            logger.exception("LLM routing failed — falling back to heuristic")
            return self._fallback(q)
