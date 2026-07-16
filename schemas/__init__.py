"""H2-SCR Knowledge Graph — Pydantic v2 schema models."""

from .entities import (
    Author,
    Catalyst,
    Characterization,
    Element,
    Experiment,
    FeedComponent,
    FeedComposition,
    MetalEdge,
    Paper,
    PreparationMethod,
    Reactor,
    Support,
    TestCondition,
)
from .graphs import (
    EntitySet,
    NormalizedGraph,
    RawExtraction,
    ResolutionDecision,
    ResolvedGraph,
)
from .ids import (
    author_id,
    catalyst_id,
    char_id,
    element_id,
    experiment_id,
    feed_id,
    paper_id,
    prep_id,
    prov_id,
    reactor_id,
    support_id,
    testcond_id,
)
from .manifests import CheckResult, LoadReceipt, Manifest, QCReport, config_hash
from .parsed import ParsedBlock, TableGrid
from .provenance import Provenance, ProvenancePointer
from .registry import AuthorInfo, PaperRegistryEntry
from .review import ResolutionLogEntry, ReviewQueueEntry
from .versions import CANONICALIZATION_VERSION, EXTRACTION_VERSION, SCHEMA_VERSION

__all__ = [
    # Version stamps
    "SCHEMA_VERSION",
    "CANONICALIZATION_VERSION",
    "EXTRACTION_VERSION",
    # Entities
    "Paper",
    "Author",
    "Element",
    "Support",
    "FeedComponent",
    "FeedComposition",
    "PreparationMethod",
    "Catalyst",
    "MetalEdge",
    "Reactor",
    "TestCondition",
    "Experiment",
    "Characterization",
    # Graphs
    "EntitySet",
    "RawExtraction",
    "NormalizedGraph",
    "ResolvedGraph",
    "ResolutionDecision",
    # Parsed
    "ParsedBlock",
    "TableGrid",
    # Provenance
    "Provenance",
    "ProvenancePointer",
    # Registry
    "PaperRegistryEntry",
    "AuthorInfo",
    # Manifests
    "Manifest",
    "LoadReceipt",
    "QCReport",
    "CheckResult",
    "config_hash",
    # Review
    "ReviewQueueEntry",
    "ResolutionLogEntry",
    # ID functions
    "paper_id",
    "author_id",
    "element_id",
    "support_id",
    "feed_id",
    "prep_id",
    "catalyst_id",
    "reactor_id",
    "testcond_id",
    "experiment_id",
    "char_id",
    "prov_id",
]
