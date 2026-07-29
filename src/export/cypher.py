"""Cypher query for ML_EXPORT — flat feature table.

Returns one row per Experiment with all numeric values in canonical
units.  Metal loadings are unpacked from role-typed edges and collected
as a list of dicts (processed in Python).  Provenance is optional.
Version stamps are included as filter columns.
"""

from __future__ import annotations

# ---------------------------------------------------------------------------
# Flat export query
#
# Relationships traversed:
#   (e:Experiment) -[:MEASURED_UNDER]-> (tc:TestCondition)
#   (e) -[:USES_CATALYST]-> (c:Catalyst)
#   (e) -[:REPORTED_IN]-> (p:Paper)
#   (c) -[:SUPPORTED_ON]-> (s:Support)
#   (c) -[:HAS_ACTIVE_METAL|HAS_PROMOTER|HAS_DOPANT]-> (el:Element)
#   (c) -[:PREPARED_BY]-> (pm:PreparationMethod)
#   (tc) -[:HAS_FEED]-> (f:FeedComposition)
#   (e) -[:HAS_PROVENANCE]-> (prov:Provenance)      [optional]
#
# Metal descriptions and feed component lists are built in Python
# post-processing (no APOC dependency).
# ---------------------------------------------------------------------------

EXPORT_ALL_EXPERIMENTS = """
MATCH (e:Experiment)
OPTIONAL MATCH (e)-[:MEASURED_UNDER]->(tc:TestCondition)
OPTIONAL MATCH (e)-[:USES_CATALYST]->(c:Catalyst)
OPTIONAL MATCH (e)-[:REPORTED_IN]->(p:Paper)
OPTIONAL MATCH (c)-[:SUPPORTED_ON]->(s:Support)
OPTIONAL MATCH (c)-[r:HAS_ACTIVE_METAL|HAS_PROMOTER|HAS_DOPANT]->(el:Element)
OPTIONAL MATCH (c)-[:PREPARED_BY]->(pm:PreparationMethod)
OPTIONAL MATCH (tc)-[:HAS_FEED]->(f:FeedComposition)
OPTIONAL MATCH (e)-[:HAS_PROVENANCE]->(prov:Provenance)

WITH e, tc, c, p, s, f, prov,
     collect(DISTINCT {
       element: el.symbol,
       role: type(r),
       loading_wt_pct: r.loading_wt_pct
     }) AS metals,
     collect(DISTINCT pm.method_family) AS prep_methods

RETURN
  e.id AS experiment_id,
  p.id AS paper_id,
  e.temperature_C AS experiment_temperature_C,
  e.conversion_pct AS conversion_pct,
  e.selectivity_pct AS selectivity_pct,
  e.yield_pct AS yield_pct,
  e.time_on_stream_h AS time_on_stream_h,
  c.id AS catalyst_id,
  c.canonical_name AS catalyst_name,
  s.canonical_name AS support_name,
  metals,
  prep_methods,
  tc.id AS test_condition_id,
  tc.temperature_C AS tc_temperature_C,
  tc.pressure_bar AS pressure_bar,
  tc.space_velocity AS space_velocity,
  tc.space_velocity_type AS space_velocity_type,
  f.components_json AS feed_components_json,
  prov.confidence AS provenance_confidence,
  e.schema_version AS schema_version,
  e.canonicalization_version AS canonicalization_version,
  e.extraction_version AS extraction_version

ORDER BY e.id
"""
