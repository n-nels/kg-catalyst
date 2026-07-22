"""Cypher fetch queries for VALIDATION_QC.

Each query returns structured records that check functions validate.
"""

from __future__ import annotations


# ---------------------------------------------------------------------------
# Fetch queries — return plain dicts for easy testing
# ---------------------------------------------------------------------------

FETCH_CATALYSTS_WITH_METALS = """
MATCH (c:Catalyst)
OPTIONAL MATCH (c)-[r:HAS_ACTIVE_METAL|HAS_PROMOTER|HAS_DOPANT]->(e:Element)
RETURN c.id AS id, c.canonical_name AS canonical_name,
       c.support_id AS support_id, c.dispersion AS dispersion,
       collect({element: e.symbol, role: type(r),
                loading_wt_pct: r.loading_wt_pct}) AS metals
"""

FETCH_CATALYSTS_SUPPORTED_ON = """
MATCH (c:Catalyst)
OPTIONAL MATCH (c)-[:SUPPORTED_ON]->(s:Support)
RETURN c.id AS id, c.canonical_name AS canonical_name,
       s.id AS support_id
"""

FETCH_EXPERIMENTS = """
MATCH (e:Experiment)
RETURN e.id AS id, e.paper_id AS paper_id,
       e.temperature_C AS temperature_C,
       e.conversion_pct AS conversion_pct,
       e.selectivity_pct AS selectivity_pct,
       e.yield_pct AS yield_pct,
       e.time_on_stream_h AS time_on_stream_h,
       e.test_condition_id AS test_condition_id,
       e.catalyst_id AS catalyst_id
"""

FETCH_TEST_CONDITIONS = """
MATCH (tc:TestCondition)
OPTIONAL MATCH (tc)-[:HAS_FEED]->(f:FeedComposition)
RETURN tc.id AS id, tc.paper_id AS paper_id,
       tc.temperature_C AS temperature_C,
       tc.pressure_bar AS pressure_bar,
       tc.space_velocity AS space_velocity,
       tc.space_velocity_type AS space_velocity_type,
       tc.feed_id AS feed_id,
       f.components_json AS components_json
"""

FETCH_PROVENANCE = """
MATCH (n)-[:HAS_PROVENANCE]->(p:Provenance)
RETURN p.id AS id, p.parent_id AS parent_id,
       p.confidence AS confidence, p.status AS status,
       labels(n)[0] AS parent_type
"""

FETCH_FACT_NODES = """
MATCH (n:Catalyst|Support|FeedComposition|PreparationMethod|
       Reactor|TestCondition|Experiment|Characterization)
OPTIONAL MATCH (n)-[:HAS_PROVENANCE]->(p:Provenance)
RETURN n.id AS id, labels(n)[0] AS label,
       p.id AS provenance_id
"""

FETCH_VERSION_STAMPS = """
MATCH (n)
WHERE n.schema_version IS NOT NULL
RETURN DISTINCT labels(n)[0] AS label,
       n.schema_version AS schema_version,
       n.canonicalization_version AS canonicalization_version,
       n.extraction_version AS extraction_version
"""
