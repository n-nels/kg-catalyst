"""Cypher queries for EMBEDDING_LAYER.

Fetch queries retrieve node data needed to compose embedding text.
Set queries write embedding vectors back onto existing nodes.
"""

from __future__ import annotations


# ---------------------------------------------------------------------------
# Fetch queries — return plain dicts for easy testing
# ---------------------------------------------------------------------------

FETCH_PAPER = """
MATCH (p:Paper {id: $paper_id})
RETURN p.id AS id, p.title AS title, p.abstract AS abstract
"""

FETCH_FIRST_BLOCK = """
MATCH (p:Paper {id: $paper_id})-[:HAS_BLOCK]->(b:ParsedBlock)
RETURN b.text AS text
ORDER BY b.seq
LIMIT 1
"""

FETCH_TEST_CONDITIONS = """
MATCH (tc:TestCondition {paper_id: $paper_id})
RETURN tc.id AS id, tc.paper_id AS paper_id,
       tc.temperature_C AS temperature_C,
       tc.pressure_bar AS pressure_bar,
       tc.space_velocity AS space_velocity,
       tc.space_velocity_type AS space_velocity_type,
       tc.feed_id AS feed_id
"""

FETCH_TEST_CONDITION_CATALYST = """
MATCH (tc:TestCondition {id: $tc_id})-[:REPORTED_IN]->(e:Experiment)
       -[:USES_CATALYST]->(c:Catalyst)
RETURN c.id AS catalyst_id, c.canonical_name AS catalyst_name
LIMIT 1
"""

FETCH_TEST_CONDITION_FEED = """
MATCH (tc:TestCondition {id: $tc_id})-[:HAS_FEED]->(f:FeedComposition)
RETURN f.id AS feed_id, f.components_json AS components_json
"""

FETCH_PARSED_BLOCKS = """
MATCH (p:Paper {id: $paper_id})-[:HAS_BLOCK]->(b:ParsedBlock)
RETURN b.block_id AS block_id, b.section AS section, b.text AS text
ORDER BY b.seq
"""

FETCH_CATALYSTS_WITH_METALS = """
MATCH (c:Catalyst)
OPTIONAL MATCH (c)-[r:HAS_ACTIVE_METAL|HAS_PROMOTER|HAS_DOPANT]->(e:Element)
OPTIONAL MATCH (c)-[:SUPPORTED_ON]->(s:Support)
RETURN c.id AS id, c.canonical_name AS canonical_name,
       s.id AS support_id, s.canonical_name AS support_name,
       collect({element: e.symbol, role: type(r),
                loading_wt_pct: r.loading_wt_pct}) AS metals
"""

# ---------------------------------------------------------------------------
# Set queries — write embedding vectors onto existing nodes
# ---------------------------------------------------------------------------

SET_PAPER_EMBEDDING = """
MATCH (n:Paper {id: $id})
SET n.embedding = $embedding
SET n.embedding_model = $embedding_model
SET n.embedding_version = $embedding_version
"""

SET_TEST_CONDITION_EMBEDDING = """
MATCH (n:TestCondition {id: $id})
SET n.embedding = $embedding
SET n.embedding_model = $embedding_model
SET n.embedding_version = $embedding_version
"""

SET_PARSED_BLOCK_EMBEDDING = """
MATCH (n:ParsedBlock {block_id: $id})
SET n.embedding = $embedding
SET n.embedding_model = $embedding_model
SET n.embedding_version = $embedding_version
"""

SET_CATALYST_EMBEDDING = """
MATCH (n:Catalyst {id: $id})
SET n.embedding = $embedding
SET n.embedding_model = $embedding_model
SET n.embedding_version = $embedding_version
"""

# ---------------------------------------------------------------------------
# Vector index management
# ---------------------------------------------------------------------------

CREATE_VECTOR_INDEX = """
CREATE VECTOR INDEX $index_name IF NOT EXISTS
FOR (n:$node_label) ON (n.embedding)
OPTIONS {indexConfig: {
  `vector.dimensions`: $dimensions,
  `vector.similarity_function`: 'cosine'
}}
"""

DROP_VECTOR_INDEX = """
DROP INDEX $index_name IF EXISTS
"""
