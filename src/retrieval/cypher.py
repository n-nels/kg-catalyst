"""Cypher queries for RETRIEVAL_INTERFACE.

Vector-search queries use Neo4j 5.x ``db.index.vector.queryNodes`` with
the vector indexes created by EMBEDDING_LAYER.  Traversal queries navigate
from matched nodes to Experiments with quantitative data.

Index names (created by ``EmbeddingRunner.ensure_indexes``):
  - ``paper_embedding``          on ``:Paper``
  - ``testcondition_embedding``  on ``:TestCondition``
  - ``parsedblock_embedding``    on ``:ParsedBlock``
  - ``catalyst_embedding``       on ``:Catalyst``
"""

from __future__ import annotations


# ---------------------------------------------------------------------------
# Structured path: Paper embedding → Experiments
# ---------------------------------------------------------------------------
#
# Relationships:
#   (p:Paper) <-[:REPORTED_IN]- (e:Experiment)
#   (e) -[:USES_CATALYST]-> (c:Catalyst)
#   (e) -[:MEASURED_UNDER]-> (tc:TestCondition)
#   (c) -[:SUPPORTED_ON]-> (s:Support)
#   (c) -[:HAS_ACTIVE_METAL|HAS_PROMOTER|HAS_DOPANT]-> (el:Element)
#   (tc) -[:HAS_FEED]-> (f:FeedComposition)
#   (e) -[:HAS_PROVENANCE]-> (prov:Provenance)
#
# Metal descriptions are built in Python post-processing rather than
# in Cypher to avoid the APOC dependency.

SEARCH_PAPER_EMBEDDING = """
CALL db.index.vector.queryNodes('paper_embedding', $top_k, $query_embedding)
YIELD node AS p, score

OPTIONAL MATCH (p)<-[:REPORTED_IN]-(e:Experiment)
OPTIONAL MATCH (e)-[:USES_CATALYST]->(c:Catalyst)
OPTIONAL MATCH (e)-[:MEASURED_UNDER]->(tc:TestCondition)
OPTIONAL MATCH (c)-[:SUPPORTED_ON]->(s:Support)
OPTIONAL MATCH (c)-[r:HAS_ACTIVE_METAL|HAS_PROMOTER|HAS_DOPANT]->(el:Element)
OPTIONAL MATCH (tc)-[:HAS_FEED]->(f:FeedComposition)
OPTIONAL MATCH (e)-[:HAS_PROVENANCE]->(prov:Provenance)

// Collect metal info per catalyst (flat list, joined in Python)
WITH p, e, c, tc, s, f, prov, score,
     collect(DISTINCT {
       element: el.symbol,
       role: type(r),
       loading_wt_pct: r.loading_wt_pct
     }) AS metals_list

RETURN
  e.id AS experiment_id,
  p.id AS paper_id,
  p.title AS paper_title,
  c.id AS catalyst_id,
  c.canonical_name AS catalyst_name,
  s.canonical_name AS support_name,
  metals_list,
  tc.id AS test_condition_id,
  tc.temperature_C AS temperature_C,
  tc.pressure_bar AS pressure_bar,
  tc.space_velocity AS space_velocity,
  tc.space_velocity_type AS space_velocity_type,
  f.components_json AS feed_components_json,
  e.conversion_pct AS conversion_pct,
  e.selectivity_pct AS selectivity_pct,
  e.yield_pct AS yield_pct,
  e.time_on_stream_h AS time_on_stream_h,
  score,
  prov.source_location AS provenance_source_location,
  prov.confidence AS provenance_confidence,
  prov.raw_value AS provenance_raw_value,
  prov.raw_unit AS provenance_raw_unit,
  prov.field_name AS provenance_field_name

ORDER BY score DESC
LIMIT $top_k
"""

# ---------------------------------------------------------------------------
# Structured path: TestCondition embedding → Experiments
# ---------------------------------------------------------------------------

SEARCH_TESTCONDITION_EMBEDDING = """
CALL db.index.vector.queryNodes('testcondition_embedding', $top_k, $query_embedding)
YIELD node AS tc, score

OPTIONAL MATCH (tc)<-[:MEASURED_UNDER]-(e:Experiment)
OPTIONAL MATCH (e)-[:USES_CATALYST]->(c:Catalyst)
OPTIONAL MATCH (e)-[:REPORTED_IN]->(p:Paper)
OPTIONAL MATCH (c)-[:SUPPORTED_ON]->(s:Support)
OPTIONAL MATCH (c)-[r:HAS_ACTIVE_METAL|HAS_PROMOTER|HAS_DOPANT]->(el:Element)
OPTIONAL MATCH (tc)-[:HAS_FEED]->(f:FeedComposition)
OPTIONAL MATCH (e)-[:HAS_PROVENANCE]->(prov:Provenance)

WITH p, e, c, tc, s, f, prov, score,
     collect(DISTINCT {
       element: el.symbol,
       role: type(r),
       loading_wt_pct: r.loading_wt_pct
     }) AS metals_list

RETURN
  e.id AS experiment_id,
  p.id AS paper_id,
  p.title AS paper_title,
  c.id AS catalyst_id,
  c.canonical_name AS catalyst_name,
  s.canonical_name AS support_name,
  metals_list,
  tc.id AS test_condition_id,
  tc.temperature_C AS temperature_C,
  tc.pressure_bar AS pressure_bar,
  tc.space_velocity AS space_velocity,
  tc.space_velocity_type AS space_velocity_type,
  f.components_json AS feed_components_json,
  e.conversion_pct AS conversion_pct,
  e.selectivity_pct AS selectivity_pct,
  e.yield_pct AS yield_pct,
  e.time_on_stream_h AS time_on_stream_h,
  score,
  prov.source_location AS provenance_source_location,
  prov.confidence AS provenance_confidence,
  prov.raw_value AS provenance_raw_value,
  prov.raw_unit AS provenance_raw_unit,
  prov.field_name AS provenance_field_name

ORDER BY score DESC
LIMIT $top_k
"""

# ---------------------------------------------------------------------------
# Narrative path: ParsedBlock embedding → text chunks
# ---------------------------------------------------------------------------

SEARCH_PARSEDBLOCK_EMBEDDING = """
CALL db.index.vector.queryNodes('parsedblock_embedding', $top_k, $query_embedding)
YIELD node AS b, score

OPTIONAL MATCH (b)<-[:HAS_BLOCK]-(p:Paper)

RETURN
  b.block_id AS block_id,
  b.text AS text,
  b.section AS section,
  p.id AS paper_id,
  p.title AS paper_title,
  score

ORDER BY score DESC
LIMIT $top_k
"""

# ---------------------------------------------------------------------------
# Direct graph lookup: element-level queries (no embedding needed)
# ---------------------------------------------------------------------------

LOOKUP_CATALYST_BY_ELEMENT = """
MATCH (c:Catalyst)-[r:HAS_ACTIVE_METAL|HAS_PROMOTER|HAS_DOPANT]->(el:Element {id: $element_id})
OPTIONAL MATCH (c)-[:SUPPORTED_ON]->(s:Support)
OPTIONAL MATCH (c)<-[:USES_CATALYST]-(e:Experiment)
OPTIONAL MATCH (e)-[:MEASURED_UNDER]->(tc:TestCondition)
OPTIONAL MATCH (e)-[:REPORTED_IN]->(p:Paper)

RETURN
  c.id AS catalyst_id,
  c.canonical_name AS catalyst_name,
  s.canonical_name AS support_name,
  type(r) AS metal_role,
  el.symbol AS element_symbol,
  r.loading_wt_pct AS loading_wt_pct,
  e.id AS experiment_id,
  e.conversion_pct AS conversion_pct,
  e.selectivity_pct AS selectivity_pct,
  tc.temperature_C AS temperature_C,
  p.id AS paper_id,
  p.title AS paper_title

ORDER BY e.conversion_pct DESC
LIMIT $top_k
"""
