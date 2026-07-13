// Neo4j 5.x indexes — composite and full-text for query performance.

// --- Lookup indexes (property-based queries) ---

CREATE INDEX paper_doi IF NOT EXISTS
FOR (p:Paper) ON (p.doi);

CREATE INDEX paper_year IF NOT EXISTS
FOR (p:Paper) ON (p.year);

CREATE INDEX author_name IF NOT EXISTS
FOR (a:Author) ON (a.name);

CREATE INDEX catalyst_support IF NOT EXISTS
FOR (c:Catalyst) ON (c.support_id);

CREATE INDEX catalyst_composition_hash IF NOT EXISTS
FOR (c:Catalyst) ON (c.composition_hash);

CREATE INDEX experiment_paper IF NOT EXISTS
FOR (e:Experiment) ON (e.paper_id);

CREATE INDEX experiment_catalyst IF NOT EXISTS
FOR (e:Experiment) ON (e.catalyst_id);

CREATE INDEX testcond_paper IF NOT EXISTS
FOR (tc:TestCondition) ON (tc.paper_id);

CREATE INDEX char_technique IF NOT EXISTS
FOR (c:Characterization) ON (c.technique);

CREATE INDEX provenance_parent IF NOT EXISTS
FOR (p:Provenance) ON (p.parent_id);

// --- Full-text search on paper titles + abstracts ---

CREATE FULLTEXT INDEX paper_text IF NOT EXISTS
FOR (p:Paper) ON EACH [p.title, p.abstract];

// --- Full-text search on parsed block text ---

CREATE FULLTEXT INDEX block_text IF NOT EXISTS
FOR (pb:ParsedBlock) ON EACH [pb.text];
