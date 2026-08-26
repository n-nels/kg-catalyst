"""Tests for DOCUMENT_PARSING — src/parsing/document.py."""

from __future__ import annotations

import sys
from pathlib import Path

import pytest

# Allow imports from project root
sys.path.insert(0, str(Path(__file__).resolve().parents[2]))

from src.parsing.document import (
    _classify_line,
    _detect_pipe_table,
    _section_label_from_heading,
    _strip_page_artifacts,
    parse_document,
)
from schemas.parsed import ParsedBlock, TableGrid
from schemas.ids import paper_id


# ---------------------------------------------------------------------------
# _strip_page_artifacts
# ---------------------------------------------------------------------------

class TestStripPageArtifacts:
    def test_removes_page_numbers(self):
        text = "Page 1 of 27\nSome content\nPage 2 of 27"
        result = _strip_page_artifacts(text)
        assert "Page 1 of 27" not in result
        assert "Some content" in result

    def test_removes_journal_name(self):
        text = "RSC Advances\nSome content"
        result = _strip_page_artifacts(text)
        assert "RSC Advances" not in result
        assert "Some content" in result

    def test_removes_accepted_manuscript(self):
        text = "RSC Advances Accepted Manuscript\nSome content"
        result = _strip_page_artifacts(text)
        assert "Accepted Manuscript" not in result

    def test_removes_download_line(self):
        text = "Published on 20 September 2016. Downloaded by University of California\nContent"
        result = _strip_page_artifacts(text)
        assert "Downloaded by" not in result
        assert "Content" in result

    def test_removes_view_article_online(self):
        text = "View Article Online\nContent"
        result = _strip_page_artifacts(text)
        assert "View Article Online" not in result

    def test_removes_doi_line(self):
        text = "DOI: 10.1039/C6RA20236E\nContent"
        result = _strip_page_artifacts(text)
        assert "DOI: 10.1039" not in result
        assert "Content" in result

    @pytest.mark.parametrize(
        "artifact",
        [
            "Similar content being viewed by others",
            "Graphical Abstract",
            "Accepted Article",
            "Access provided by Pacific Northwest National Laboratory Research Library. Download chapter PDF",
            "Download chapter PDF",
            "Title: A paper title",
            "Source: Publisher direct",
        ],
    )
    def test_removes_common_publisher_artifacts(self, artifact):
        result = _strip_page_artifacts(f"{artifact}\nContent")
        assert artifact not in result
        assert "Content" in result

    def test_preserves_content(self):
        text = "This is actual paper content that should be preserved."
        result = _strip_page_artifacts(text)
        assert result == text


# ---------------------------------------------------------------------------
# _classify_line
# ---------------------------------------------------------------------------

class TestClassifyLine:
    def test_section_header(self):
        assert _classify_line("1. Introduction") == "section"
        assert _classify_line("3.1. Results and discussion") == "section"
        assert _classify_line("3.1.1. XRD analysis") == "section"

    def test_figure_caption(self):
        assert _classify_line("Fig. 1. XRD patterns") == "figure_caption"
        assert _classify_line("Figure 2. SEM images") == "figure_caption"

    def test_table_header(self):
        assert _classify_line("Table 1 Physical properties") == "table"
        assert _classify_line("Table 2. Catalytic performance") == "table"

    def test_empty_line(self):
        assert _classify_line("") is None
        assert _classify_line("   ") is None

    def test_regular_text(self):
        assert _classify_line("This is regular text") is None
        assert _classify_line("The catalyst was prepared by sol-gel method.") is None

    def test_abstract_heading(self):
        assert _classify_line("Abstract") == "section"
        assert _classify_line("Abstract: Selective catalytic reduction of NOx") == "section"
        assert _classify_line("Abstract. The catalytic performance was studied.") == "section"
        assert _classify_line("ABSTRACT") == "section"

    def test_abstract_word_not_flagged(self):
        assert _classify_line("Abstractly, the mechanism remains unclear.") is None
        assert _classify_line("The abstracted data are shown in Table 1.") is None


# ---------------------------------------------------------------------------
# _section_label_from_heading
# ---------------------------------------------------------------------------

class TestSectionLabelFromHeading:
    def test_abstract(self):
        assert _section_label_from_heading("Abstract") == "abstract"

    def test_experimental(self):
        assert _section_label_from_heading("2. Experimental") == "experimental"
        assert _section_label_from_heading("2.1. Catalyst preparation") == "experimental"
        assert _section_label_from_heading("2.2. Characterization methods") == "experimental"

    def test_results(self):
        assert _section_label_from_heading("3. Results and discussion") == "results"
        assert _section_label_from_heading("3.1. Catalysts performance") == "results"
        assert _section_label_from_heading("3.2. Activity analysis") == "results"

    def test_other(self):
        assert _section_label_from_heading("1. Introduction") == "other"
        assert _section_label_from_heading("4. Conclusions") == "other"
        assert _section_label_from_heading("Acknowledgments") == "other"


# ---------------------------------------------------------------------------
# _detect_pipe_table
# ---------------------------------------------------------------------------

class TestDetectPipeTable:
    def test_valid_pipe_table(self):
        lines = [
            "| Column A | Column B |",
            "|----------|----------|",
            "| Value 1  | Value 2  |",
            "| Value 3  | Value 4  |",
        ]
        result = _detect_pipe_table(lines)
        assert result is not None
        assert result.headers == ["Column A", "Column B"]
        assert result.row_count == 2
        assert result.col_count == 2
        assert result.rows == [["Value 1", "Value 2"], ["Value 3", "Value 4"]]

    def test_no_pipe_table(self):
        lines = ["This is just text", "No pipes here"]
        result = _detect_pipe_table(lines)
        assert result is None

    def test_empty_lines(self):
        result = _detect_pipe_table([])
        assert result is None

    def test_single_line(self):
        result = _detect_pipe_table(["| Just one line |"])
        assert result is None


# ---------------------------------------------------------------------------
# parse_document
# ---------------------------------------------------------------------------

class TestParseDocument:
    def test_basic_parsing(self, tmp_path):
        md = tmp_path / "test.md"
        md.write_text(
            "# Title\n\n"
            "1. Introduction\n"
            "Some intro text.\n\n"
            "2. Experimental\n"
            "Catalyst preparation details.\n",
            encoding="utf-8",
        )
        blocks = parse_document(md, "10.1234/test")
        assert len(blocks) >= 2
        for b in blocks:
            assert b.paper_id == paper_id("10.1234/test")
            assert isinstance(b, ParsedBlock)

    def test_figure_caption_detection(self, tmp_path):
        md = tmp_path / "test.md"
        md.write_text(
            "3. Results\n"
            "Some results text.\n\n"
            "Fig. 1. XRD patterns of the catalyst.\n\n"
            "More text.\n",
            encoding="utf-8",
        )
        blocks = parse_document(md, "10.1234/test")
        sections = [b.section for b in blocks]
        assert "figure_caption" in sections

    def test_table_detection(self, tmp_path):
        md = tmp_path / "test.md"
        md.write_text(
            "3. Results\n"
            "Table 1 Physical properties\n"
            "Some table text.\n",
            encoding="utf-8",
        )
        blocks = parse_document(md, "10.1234/test")
        sections = [b.section for b in blocks]
        assert "table" in sections

    def test_byte_offsets_increasing(self, tmp_path):
        md = tmp_path / "test.md"
        md.write_text(
            "1. Introduction\n"
            "First block.\n\n"
            "2. Methods\n"
            "Second block.\n",
            encoding="utf-8",
        )
        blocks = parse_document(md, "10.1234/test")
        for i, b in enumerate(blocks):
            assert b.seq == i
            if i > 0:
                assert b.byte_start >= blocks[i - 1].byte_start

    def test_page_artifacts_stripped(self, tmp_path):
        md = tmp_path / "test.md"
        md.write_text(
            "Page 1 of 27\n"
            "RSC Advances\n"
            "1. Introduction\n"
            "Content here.\n",
            encoding="utf-8",
        )
        blocks = parse_document(md, "10.1234/test")
        all_text = " ".join(b.text for b in blocks)
        assert "Page 1 of 27" not in all_text
        assert "RSC Advances" not in all_text
        assert "Content here" in all_text

    def test_schema_version_set(self, tmp_path):
        from schemas.versions import SCHEMA_VERSION
        md = tmp_path / "test.md"
        md.write_text("1. Intro\nText.\n", encoding="utf-8")
        blocks = parse_document(md, "10.1234/test")
        for b in blocks:
            assert b.schema_version == SCHEMA_VERSION

    def test_empty_document(self, tmp_path):
        md = tmp_path / "test.md"
        md.write_text("", encoding="utf-8")
        blocks = parse_document(md, "10.1234/test")
        assert blocks == []

    def test_idempotent(self, tmp_path):
        md = tmp_path / "test.md"
        md.write_text(
            "1. Intro\nText.\n\nFig. 1. Caption.\n",
            encoding="utf-8",
        )
        blocks1 = parse_document(md, "10.1234/test")
        blocks2 = parse_document(md, "10.1234/test")
        assert len(blocks1) == len(blocks2)
        for b1, b2 in zip(blocks1, blocks2):
            assert b1.block_id == b2.block_id
            assert b1.text == b2.text
            assert b1.byte_start == b2.byte_start

    def test_real_paper_78(self):
        """Test against the real paper_78_fulltext.txt sample."""
        paper_path = Path(__file__).resolve().parents[2] / "docs" / "paper_78_fulltext.txt"
        if not paper_path.exists():
            pytest.skip("paper_78_fulltext.txt not found")

        blocks = parse_document(paper_path, "10.1039/C6RA20236E")
        assert len(blocks) > 0

        sections = [b.section for b in blocks]
        assert "abstract" in sections
        assert "experimental" in sections
        assert "results" in sections
        assert "figure_caption" in sections

        # Verify all blocks have valid paper_id
        for b in blocks:
            assert b.paper_id == paper_id("10.1039/C6RA20236E")

        # Verify byte offsets are valid
        for b in blocks:
            assert b.byte_start >= 0
            assert b.byte_end > b.byte_start

    def test_flushes_trailing_text(self, tmp_path):
        md = tmp_path / "test.md"
        md.write_text(
            "1. Intro\nSome text.\n",
            encoding="utf-8",
        )
        blocks = parse_document(md, "10.1234/test")
        assert len(blocks) == 1
        assert "Some text" in blocks[0].text
