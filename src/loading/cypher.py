"""Cypher query templates for idempotent graph loading.

All node MERGEs are keyed on ``{id: $id}`` with per-label uniqueness
constraints (see ``cypher/constraints.cypher``).  Properties are set via
``SET n += $props`` so that re-loading overwrites existing values while
leaving any extra properties untouched.

Edge MERGEs use ``MATCH``/``MERGE`` on the pair of node IDs plus a
relationship-type filter to avoid duplicates.
"""

from __future__ import annotations

import pathlib
from typing import Any

import yaml

# ---------------------------------------------------------------------------
# Element vocabulary loader
# ---------------------------------------------------------------------------

_VOCAB_PATH = pathlib.Path(__file__).resolve().parents[2] / "vocab" / "elements.yaml"


def load_element_vocab() -> dict[str, dict[str, Any]]:
    """Load vocab/elements.yaml → ``{symbol_lower: {symbol, name, atomic_number}}``."""
    with open(_VOCAB_PATH, encoding="utf-8") as fh:
        data = yaml.safe_load(fh)
    return {
        e["symbol"].lower(): {
            "symbol": e["symbol"],
            "name": e["name"],
            "atomic_number": e["atomic_number"],
        }
        for e in data["elements"]
    }


# ---------------------------------------------------------------------------
# Node MERGE templates
# ---------------------------------------------------------------------------

MERGE_ELEMENT = """
MERGE (n:Element {id: $id})
SET n += $props
"""

MERGE_PAPER = """
MERGE (n:Paper {id: $id})
SET n += $props
"""

MERGE_PARSED_BLOCK = """
MERGE (n:ParsedBlock {id: $id})
SET n += $props
"""

MERGE_SUPPORT = """
MERGE (n:Support {id: $id})
SET n += $props
"""

MERGE_FEED = """
MERGE (n:FeedComposition {id: $id})
SET n += $props
"""

MERGE_PREP = """
MERGE (n:PreparationMethod {id: $id})
SET n += $props
"""

MERGE_CATALYST = """
MERGE (n:Catalyst {id: $id})
SET n += $props
"""

MERGE_REACTOR = """
MERGE (n:Reactor {id: $id})
SET n += $props
"""

MERGE_TESTCOND = """
MERGE (n:TestCondition {id: $id})
SET n += $props
"""

MERGE_EXPERIMENT = """
MERGE (n:Experiment {id: $id})
SET n += $props
"""

MERGE_CHARACTERIZATION = """
MERGE (n:Characterization {id: $id})
SET n += $props
"""

MERGE_PROVENANCE = """
MERGE (n:Provenance {id: $id})
SET n += $props
"""

MERGE_AUTHOR = """
MERGE (n:Author {id: $id})
SET n += $props
"""

# ---------------------------------------------------------------------------
# Edge MERGE templates
#
# Pattern: MATCH src WHERE src.id = $src_id
#          MATCH dst WHERE dst.id = $dst_id
#          MERGE (src)-[r:TYPE]->(dst)
#          SET r += $props       (if edge has properties)
# ---------------------------------------------------------------------------

# Paper ↔ Author
EDGE_WROTE = """
MATCH (src:Paper {id: $src_id})
MATCH (dst:Author {id: $dst_id})
MERGE (dst)-[r:WROTE]->(src)
"""

# Paper → ParsedBlock
EDGE_HAS_BLOCK = """
MATCH (src:Paper {id: $src_id})
MATCH (dst:ParsedBlock {id: $dst_id})
MERGE (src)-[r:HAS_BLOCK]->(dst)
SET r.seq = $seq
"""

# Catalyst → Element  (role-typed metal edges)
EDGE_HAS_METAL = """
MATCH (src:Catalyst {id: $src_id})
MATCH (dst:Element {id: $dst_id})
MERGE (src)-[r:__EDGE_LABEL__]->(dst)
SET r.loading_wt_pct = $loading_wt_pct
"""

# Catalyst → Support
EDGE_SUPPORTED_ON = """
MATCH (src:Catalyst {id: $src_id})
MATCH (dst:Support {id: $dst_id})
MERGE (src)-[r:SUPPORTED_ON]->(dst)
"""

# Catalyst → PreparationMethod
EDGE_PREPARED_BY = """
MATCH (src:Catalyst {id: $src_id})
MATCH (dst:PreparationMethod {id: $dst_id})
MERGE (src)-[r:PREPARED_BY]->(dst)
"""

# Experiment → Catalyst
EDGE_USES_CATALYST = """
MATCH (src:Experiment {id: $src_id})
MATCH (dst:Catalyst {id: $dst_id})
MERGE (src)-[r:USES_CATALYST]->(dst)
"""

# Experiment → TestCondition
EDGE_MEASURED_UNDER = """
MATCH (src:Experiment {id: $src_id})
MATCH (dst:TestCondition {id: $dst_id})
MERGE (src)-[r:MEASURED_UNDER]->(dst)
"""

# Experiment/TestCondition/Reactor/Characterization → Paper
EDGE_REPORTED_IN = """
MATCH (src:{src_label} {id: $src_id})
MATCH (dst:Paper {id: $dst_id})
MERGE (src)-[r:REPORTED_IN]->(dst)
"""

# TestCondition → FeedComposition
EDGE_HAS_FEED = """
MATCH (src:TestCondition {id: $src_id})
MATCH (dst:FeedComposition {id: $dst_id})
MERGE (src)-[r:HAS_FEED]->(dst)
"""

# TestCondition → Reactor
EDGE_TESTED_IN = """
MATCH (src:TestCondition {id: $src_id})
MATCH (dst:Reactor {id: $dst_id})
MERGE (src)-[r:TESTED_IN]->(dst)
"""

# Any node → Provenance
EDGE_HAS_PROVENANCE = """
MATCH (src:{src_label} {id: $src_id})
MATCH (dst:Provenance {id: $dst_id})
MERGE (src)-[r:HAS_PROVENANCE]->(dst)
"""

# ---------------------------------------------------------------------------
# Metal role → edge label mapping
# ---------------------------------------------------------------------------

ROLE_EDGE_LABEL: dict[str, str] = {
    "active": "HAS_ACTIVE_METAL",
    "promoter": "HAS_PROMOTER",
    "dopant": "HAS_DOPANT",
}
