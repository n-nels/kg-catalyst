"""Prompt formatting for extraction pipeline.

Loads vocabularies and formats prompt templates with parsed blocks and paper metadata.
"""

from __future__ import annotations

import hashlib
import logging
from pathlib import Path
from string import Template
from typing import Any

import yaml

from schemas.parsed import ParsedBlock

logger = logging.getLogger(__name__)

# Project root (relative to this file)
_PROJECT_ROOT = Path(__file__).resolve().parents[2]
_PROMPTS_DIR = _PROJECT_ROOT / "prompts"
_VOCAB_DIR = _PROJECT_ROOT / "vocab"


def _load_yaml_vocab(name: str) -> dict[str, Any]:
    """Load a vocabulary YAML file and return its contents."""
    path = _VOCAB_DIR / f"{name}.yaml"
    with open(path, encoding="utf-8") as f:
        return yaml.safe_load(f)


def load_all_vocabs() -> dict[str, Any]:
    """Load all vocabulary YAML files."""
    return {
        "supports": _load_yaml_vocab("supports"),
        "prep_methods": _load_yaml_vocab("prep_methods"),
        "metal_roles": _load_yaml_vocab("metal_roles"),
        "characterization": _load_yaml_vocab("characterization_techniques"),
        "atmospheres": _load_yaml_vocab("atmospheres"),
        "precursors": _load_yaml_vocab("precursors"),
    }


def _format_supports_vocab(vocabs: dict[str, Any]) -> str:
    """Format supports vocabulary for prompt inclusion."""
    lines = []
    for s in vocabs["supports"]["supports"]:
        aliases = ", ".join(s["aliases"][:3])  # first 3 aliases
        lines.append(f"- {s['canonical_name']} ({s['family']}): {aliases}")
    return "\n".join(lines)


def _format_prep_methods_vocab(vocabs: dict[str, Any]) -> str:
    """Format prep methods vocabulary for prompt inclusion."""
    lines = []
    for m in vocabs["prep_methods"]["prep_methods"]:
        aliases = ", ".join(m["aliases"][:3])
        lines.append(f"- {m['name']}: {aliases}")
    return "\n".join(lines)


def _format_metal_roles_vocab(vocabs: dict[str, Any]) -> str:
    """Format metal roles vocabulary for prompt inclusion."""
    lines = []
    for r in vocabs["metal_roles"]["metal_roles"]:
        lines.append(f"- {r['role']}: {r['description']}")
    return "\n".join(lines)


def _format_characterization_vocab(vocabs: dict[str, Any]) -> str:
    """Format characterization techniques vocabulary for prompt inclusion."""
    lines = []
    for t in vocabs["characterization"]["characterization_techniques"]:
        aliases = ", ".join(t["aliases"][:3])
        lines.append(f"- {t['slug']}: {t['name']} ({aliases})")
    return "\n".join(lines)


def _format_atmospheres_vocab(vocabs: dict[str, Any]) -> str:
    """Format atmospheres vocabulary for prompt inclusion."""
    lines = []
    for a in vocabs["atmospheres"]["atmospheres"]:
        aliases = ", ".join(a["aliases"][:3])
        lines.append(f"- {a['slug']}: {aliases}")
    return "\n".join(lines)


def _format_precursors_vocab(vocabs: dict[str, Any]) -> str:
    """Format precursors vocabulary for prompt inclusion."""
    lines = []
    for p in vocabs["precursors"]["precursors"]:
        lines.append(f"- {p['slug']}: {p['formula']} ({p['name']})")
    return "\n".join(lines)


def _format_source_blocks(blocks: list[ParsedBlock]) -> str:
    """Format parsed blocks for prompt inclusion."""
    lines = []
    for block in blocks:
        lines.append(f"### Block {block.block_id} (section: {block.section})")
        lines.append(block.text)
        lines.append("")
    return "\n".join(lines)


def _format_source_tables(blocks: list[ParsedBlock]) -> str:
    """Format table blocks for prompt inclusion with structure."""
    lines = []
    for block in blocks:
        lines.append(f"### Table {block.block_id}")
        if block.table_structure:
            lines.append(f"Headers: {', '.join(block.table_structure.headers)}")
            for i, row in enumerate(block.table_structure.rows):
                lines.append(f"Row {i + 1}: {', '.join(row)}")
        else:
            lines.append(block.text)
        lines.append("")
    return "\n".join(lines)


def _format_pass1_entities(entities: dict[str, Any]) -> str:
    """Format Pass 1 entities for Pass 2 prompt inclusion."""
    lines = []
    for i, cat in enumerate(entities.get("catalysts", []), 1):
        metals_str = ", ".join(
            f"{m['loading_wt_pct']} wt% {m['element']} ({m['role']})"
            for m in cat.get("metals", [])
        )
        support = cat.get("support_name", "unknown")
        lines.append(f"- Catalyst {i}: {cat.get('canonical_name', 'unknown')} "
                     f"[{metals_str}] on {support}")
    if not lines:
        return "No catalysts identified in Pass 1."
    return "\n".join(lines)


def format_pass1_prompt(
    title: str | None,
    doi: str,
    abstract: str | None,
    blocks: list[ParsedBlock],
    vocabs: dict[str, Any] | None = None,
) -> tuple[str, str]:
    """Format Pass 1 prompt (paper-level entity extraction).

    Returns (system_prompt, user_prompt).
    """
    if vocabs is None:
        vocabs = load_all_vocabs()

    template_path = _PROMPTS_DIR / "pass1_paper_entities.md"
    template = template_path.read_text(encoding="utf-8")

    # Format source blocks
    source_blocks = _format_source_blocks(blocks)

    # Fill template
    template_obj = Template(template)
    user_prompt = template_obj.substitute(
        title=title or "Unknown",
        doi=doi,
        abstract=abstract or "Not available",
        source_blocks=source_blocks,
        supports_vocab=_format_supports_vocab(vocabs),
        prep_methods_vocab=_format_prep_methods_vocab(vocabs),
        metal_roles_vocab=_format_metal_roles_vocab(vocabs),
        characterization_vocab=_format_characterization_vocab(vocabs),
        atmospheres_vocab=_format_atmospheres_vocab(vocabs),
        precursors_vocab=_format_precursors_vocab(vocabs),
    )

    system_prompt = (
        "You are a chemistry data extraction expert specializing in H2-SCR catalyst research. "
        "Extract structured data from scientific papers with high precision. "
        "Return ONLY valid JSON — no markdown fences, no explanation."
    )

    return system_prompt, user_prompt


def format_pass2_prompt(
    title: str | None,
    doi: str,
    table_blocks: list[ParsedBlock],
    pass1_entities: dict[str, Any],
    vocabs: dict[str, Any] | None = None,
) -> tuple[str, str]:
    """Format Pass 2 prompt (results table extraction).

    Returns (system_prompt, user_prompt).
    """
    if vocabs is None:
        vocabs = load_all_vocabs()

    template_path = _PROMPTS_DIR / "pass2_results_tables.md"
    template = template_path.read_text(encoding="utf-8")

    # Format source tables
    source_tables = _format_source_tables(table_blocks)

    # Format Pass 1 entities
    pass1_str = _format_pass1_entities(pass1_entities)

    # Fill template
    template_obj = Template(template)
    user_prompt = template_obj.substitute(
        title=title or "Unknown",
        doi=doi,
        pass1_entities=pass1_str,
        source_tables=source_tables,
        supports_vocab=_format_supports_vocab(vocabs),
        prep_methods_vocab=_format_prep_methods_vocab(vocabs),
        metal_roles_vocab=_format_metal_roles_vocab(vocabs),
        characterization_vocab=_format_characterization_vocab(vocabs),
        atmospheres_vocab=_format_atmospheres_vocab(vocabs),
        precursors_vocab=_format_precursors_vocab(vocabs),
    )

    system_prompt = (
        "You are a chemistry data extraction expert specializing in H2-SCR catalyst research. "
        "Extract structured experimental data from scientific paper tables with high precision. "
        "Return ONLY valid JSON — no markdown fences, no explanation."
    )

    return system_prompt, user_prompt


def vocab_hash() -> str:
    """Compute SHA-256 hash of vocabulary YAML files for config hash.

    Hashes: units, elements, prep_methods, supports (per interface_contracts.md).
    """
    hasher = hashlib.sha256()
    for name in sorted(["units", "elements", "prep_methods", "supports"]):
        path = _VOCAB_DIR / f"{name}.yaml"
        if path.exists():
            hasher.update(path.read_bytes())
    return hasher.hexdigest()[:12]
