"""CORPUS_INGESTION — Build paper registry from Semantic Scholar metadata.

Reads merged_papers.json (array of S2 metadata objects), creates
PaperRegistryEntry per paper, writes data/registry/papers.jsonl.

Optionally picks up per-paper .md and .metadata.json files from data/raw/
if they exist.
"""

from __future__ import annotations

import json
import logging
from pathlib import Path
from typing import Any

from schemas.ids import _doi_slug, paper_id
from schemas.registry import AuthorInfo, PaperRegistryEntry

logger = logging.getLogger(__name__)


def _extract_open_access_info(
    paper: dict[str, Any],
) -> tuple[bool | None, str | None, str | None, str | None]:
    """Extract open access fields from S2 metadata.

    Returns (is_open_access, status, url, license).
    """
    oa = paper.get("openAccessPdf")
    if oa is None:
        return None, None, None, None

    status = oa.get("status")
    url = oa.get("url") or None  # empty string → None
    license_ = oa.get("license") or None

    # Derive boolean from status
    is_open = None
    if status is not None:
        is_open = status not in ("CLOSED",)

    return is_open, status, url, license_


def _build_registry_entry(
    paper: dict[str, Any],
    raw_dir: Path,
) -> PaperRegistryEntry:
    """Convert a single S2 metadata dict into a PaperRegistryEntry."""
    ext_ids = paper.get("externalIds", {})
    doi: str = ext_ids["DOI"]
    doi_slug = _doi_slug(doi)

    # Check for per-paper files in data/raw/
    md_path = raw_dir / f"{doi_slug}.md"
    metadata_path = raw_dir / f"{doi_slug}.metadata.json"

    md_str: str | None = str(md_path) if md_path.exists() else None
    meta_str: str | None = str(metadata_path) if metadata_path.exists() else None

    # Authors
    authors = [
        AuthorInfo(
            name=a["name"],
            semantic_scholar_id=str(a["authorId"]),
        )
        for a in paper.get("authors", [])
    ]

    # Open access
    is_open, oa_status, oa_url, oa_license = _extract_open_access_info(paper)

    return PaperRegistryEntry(
        doi=doi,
        paper_id=paper_id(doi),
        semantic_scholar_paper_id=paper.get("paperId"),
        semantic_scholar_corpus_id=paper.get("corpusId"),
        mag_id=ext_ids.get("MAG"),
        md_path=md_str,
        metadata_path=meta_str,
        title=paper.get("title"),
        abstract=paper.get("abstract"),
        year=paper.get("year"),
        venue=paper.get("venue") or None,  # empty string → None
        citation_count=paper.get("citationCount"),
        influential_citation_count=paper.get("influentialCitationCount"),
        is_open_access=is_open,
        open_access_status=oa_status,
        open_access_url=oa_url,
        license=oa_license,
        authors=authors,
    )


def ingest_corpus(
    merged_path: Path,
    raw_dir: Path,
    output_path: Path,
) -> int:
    """Read merged_papers.json, write papers.jsonl.

    Returns the number of papers ingested.
    """
    with open(merged_path, encoding="utf-8") as f:
        papers: list[dict[str, Any]] = json.load(f)

    output_path.parent.mkdir(parents=True, exist_ok=True)

    count = 0
    with open(output_path, "w", encoding="utf-8") as out:
        for paper in papers:
            # Skip papers without DOI
            doi = paper.get("externalIds", {}).get("DOI")
            if not doi:
                logger.warning("Skipping paper without DOI: %s", paper.get("title", "<no title>"))
                continue
            
            entry = _build_registry_entry(paper, raw_dir)
            out.write(entry.model_dump_json() + "\n")
            count += 1

    logger.info("Ingested %d papers → %s", count, output_path)
    return count
