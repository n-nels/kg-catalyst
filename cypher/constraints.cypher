// Neo4j 5.x uniqueness constraints — one per node label.
// Run these before GRAPH_LOADING to enforce id uniqueness.

CREATE CONSTRAINT paper_id_unique IF NOT EXISTS
FOR (p:Paper) REQUIRE p.id IS UNIQUE;

CREATE CONSTRAINT author_id_unique IF NOT EXISTS
FOR (a:Author) REQUIRE a.id IS UNIQUE;

CREATE CONSTRAINT element_id_unique IF NOT EXISTS
FOR (e:Element) REQUIRE e.id IS UNIQUE;

CREATE CONSTRAINT support_id_unique IF NOT EXISTS
FOR (s:Support) REQUIRE s.id IS UNIQUE;

CREATE CONSTRAINT feed_id_unique IF NOT EXISTS
FOR (f:FeedComposition) REQUIRE f.id IS UNIQUE;

CREATE CONSTRAINT prep_id_unique IF NOT EXISTS
FOR (p:PreparationMethod) REQUIRE p.id IS UNIQUE;

CREATE CONSTRAINT catalyst_id_unique IF NOT EXISTS
FOR (c:Catalyst) REQUIRE c.id IS UNIQUE;

CREATE CONSTRAINT reactor_id_unique IF NOT EXISTS
FOR (r:Reactor) REQUIRE r.id IS UNIQUE;

CREATE CONSTRAINT testcond_id_unique IF NOT EXISTS
FOR (tc:TestCondition) REQUIRE tc.id IS UNIQUE;

CREATE CONSTRAINT experiment_id_unique IF NOT EXISTS
FOR (e:Experiment) REQUIRE e.id IS UNIQUE;

CREATE CONSTRAINT char_id_unique IF NOT EXISTS
FOR (c:Characterization) REQUIRE c.id IS UNIQUE;

CREATE CONSTRAINT provenance_id_unique IF NOT EXISTS
FOR (p:Provenance) REQUIRE p.id IS UNIQUE;

CREATE CONSTRAINT parsed_block_id_unique IF NOT EXISTS
FOR (pb:ParsedBlock) REQUIRE pb.id IS UNIQUE;
