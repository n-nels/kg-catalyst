// Neo4j 5.x ontology visualization seed.
// Safe to run directly with cypher-shell: statements are semicolon-terminated.
// This script is idempotent and creates no domain instances, only :OntologyClass nodes.
// Constraints and indexes are intentionally separate files: constraints.cypher and indexes.cypher.

// --- Ontology classes ---

MERGE (paper:OntologyClass {id: 'ontology:Paper'})
SET paper.name = 'Paper',
    paper.scope = 'global',
    paper.key_properties = ['title', 'abstract', 'year', 'doi', 'corpus_id', 'is_open_access'];

MERGE (author:OntologyClass {id: 'ontology:Author'})
SET author.name = 'Author',
    author.scope = 'global',
    author.key_properties = ['name', 'semantic_scholar_id'];

MERGE (element:OntologyClass {id: 'ontology:Element'})
SET element.name = 'Element',
    element.scope = 'global',
    element.key_properties = ['symbol', 'name', 'atomic_number'];

MERGE (support:OntologyClass {id: 'ontology:Support'})
SET support.name = 'Support',
    support.scope = 'global',
    support.key_properties = ['canonical_name', 'family'];

MERGE (feed:OntologyClass {id: 'ontology:FeedComposition'})
SET feed.name = 'FeedComposition',
    feed.scope = 'global',
    feed.key_properties = ['components'];

MERGE (preparation:OntologyClass {id: 'ontology:PreparationMethod'})
SET preparation.name = 'PreparationMethod',
    preparation.scope = 'global',
    preparation.key_properties = ['method_family', 'calcination_temp_C', 'calcination_atmosphere', 'precursor', 'stirring_rate', 'drying_time', 'ramp_rate', 'pH'];

MERGE (catalyst:OntologyClass {id: 'ontology:Catalyst'})
SET catalyst.name = 'Catalyst',
    catalyst.scope = 'global',
    catalyst.key_properties = ['canonical_name', 'particle_size_nm', 'bet_area_m2_per_g', 'dispersion'];

MERGE (reactor:OntologyClass {id: 'ontology:Reactor'})
SET reactor.name = 'Reactor',
    reactor.scope = 'paper-scoped',
    reactor.key_properties = ['type', 'bed_geometry', 'dimensions'];

MERGE (test_condition:OntologyClass {id: 'ontology:TestCondition'})
SET test_condition.name = 'TestCondition',
    test_condition.scope = 'paper-scoped',
    test_condition.key_properties = ['temperature_C', 'pressure_bar', 'space_velocity', 'space_velocity_type'];

MERGE (experiment:OntologyClass {id: 'ontology:Experiment'})
SET experiment.name = 'Experiment',
    experiment.scope = 'paper-scoped',
    experiment.key_properties = ['temperature_C', 'conversion_pct', 'selectivity_pct', 'yield_pct', 'time_on_stream_h'];

MERGE (characterization:OntologyClass {id: 'ontology:Characterization'})
SET characterization.name = 'Characterization',
    characterization.scope = 'paper-scoped',
    characterization.key_properties = ['technique', 'key_finding', 'technique_specific_fields'];

MERGE (provenance:OntologyClass {id: 'ontology:Provenance'})
SET provenance.name = 'Provenance',
    provenance.scope = 'paper-scoped',
    provenance.key_properties = ['source_location', 'confidence', 'status', 'raw_value', 'raw_unit', 'conversion_note', 'range_check'];

MERGE (parsed_block:OntologyClass {id: 'ontology:ParsedBlock'})
SET parsed_block.name = 'ParsedBlock',
    parsed_block.scope = 'paper-scoped',
    parsed_block.key_properties = ['section', 'byte_start', 'byte_end', 'text', 'table_structure'];

// --- Schema relationships ---

MATCH (paper:OntologyClass {id: 'ontology:Paper'}), (author:OntologyClass {id: 'ontology:Author'})
MERGE (paper)-[r:AUTHORED_BY]->(author)
SET r.cardinality = 'N:M',
    r.edge_properties = ['position'],
    r.description = 'Associates a paper with its authors in author order.';

MATCH (experiment:OntologyClass {id: 'ontology:Experiment'}), (paper:OntologyClass {id: 'ontology:Paper'})
MERGE (experiment)-[r:REPORTED_IN]->(paper)
SET r.cardinality = 'N:1',
    r.edge_properties = [],
    r.description = 'Associates an experiment with the paper that reports it.';

MATCH (experiment:OntologyClass {id: 'ontology:Experiment'}), (catalyst:OntologyClass {id: 'ontology:Catalyst'})
MERGE (experiment)-[r:USES_CATALYST]->(catalyst)
SET r.cardinality = 'N:1',
    r.edge_properties = [],
    r.description = 'Associates an experiment with the catalyst tested.';

MATCH (experiment:OntologyClass {id: 'ontology:Experiment'}), (test_condition:OntologyClass {id: 'ontology:TestCondition'})
MERGE (experiment)-[r:MEASURED_UNDER]->(test_condition)
SET r.cardinality = 'N:1',
    r.edge_properties = [],
    r.description = 'Associates an experiment with its test condition.';

MATCH (test_condition:OntologyClass {id: 'ontology:TestCondition'}), (reactor:OntologyClass {id: 'ontology:Reactor'})
MERGE (test_condition)-[r:TESTED_IN]->(reactor)
SET r.cardinality = 'N:1',
    r.edge_properties = [],
    r.description = 'Associates a test condition with its reactor.';

MATCH (test_condition:OntologyClass {id: 'ontology:TestCondition'}), (feed:OntologyClass {id: 'ontology:FeedComposition'})
MERGE (test_condition)-[r:HAS_FEED]->(feed)
SET r.cardinality = 'N:1',
    r.edge_properties = [],
    r.description = 'Associates a test condition with its feed composition.';

MATCH (catalyst:OntologyClass {id: 'ontology:Catalyst'}), (element:OntologyClass {id: 'ontology:Element'})
MERGE (catalyst)-[r:HAS_ACTIVE_METAL]->(element)
SET r.cardinality = 'N:M',
    r.edge_properties = ['loading_wt_pct'],
    r.description = 'Associates a catalyst with an active metal element.';

MATCH (catalyst:OntologyClass {id: 'ontology:Catalyst'}), (element:OntologyClass {id: 'ontology:Element'})
MERGE (catalyst)-[r:HAS_PROMOTER]->(element)
SET r.cardinality = 'N:M',
    r.edge_properties = ['loading_wt_pct'],
    r.description = 'Associates a catalyst with a promoter element.';

MATCH (catalyst:OntologyClass {id: 'ontology:Catalyst'}), (element:OntologyClass {id: 'ontology:Element'})
MERGE (catalyst)-[r:HAS_DOPANT]->(element)
SET r.cardinality = 'N:M',
    r.edge_properties = ['loading_wt_pct'],
    r.description = 'Associates a catalyst with a dopant element.';

MATCH (catalyst:OntologyClass {id: 'ontology:Catalyst'}), (support:OntologyClass {id: 'ontology:Support'})
MERGE (catalyst)-[r:SUPPORTED_ON]->(support)
SET r.cardinality = 'N:1',
    r.edge_properties = [],
    r.description = 'Associates a catalyst with its support.';

MATCH (catalyst:OntologyClass {id: 'ontology:Catalyst'}), (preparation:OntologyClass {id: 'ontology:PreparationMethod'})
MERGE (catalyst)-[r:PREPARED_BY]->(preparation)
SET r.cardinality = 'N:M',
    r.edge_properties = [],
    r.description = 'Associates a catalyst with a preparation method.';

MATCH (catalyst:OntologyClass {id: 'ontology:Catalyst'}), (characterization:OntologyClass {id: 'ontology:Characterization'})
MERGE (catalyst)-[r:HAS_CHARACTERIZATION]->(characterization)
SET r.cardinality = 'N:M',
    r.edge_properties = [],
    r.description = 'Associates a catalyst with characterization results.';

MATCH (paper:OntologyClass {id: 'ontology:Paper'}), (provenance:OntologyClass {id: 'ontology:Provenance'})
MERGE (paper)-[r:HAS_PROVENANCE]->(provenance)
SET r.cardinality = '1:1',
    r.edge_properties = ['field_name'],
    r.description = 'Associates a paper with provenance for its fact-bearing fields.';

MATCH (author:OntologyClass {id: 'ontology:Author'}), (provenance:OntologyClass {id: 'ontology:Provenance'})
MERGE (author)-[r:HAS_PROVENANCE]->(provenance)
SET r.cardinality = '1:1',
    r.edge_properties = ['field_name'],
    r.description = 'Associates an author with provenance for its fact-bearing fields.';

MATCH (element:OntologyClass {id: 'ontology:Element'}), (provenance:OntologyClass {id: 'ontology:Provenance'})
MERGE (element)-[r:HAS_PROVENANCE]->(provenance)
SET r.cardinality = '1:1',
    r.edge_properties = ['field_name'],
    r.description = 'Associates an element with provenance for its fact-bearing fields.';

MATCH (support:OntologyClass {id: 'ontology:Support'}), (provenance:OntologyClass {id: 'ontology:Provenance'})
MERGE (support)-[r:HAS_PROVENANCE]->(provenance)
SET r.cardinality = '1:1',
    r.edge_properties = ['field_name'],
    r.description = 'Associates a support with provenance for its fact-bearing fields.';

MATCH (feed:OntologyClass {id: 'ontology:FeedComposition'}), (provenance:OntologyClass {id: 'ontology:Provenance'})
MERGE (feed)-[r:HAS_PROVENANCE]->(provenance)
SET r.cardinality = '1:1',
    r.edge_properties = ['field_name'],
    r.description = 'Associates a feed composition with provenance for its fact-bearing fields.';

MATCH (preparation:OntologyClass {id: 'ontology:PreparationMethod'}), (provenance:OntologyClass {id: 'ontology:Provenance'})
MERGE (preparation)-[r:HAS_PROVENANCE]->(provenance)
SET r.cardinality = '1:1',
    r.edge_properties = ['field_name'],
    r.description = 'Associates a preparation method with provenance for its fact-bearing fields.';

MATCH (catalyst:OntologyClass {id: 'ontology:Catalyst'}), (provenance:OntologyClass {id: 'ontology:Provenance'})
MERGE (catalyst)-[r:HAS_PROVENANCE]->(provenance)
SET r.cardinality = '1:1',
    r.edge_properties = ['field_name'],
    r.description = 'Associates a catalyst with provenance for its fact-bearing fields.';

MATCH (reactor:OntologyClass {id: 'ontology:Reactor'}), (provenance:OntologyClass {id: 'ontology:Provenance'})
MERGE (reactor)-[r:HAS_PROVENANCE]->(provenance)
SET r.cardinality = '1:1',
    r.edge_properties = ['field_name'],
    r.description = 'Associates a reactor with provenance for its fact-bearing fields.';

MATCH (test_condition:OntologyClass {id: 'ontology:TestCondition'}), (provenance:OntologyClass {id: 'ontology:Provenance'})
MERGE (test_condition)-[r:HAS_PROVENANCE]->(provenance)
SET r.cardinality = '1:1',
    r.edge_properties = ['field_name'],
    r.description = 'Associates a test condition with provenance for its fact-bearing fields.';

MATCH (experiment:OntologyClass {id: 'ontology:Experiment'}), (provenance:OntologyClass {id: 'ontology:Provenance'})
MERGE (experiment)-[r:HAS_PROVENANCE]->(provenance)
SET r.cardinality = '1:1',
    r.edge_properties = ['field_name'],
    r.description = 'Associates an experiment with provenance for its fact-bearing fields.';

MATCH (characterization:OntologyClass {id: 'ontology:Characterization'}), (provenance:OntologyClass {id: 'ontology:Provenance'})
MERGE (characterization)-[r:HAS_PROVENANCE]->(provenance)
SET r.cardinality = '1:1',
    r.edge_properties = ['field_name'],
    r.description = 'Associates characterization with provenance for its fact-bearing fields.';

MATCH (parsed_block:OntologyClass {id: 'ontology:ParsedBlock'}), (provenance:OntologyClass {id: 'ontology:Provenance'})
MERGE (parsed_block)-[r:HAS_PROVENANCE]->(provenance)
SET r.cardinality = '1:1',
    r.edge_properties = ['field_name'],
    r.description = 'Associates a parsed block with provenance for its fact-bearing fields.';

MATCH (paper:OntologyClass {id: 'ontology:Paper'}), (parsed_block:OntologyClass {id: 'ontology:ParsedBlock'})
MERGE (paper)-[r:HAS_BLOCK]->(parsed_block)
SET r.cardinality = '1:N',
    r.edge_properties = ['seq'],
    r.description = 'Associates a paper with its parsed source blocks in sequence.';
