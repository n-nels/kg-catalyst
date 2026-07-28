"""Text composition functions for EMBEDDING_LAYER.

Each function accepts plain data (dicts from Cypher results) and returns a
string ready for embedding.  No Neo4j dependency; the orchestrator in
embed.py handles data fetching.
"""

from __future__ import annotations

import json
from typing import Any, Optional


# ---------------------------------------------------------------------------
# Paper text
# ---------------------------------------------------------------------------

def compose_paper_text(
    paper: dict[str, Any],
    first_block_text: Optional[str] = None,
) -> str:
    """Compose embedding text for a Paper node.

    Uses title + abstract.  Falls back to first-section text when abstract
    is null or empty.
    """
    title = paper.get("title") or ""
    abstract = paper.get("abstract") or ""

    if abstract.strip():
        return f"{title}\n\n{abstract}"

    if first_block_text and first_block_text.strip():
        return f"{title}\n\n{first_block_text}"

    # Title-only fallback
    return title


# ---------------------------------------------------------------------------
# TestCondition narrative summary
# ---------------------------------------------------------------------------

def compose_testcondition_text(
    tc: dict[str, Any],
    catalyst: Optional[dict[str, Any]] = None,
    feed: Optional[dict[str, Any]] = None,
) -> str:
    """Compose a narrative summary for a TestCondition node.

    Assembles a human-readable description from linked entities: catalyst
    name, support, metals, temperature, pressure, space velocity, and feed.
    """
    parts: list[str] = []

    # Catalyst + support
    catalyst_name = None
    if catalyst:
        catalyst_name = catalyst.get("catalyst_name")
        if catalyst_name:
            parts.append(catalyst_name)

    support_name = None
    if catalyst:
        support_name = catalyst.get("support_name")
        if support_name:
            if catalyst_name:
                parts[-1] = f"{catalyst_name} on {support_name}"
            else:
                parts.append(f"Catalyst on {support_name}")

    # Metals
    if catalyst:
        metals = catalyst.get("metals") or []
        if metals:
            metal_descs = []
            for m in metals:
                elem = m.get("element", "?")
                role = m.get("role", "active")
                loading = m.get("loading_wt_pct")
                if loading is not None:
                    metal_descs.append(f"{loading:.1f} wt% {elem} ({role})")
                else:
                    metal_descs.append(f"{elem} ({role})")
            parts.append("metals: " + ", ".join(metal_descs))

    # Conditions
    temp = tc.get("temperature_C")
    if temp is not None:
        parts.append(f"temperature {temp}°C")

    pressure = tc.get("pressure_bar")
    if pressure is not None:
        parts.append(f"pressure {pressure} bar")

    sv = tc.get("space_velocity")
    sv_type = tc.get("space_velocity_type")
    if sv is not None:
        sv_label = sv_type or "space velocity"
        parts.append(f"{sv_label} {sv}")

    # Feed composition
    if feed:
        components_json = feed.get("components_json")
        if components_json:
            try:
                components = json.loads(components_json)
                feed_parts = []
                for c in components:
                    species = c.get("species", "?")
                    mol_pct = c.get("mol_pct")
                    if mol_pct is not None:
                        feed_parts.append(f"{species} {mol_pct:.1f}%")
                    else:
                        feed_parts.append(species)
                if feed_parts:
                    parts.append("feed: " + ", ".join(feed_parts))
            except (json.JSONDecodeError, TypeError):
                pass

    return "; ".join(parts) if parts else "Test condition"


# ---------------------------------------------------------------------------
# ParsedBlock text
# ---------------------------------------------------------------------------

def compose_parsedblock_text(block: dict[str, Any]) -> str:
    """Return the text content of a ParsedBlock for embedding.

    The block text is embedded as-is; section metadata is not prepended
    to keep the embedding focused on domain content.
    """
    return block.get("text", "")


# ---------------------------------------------------------------------------
# Catalyst compositional text
# ---------------------------------------------------------------------------

def compose_catalyst_text(catalyst: dict[str, Any]) -> str:
    """Compose embedding text for a Catalyst node.

    Uses role-typed metal edges + SUPPORTED_ON to build a compositional
    description suitable for semantic search over catalyst space.
    """
    parts: list[str] = []

    name = catalyst.get("canonical_name")
    if name:
        parts.append(name)

    support_name = catalyst.get("support_name")
    if support_name:
        parts.append(f"supported on {support_name}")

    metals = catalyst.get("metals") or []
    if metals:
        metal_descs = []
        for m in metals:
            elem = m.get("element", "?")
            role = m.get("role", "active")
            loading = m.get("loading_wt_pct")
            if loading is not None:
                metal_descs.append(f"{loading:.1f} wt% {role} {elem}")
            else:
                metal_descs.append(f"{role} {elem}")
        parts.append("composition: " + ", ".join(metal_descs))

    return "; ".join(parts) if parts else "Catalyst"
