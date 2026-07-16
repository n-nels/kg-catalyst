"""Tests for CORPUS_INGESTION — src/ingestion/corpus.py."""

from __future__ import annotations

import json
import sys
from pathlib import Path

import pytest

# Allow imports from project root
sys.path.insert(0, str(Path(__file__).resolve().parents[2]))

from src.ingestion.corpus import (
    _build_registry_entry,
    _extract_open_access_info,
    ingest_corpus,
)
from schemas.ids import paper_id


# ---------------------------------------------------------------------------
# Fixtures
# ---------------------------------------------------------------------------

SAMPLE_PAPER = {
    "paperId": "dbcdfb8b682f96552cc6257c5d7a5bc9a2aeffe8",
    "externalIds": {
        "MAG": "2062495051",
        "DOI": "10.1039/C2EE22190J",
        "CorpusId": 98467119,
    },
    "corpusId": 98467119,
    "url": "https://www.semanticscholar.org/paper/dbcdfb8b682f96552cc6257c5d7a5bc9a2aeffe8",
    "title": "Recent advances in the selective catalytic reduction of NOx by hydrogen",
    "venue": "",
    "year": 2012,
    "citationCount": 162,
    "influentialCitationCount": 2,
    "openAccessPdf": {
        "url": "",
        "status": "CLOSED",
        "license": None,
    },
    "authors": [
        {"authorId": "47781161", "name": "Zhiming Liu"},
        {"authorId": "46275985", "name": "Junhua Li"},
    ],
    "abstract": None,
}

SAMPLE_PAPER_OPEN = {
    "paperId": "aaaa1111bbbb2222cccc3333dddd4444eeee5555",
    "externalIds": {
        "DOI": "10.1234/example.open",
        "CorpusId": 12345,
    },
    "corpusId": 12345,
    "url": "https://www.semanticscholar.org/paper/aaaa1111bbbb2222cccc3333dddd4444eeee5555",
    "title": "Open Access Paper",
    "venue": "Journal of Catalysis",
    "year": 2020,
    "citationCount": 10,
    "influentialCitationCount": 1,
    "openAccessPdf": {
        "url": "https://example.com/paper.pdf",
        "status": "GOLD",
        "license": "CCBY",
    },
    "authors": [
        {"authorId": "99999", "name": "Alice Author"},
    ],
    "abstract": "This is an abstract.",
}

SAMPLE_PAPER_NO_OA = {
    "paperId": "ffff0000aaaa1111bbbb2222cccc3333dddd4444",
    "externalIds": {
        "DOI": "10.5678/no.oa",
    },
    "corpusId": 67890,
    "url": "https://www.semanticscholar.org/paper/ffff0000aaaa1111bbbb2222cccc3333dddd4444",
    "title": "No OA Paper",
    "venue": "",
    "year": 2018,
    "citationCount": 5,
    "influentialCitationCount": 0,
    "openAccessPdf": None,
    "authors": [],
    "abstract": None,
}


# ---------------------------------------------------------------------------
# _extract_open_access_info
# ---------------------------------------------------------------------------

class TestExtractOpenAccess:
    def test_closed(self):
        is_open, status, url, lic = _extract_open_access_info(SAMPLE_PAPER)
        assert is_open is False
        assert status == "CLOSED"
        assert url is None  # empty string → None
        assert lic is None

    def test_gold(self):
        is_open, status, url, lic = _extract_open_access_info(SAMPLE_PAPER_OPEN)
        assert is_open is True
        assert status == "GOLD"
        assert url == "https://example.com/paper.pdf"
        assert lic == "CCBY"

    def test_no_pdf(self):
        is_open, status, url, lic = _extract_open_access_info(SAMPLE_PAPER_NO_OA)
        assert is_open is None
        assert status is None
        assert url is None
        assert lic is None


# ---------------------------------------------------------------------------
# _build_registry_entry
# ---------------------------------------------------------------------------

class TestBuildRegistryEntry:
    def test_basic_fields(self, tmp_path):
        entry = _build_registry_entry(SAMPLE_PAPER, tmp_path)
        assert entry.doi == "10.1039/C2EE22190J"
        assert entry.paper_id == paper_id("10.1039/C2EE22190J")
        assert entry.title == "Recent advances in the selective catalytic reduction of NOx by hydrogen"
        assert entry.year == 2012
        assert entry.abstract is None

    def test_s2_identifiers(self, tmp_path):
        entry = _build_registry_entry(SAMPLE_PAPER, tmp_path)
        assert entry.semantic_scholar_paper_id == "dbcdfb8b682f96552cc6257c5d7a5bc9a2aeffe8"
        assert entry.semantic_scholar_corpus_id == 98467119
        assert entry.mag_id == "2062495051"

    def test_citation_counts(self, tmp_path):
        entry = _build_registry_entry(SAMPLE_PAPER, tmp_path)
        assert entry.citation_count == 162
        assert entry.influential_citation_count == 2

    def test_venue_empty_to_none(self, tmp_path):
        entry = _build_registry_entry(SAMPLE_PAPER, tmp_path)
        assert entry.venue is None  # empty string → None

    def test_venue_populated(self, tmp_path):
        entry = _build_registry_entry(SAMPLE_PAPER_OPEN, tmp_path)
        assert entry.venue == "Journal of Catalysis"

    def test_open_access_closed(self, tmp_path):
        entry = _build_registry_entry(SAMPLE_PAPER, tmp_path)
        assert entry.is_open_access is False
        assert entry.open_access_status == "CLOSED"

    def test_open_access_gold(self, tmp_path):
        entry = _build_registry_entry(SAMPLE_PAPER_OPEN, tmp_path)
        assert entry.is_open_access is True
        assert entry.open_access_status == "GOLD"
        assert entry.open_access_url == "https://example.com/paper.pdf"
        assert entry.license == "CCBY"

    def test_open_access_none(self, tmp_path):
        entry = _build_registry_entry(SAMPLE_PAPER_NO_OA, tmp_path)
        assert entry.is_open_access is None
        assert entry.open_access_status is None

    def test_authors(self, tmp_path):
        entry = _build_registry_entry(SAMPLE_PAPER, tmp_path)
        assert len(entry.authors) == 2
        assert entry.authors[0].name == "Zhiming Liu"
        assert entry.authors[0].semantic_scholar_id == "47781161"
        assert entry.authors[1].name == "Junhua Li"

    def test_no_authors(self, tmp_path):
        entry = _build_registry_entry(SAMPLE_PAPER_NO_OA, tmp_path)
        assert entry.authors == []

    def test_md_path_none_when_missing(self, tmp_path):
        entry = _build_registry_entry(SAMPLE_PAPER, tmp_path)
        assert entry.md_path is None

    def test_md_path_when_exists(self, tmp_path):
        doi_slug = "10.1039_c2ee22190j"
        md_file = tmp_path / f"{doi_slug}.md"
        md_file.write_text("# Title\n", encoding="utf-8")
        entry = _build_registry_entry(SAMPLE_PAPER, tmp_path)
        assert entry.md_path == str(md_file)

    def test_metadata_path_none_when_missing(self, tmp_path):
        entry = _build_registry_entry(SAMPLE_PAPER, tmp_path)
        assert entry.metadata_path is None

    def test_metadata_path_when_exists(self, tmp_path):
        doi_slug = "10.1039_c2ee22190j"
        meta_file = tmp_path / f"{doi_slug}.metadata.json"
        meta_file.write_text("{}", encoding="utf-8")
        entry = _build_registry_entry(SAMPLE_PAPER, tmp_path)
        assert entry.metadata_path == str(meta_file)


# ---------------------------------------------------------------------------
# ingest_corpus
# ---------------------------------------------------------------------------

class TestIngestCorpus:
    def test_writes_jsonl(self, tmp_path):
        merged = tmp_path / "merged.json"
        merged.write_text(json.dumps([SAMPLE_PAPER]), encoding="utf-8")
        raw_dir = tmp_path / "raw"
        raw_dir.mkdir()
        output = tmp_path / "registry" / "papers.jsonl"

        count = ingest_corpus(merged, raw_dir, output)
        assert count == 1
        assert output.exists()

        lines = output.read_text(encoding="utf-8").strip().split("\n")
        assert len(lines) == 1
        record = json.loads(lines[0])
        assert record["doi"] == "10.1039/C2EE22190J"

    def test_multiple_papers(self, tmp_path):
        merged = tmp_path / "merged.json"
        merged.write_text(
            json.dumps([SAMPLE_PAPER, SAMPLE_PAPER_OPEN, SAMPLE_PAPER_NO_OA]),
            encoding="utf-8",
        )
        raw_dir = tmp_path / "raw"
        raw_dir.mkdir()
        output = tmp_path / "registry" / "papers.jsonl"

        count = ingest_corpus(merged, raw_dir, output)
        assert count == 3

        lines = output.read_text(encoding="utf-8").strip().split("\n")
        assert len(lines) == 3

    def test_skips_paper_without_doi(self, tmp_path):
        no_doi = {"title": "No DOI Paper", "authors": []}
        merged = tmp_path / "merged.json"
        merged.write_text(json.dumps([SAMPLE_PAPER, no_doi]), encoding="utf-8")
        raw_dir = tmp_path / "raw"
        raw_dir.mkdir()
        output = tmp_path / "registry" / "papers.jsonl"

        count = ingest_corpus(merged, raw_dir, output)
        assert count == 1  # only the valid paper

    def test_empty_array(self, tmp_path):
        merged = tmp_path / "merged.json"
        merged.write_text("[]", encoding="utf-8")
        raw_dir = tmp_path / "raw"
        raw_dir.mkdir()
        output = tmp_path / "registry" / "papers.jsonl"

        count = ingest_corpus(merged, raw_dir, output)
        assert count == 0
        assert output.exists()

    def test_creates_parent_dirs(self, tmp_path):
        merged = tmp_path / "merged.json"
        merged.write_text(json.dumps([SAMPLE_PAPER]), encoding="utf-8")
        raw_dir = tmp_path / "raw"
        raw_dir.mkdir()
        output = tmp_path / "deep" / "nested" / "registry" / "papers.jsonl"

        count = ingest_corpus(merged, raw_dir, output)
        assert count == 1
        assert output.exists()

    def test_idempotent(self, tmp_path):
        merged = tmp_path / "merged.json"
        merged.write_text(json.dumps([SAMPLE_PAPER]), encoding="utf-8")
        raw_dir = tmp_path / "raw"
        raw_dir.mkdir()
        output = tmp_path / "registry" / "papers.jsonl"

        ingest_corpus(merged, raw_dir, output)
        first = output.read_text(encoding="utf-8")

        ingest_corpus(merged, raw_dir, output)
        second = output.read_text(encoding="utf-8")

        assert first == second

    def test_entry_validates_as_model(self, tmp_path):
        from schemas.registry import PaperRegistryEntry

        merged = tmp_path / "merged.json"
        merged.write_text(json.dumps([SAMPLE_PAPER]), encoding="utf-8")
        raw_dir = tmp_path / "raw"
        raw_dir.mkdir()
        output = tmp_path / "registry" / "papers.jsonl"

        ingest_corpus(merged, raw_dir, output)

        lines = output.read_text(encoding="utf-8").strip().split("\n")
        for line in lines:
            entry = PaperRegistryEntry.model_validate_json(line)
            assert entry.paper_id.startswith("paper:")
