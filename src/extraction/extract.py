"""EXTRACTION_PIPELINE — Two-pass LLM extraction from parsed documents.

Pass 1: Paper-level entities (catalysts, supports, feeds, prep methods, reactors, characterizations)
Pass 2: Results-table walk (test conditions, experiments)

Reads: data/parsed/{doi_slug}.parsed.jsonl
Writes: data/extracted/{doi_slug}.raw.json + {doi_slug}.raw.manifest.json
"""

from __future__ import annotations

import hashlib
import json
import logging
import time
from pathlib import Path
from typing import Any

from schemas.entities.catalyst import Catalyst
from schemas.entities.characterization import Characterization
from schemas.entities.experiment import Experiment
from schemas.entities.feed import FeedComposition
from schemas.entities.prep_method import PreparationMethod
from schemas.entities.reactor import Reactor
from schemas.entities.support import Support
from schemas.entities.test_condition import TestCondition
from schemas.graphs import EntitySet, RawExtraction
from schemas.parsed import ParsedBlock
from schemas.registry import PaperRegistryEntry
from schemas.versions import EXTRACTION_VERSION, SCHEMA_VERSION

from .llm_client import LLMClient, LLMConfig
from .parser import parse_pass1_output, parse_pass2_output
from .prompts import format_pass1_prompt, format_pass2_prompt, load_all_vocabs, vocab_hash

logger = logging.getLogger(__name__)


def _read_parsed_blocks(parsed_path: Path) -> list[ParsedBlock]:
    """Read parsed blocks from JSONL file."""
    blocks = []
    with open(parsed_path, encoding="utf-8") as f:
        for line in f:
            line = line.strip()
            if line:
                blocks.append(ParsedBlock.model_validate_json(line))
    return blocks


def _read_paper_registry(
    registry_path: Path, paper_id: str
) -> PaperRegistryEntry | None:
    """Read paper registry entry for a given paper_id."""
    with open(registry_path, encoding="utf-8") as f:
        for line in f:
            line = line.strip()
            if line:
                entry = PaperRegistryEntry.model_validate_json(line)
                if entry.paper_id == paper_id:
                    return entry
    return None


def _assign_paper_scoped_seqs(
    paper_id: str,
    reactors: list[Reactor],
    test_conditions: list[TestCondition],
    experiments: list[Experiment],
    characterizations: list[Characterization],
) -> None:
    """Assign paper-scoped seq numbers in place.

    Reactors: sequential by order.
    TestConditions: sequential by order.
    Experiments: sequential within each testcond_seq.
    Characterizations: sequential within each technique.
    """
    # Reactors
    for i, reactor in enumerate(reactors, 1):
        reactor.paper_id = paper_id
        reactor.seq = i

    # Test conditions
    for i, tc in enumerate(test_conditions, 1):
        tc.paper_id = paper_id
        tc.seq = i

    # Experiments: group by catalyst_name, assign testcond_seq
    # Simple approach: assign sequential testcond_seq based on unique conditions
    exp_by_testcond: dict[int, list[Experiment]] = {}
    for exp in experiments:
        exp.paper_id = paper_id
        # Use temperature as a simple proxy for test condition grouping
        tc_key = exp.temperature_C or 0
        if tc_key not in exp_by_testcond:
            exp_by_testcond[tc_key] = []
        exp_by_testcond[tc_key].append(exp)

    # Assign testcond_seq and experiment seq
    tc_seq_map: dict[int, int] = {}
    next_tc_seq = 1
    for tc_key, exps in exp_by_testcond.items():
        if tc_key not in tc_seq_map:
            tc_seq_map[tc_key] = next_tc_seq
            next_tc_seq += 1
        tc_seq = tc_seq_map[tc_key]
        for j, exp in enumerate(exps, 1):
            exp.testcond_seq = tc_seq
            exp.seq = j

    # Characterizations: group by technique
    chars_by_tech: dict[str, list[Characterization]] = {}
    for char in characterizations:
        char.paper_id = paper_id
        tech = char.technique or "unknown"
        if tech not in chars_by_tech:
            chars_by_tech[tech] = []
        chars_by_tech[tech].append(char)

    for chars in chars_by_tech.values():
        for j, char in enumerate(chars, 1):
            char.seq = j


def _compute_config_hash(
    model_name: str,
    temperature: float,
    top_p: float,
    max_tokens: int,
    prompt_template_hash: str,
) -> str:
    """Compute config hash for manifest (per interface_contracts.md)."""
    config = {
        "model_name": model_name,
        "temperature": temperature,
        "top_p": top_p,
        "max_tokens": max_tokens,
        "prompt_template_hash": prompt_template_hash,
        "schema_version": SCHEMA_VERSION,
        "extraction_version": EXTRACTION_VERSION,
        "canonicalization_version": "0.1.0",
        "controlled_vocab_hash": vocab_hash(),
    }
    config_str = json.dumps(config, sort_keys=True)
    return hashlib.sha256(config_str.encode()).hexdigest()[:12]


def _prompt_template_hash(template_path: Path) -> str:
    """Compute hash of a prompt template file."""
    return hashlib.sha256(template_path.read_bytes()).hexdigest()[:12]


def _write_error(error_path: Path, paper_id: str, error_msg: str) -> None:
    """Write error file on failure (per interface_contracts.md)."""
    error_data = {
        "paper_id": paper_id,
        "error": error_msg,
        "stage": "EXTRACTION_PIPELINE",
    }
    with open(error_path, "w", encoding="utf-8") as f:
        json.dump(error_data, f, indent=2)


def extract_paper(
    paper_id: str,
    doi_slug: str,
    parsed_path: Path,
    output_dir: Path,
    registry_path: Path,
    config: LLMConfig | None = None,
    vocabs: dict[str, Any] | None = None,
) -> RawExtraction:
    """Run two-pass extraction on a single paper.

    Args:
        paper_id: e.g. "paper:10.1039_c2ee22190j"
        doi_slug: e.g. "10.1039_c2ee22190j"
        parsed_path: Path to parsed JSONL file
        output_dir: Directory for extracted output
        registry_path: Path to papers.jsonl registry
        config: LLM configuration
        vocabs: Pre-loaded vocabularies (optional)

    Returns:
        RawExtraction with all extracted entities.
    """
    start_time = time.monotonic()

    # Load paper metadata
    paper_entry = _read_paper_registry(registry_path, paper_id)

    # Load parsed blocks
    blocks = _read_parsed_blocks(parsed_path)
    logger.info("Loaded %d parsed blocks for %s", len(blocks), paper_id)

    # Load vocabularies
    if vocabs is None:
        vocabs = load_all_vocabs()

    # Initialize LLM client
    client = LLMClient(config or LLMConfig())

    # ------------------------------------------------------------------
    # Pass 1: Paper-level entities (catalysts, supports, feeds, etc.)
    # ------------------------------------------------------------------
    # Use abstract, experimental, and other sections (not tables)
    pass1_blocks = [
        b for b in blocks
        if b.section in ("abstract", "experimental", "other", "figure_caption")
    ]

    if not pass1_blocks:
        logger.warning("No non-table blocks found for %s", paper_id)
        pass1_blocks = blocks[:5]  # Use first 5 blocks as fallback

    system1, user1 = format_pass1_prompt(
        title=paper_entry.title if paper_entry else None,
        doi=doi_slug,
        abstract=paper_entry.abstract if paper_entry else None,
        blocks=pass1_blocks,
        vocabs=vocabs,
    )

    logger.info("Running Pass 1 for %s...", paper_id)
    pass1_response = client.chat_json(system1, user1)
    pass1_entities = parse_pass1_output(pass1_response, pass1_blocks)

    # ------------------------------------------------------------------
    # Pass 2: Results-table walk (test conditions, experiments)
    # ------------------------------------------------------------------
    table_blocks = [b for b in blocks if b.section == "table"]

    if table_blocks:
        system2, user2 = format_pass2_prompt(
            title=paper_entry.title if paper_entry else None,
            doi=doi_slug,
            table_blocks=table_blocks,
            pass1_entities=pass1_entities,
            vocabs=vocabs,
        )

        logger.info("Running Pass 2 for %s...", paper_id)
        pass2_response = client.chat_json(system2, user2)
        pass2_entities = parse_pass2_output(pass2_response, table_blocks)
    else:
        logger.info("No table blocks found for %s, skipping Pass 2", paper_id)
        pass2_entities = {"test_conditions": [], "experiments": []}

    # ------------------------------------------------------------------
    # Combine and assign paper-scoped seq numbers
    # ------------------------------------------------------------------
    reactors = pass1_entities["reactors"]
    test_conditions = pass2_entities["test_conditions"]
    experiments = pass2_entities["experiments"]
    characterizations = pass1_entities["characterizations"]

    _assign_paper_scoped_seqs(
        paper_id, reactors, test_conditions, experiments, characterizations
    )

    # Build entity set
    entity_set = EntitySet(
        catalysts=pass1_entities["catalysts"],
        supports=pass1_entities["supports"],
        feeds=pass1_entities["feeds"],
        prep_methods=pass1_entities["prep_methods"],
        reactors=reactors,
        test_conditions=test_conditions,
        experiments=experiments,
        characterizations=characterizations,
    )

    # Build raw extraction
    extraction = RawExtraction(
        paper_id=paper_id,
        extraction_version=EXTRACTION_VERSION,
        schema_version=SCHEMA_VERSION,
        entities=entity_set,
    )

    # ------------------------------------------------------------------
    # Write output + manifest
    # ------------------------------------------------------------------
    output_dir.mkdir(parents=True, exist_ok=True)

    # Primary output
    output_path = output_dir / f"{doi_slug}.raw.json"
    with open(output_path, "w", encoding="utf-8") as f:
        f.write(extraction.model_dump_json(indent=2))

    # Manifest
    wall_time = time.monotonic() - start_time
    template_dir = Path(__file__).resolve().parents[2] / "prompts"
    p1_hash = _prompt_template_hash(template_dir / "pass1_paper_entities.md")
    p2_hash = _prompt_template_hash(template_dir / "pass2_results_tables.md")
    config_hash = _compute_config_hash(
        model_name=(config or LLMConfig()).model_name,
        temperature=(config or LLMConfig()).temperature,
        top_p=(config or LLMConfig()).top_p,
        max_tokens=(config or LLMConfig()).max_tokens,
        prompt_template_hash=f"{p1_hash}:{p2_hash}",
    )

    manifest = {
        "paper_id": paper_id,
        "doi_slug": doi_slug,
        "stage": "EXTRACTION_PIPELINE",
        "extraction_version": EXTRACTION_VERSION,
        "schema_version": SCHEMA_VERSION,
        "config_hash": config_hash,
        "wall_time_s": round(wall_time, 2),
        "entity_counts": {
            "catalysts": len(entity_set.catalysts),
            "supports": len(entity_set.supports),
            "feeds": len(entity_set.feeds),
            "prep_methods": len(entity_set.prep_methods),
            "reactors": len(entity_set.reactors),
            "test_conditions": len(entity_set.test_conditions),
            "experiments": len(entity_set.experiments),
            "characterizations": len(entity_set.characterizations),
        },
        "llm_usage": {
            "pass1": pass1_response.get("usage", {}),
            "pass2": pass2_response.get("usage", {}) if table_blocks else {},
        },
    }

    manifest_path = output_dir / f"{doi_slug}.raw.manifest.json"
    with open(manifest_path, "w", encoding="utf-8") as f:
        json.dump(manifest, f, indent=2)

    logger.info(
        "Extraction complete for %s (%.1fs): %d entities",
        paper_id,
        wall_time,
        sum(manifest["entity_counts"].values()),
    )

    return extraction


def extract_paper_from_jsonl(
    parsed_path: Path,
    output_dir: Path,
    registry_path: Path,
    config: LLMConfig | None = None,
    vocabs: dict[str, Any] | None = None,
) -> RawExtraction | None:
    """Extract from a parsed JSONL file, inferring paper_id and doi_slug.

    Convenience wrapper for batch processing.
    """
    # Read first block to get paper_id
    blocks = _read_parsed_blocks(parsed_path)
    if not blocks:
        logger.error("No blocks in %s", parsed_path)
        return None

    paper_id = blocks[0].paper_id

    # Infer doi_slug from paper_id (paper:{doi_slug} -> doi_slug)
    if paper_id.startswith("paper:"):
        doi_slug = paper_id[6:]  # Remove "paper:" prefix
    else:
        logger.error("Invalid paper_id format: %s", paper_id)
        return None

    return extract_paper(
        paper_id=paper_id,
        doi_slug=doi_slug,
        parsed_path=parsed_path,
        output_dir=output_dir,
        registry_path=registry_path,
        config=config,
        vocabs=vocabs,
    )
