"""DOCUMENT_PARSING — Parse .md into section-tagged blocks with byte-offset provenance.

Reads data/raw/{doi}.md, writes data/parsed/{doi_slug}.parsed.jsonl.
Output: one ParsedBlock per line in JSONL format.
"""

from __future__ import annotations

import logging
import re
from pathlib import Path

from schemas.ids import paper_id
from schemas.parsed import ParsedBlock, TableGrid

logger = logging.getLogger(__name__)

# ---------------------------------------------------------------------------
# Patterns
# ---------------------------------------------------------------------------

# Page header/footer patterns to strip
_PAGE_HEADER_FOOTER_PATTERNS: list[re.Pattern[str]] = [
    re.compile(r"^Page \d+ of \d+\s*$", re.MULTILINE),
    re.compile(r"^RSC Advances\s*$", re.MULTILINE),
    re.compile(r"^RSC Advances Accepted Manuscript\s*$", re.MULTILINE),
    re.compile(
        r"^Published on .+\. Downloaded by .+$", re.MULTILINE
    ),
    re.compile(r"^View Article Online\s*$", re.MULTILINE),
    re.compile(r"^DOI: 10\.\d{4,}/.+\s*$", re.MULTILINE),
    re.compile(r"^Similar content being viewed by others\s*$", re.MULTILINE),
    re.compile(r"^Graphical Abstract\s*$", re.MULTILINE),
    re.compile(r"^Accepted Article\s*$", re.MULTILINE),
    re.compile(r"^Access provided by .+\s*$", re.MULTILINE),
    re.compile(r"^Download chapter PDF\s*$", re.MULTILINE),
    re.compile(r"^Title: .+\s*$", re.MULTILINE),
    re.compile(r"^Source: .+\s*$", re.MULTILINE),
]

# Section headers (numbered sections and subsections)
_SECTION_RE = re.compile(
    r"^(?:\d+(?:\.\d+)*)\.\s+(.+)$",
    re.MULTILINE,
)

# Figure captions: "Fig. X." or "Figure X."
_FIGURE_CAPTION_RE = re.compile(
    r"^(?:Fig(?:ure)?\.?\s+\d+[\.\s].+)$",
    re.MULTILINE,
)

# Table headers: "Table X" or "Table X."
_TABLE_HEADER_RE = re.compile(
    r"^(?:Table\s+\d+[\.\s].+)$",
    re.MULTILINE,
)

# Abstract heading — standalone "Abstract" or inline label ("Abstract: ...",
# "Abstract. ..."). \b keeps "abstractly"/"abstracted" from matching.
_ABSTRACT_HEADER_RE = re.compile(r"^abstract\b", re.IGNORECASE)


def _strip_page_artifacts(text: str) -> str:
    """Remove page headers, footers, and repeated boilerplate."""
    for pattern in _PAGE_HEADER_FOOTER_PATTERNS:
        text = pattern.sub("\n", text)
    return text


def _classify_line(line: str) -> str | None:
    """Classify a line as a section header, figure caption, or table header.

    Returns the section label or None if not a structural element.
    """
    stripped = line.strip()
    if not stripped:
        return None

    if _FIGURE_CAPTION_RE.match(stripped):
        return "figure_caption"
    if _TABLE_HEADER_RE.match(stripped):
        return "table"
    if _SECTION_RE.match(stripped):
        return "section"
    # Abstract heading (standalone or inline label)
    if _ABSTRACT_HEADER_RE.match(stripped):
        return "section"

    return None


def _section_label_from_heading(heading: str) -> str:
    """Map a numbered section heading to a ParsedBlock section label.

    Heuristic: look for keywords in the heading text.
    """
    lower = heading.lower()

    if "abstract" in lower:
        return "abstract"
    if any(kw in lower for kw in ("experimental", "synthesis", "preparation", "characterization", "method")):
        return "experimental"
    if any(kw in lower for kw in ("result", "discussion", "performance", "activity")):
        return "results"

    return "other"


def _detect_pipe_table(lines: list[str]) -> TableGrid | None:
    """Detect and parse a markdown pipe-table from a block of lines.

    Returns TableGrid if a valid pipe table is found, else None.
    """
    if len(lines) < 2:
        return None

    # Find lines that look like pipe tables
    pipe_lines = [l for l in lines if "|" in l and l.strip().startswith("|")]
    if len(pipe_lines) < 2:
        return None

    # Parse headers from first pipe line
    header_line = pipe_lines[0]
    headers = [c.strip() for c in header_line.strip("|").split("|")]

    # Check for separator line (---|---|---)
    if len(pipe_lines) > 1 and re.match(r"^\|[\s\-:|]+\|$", pipe_lines[1]):
        data_start = 2
    else:
        data_start = 1

    # Parse data rows
    rows = []
    for line in pipe_lines[data_start:]:
        cells = [c.strip() for c in line.strip("|").split("|")]
        # Pad or truncate to match header count
        while len(cells) < len(headers):
            cells.append("")
        rows.append(cells[: len(headers)])

    return TableGrid(
        headers=headers,
        rows=rows,
        row_count=len(rows),
        col_count=len(headers),
    )


def parse_document(
    md_path: Path,
    paper_doi: str,
) -> list[ParsedBlock]:
    """Parse a .md file into section-tagged ParsedBlock list.

    Byte offsets refer to positions in the CLEANED text (after stripping
    page artifacts), not the raw file.
    """
    raw_text = md_path.read_text(encoding="utf-8")
    cleaned = _strip_page_artifacts(raw_text)

    paper_pid = paper_id(paper_doi)
    blocks: list[ParsedBlock] = []
    seq = 0

    # Split into lines and process sequentially
    lines = cleaned.split("\n")
    current_section = "other"
    current_block_lines: list[str] = []
    current_block_start = 0
    byte_offset = 0

    def _flush_block() -> None:
        nonlocal current_block_lines, current_block_start, seq
        text = "\n".join(current_block_lines).strip()
        if not text:
            return
        byte_end = byte_offset
        # Detect table structure for table sections
        table_struct = None
        if current_section == "table":
            table_struct = _detect_pipe_table(current_block_lines)

        blocks.append(
            ParsedBlock(
                block_id=f"{paper_pid}:block:{seq}",
                paper_id=paper_pid,
                section=current_section,
                byte_start=current_block_start,
                byte_end=byte_end,
                text=text,
                table_structure=table_struct,
                seq=seq,
            )
        )
        seq += 1
        current_block_lines = []

    for line in lines:
        classification = _classify_line(line)

        if classification == "section":
            # Flush previous block
            _flush_block()
            # Start new block at this line
            current_block_start = byte_offset
            current_section = _section_label_from_heading(line.strip())
            current_block_lines = [line]
            byte_offset += len(line) + 1  # +1 for newline
        elif classification == "figure_caption":
            _flush_block()
            current_block_start = byte_offset
            current_section = "figure_caption"
            current_block_lines = [line]
            byte_offset += len(line) + 1
        elif classification == "table":
            _flush_block()
            current_block_start = byte_offset
            current_section = "table"
            current_block_lines = [line]
            byte_offset += len(line) + 1
        else:
            # Continuation of current block
            if not current_block_lines:
                current_block_start = byte_offset
            current_block_lines.append(line)
            byte_offset += len(line) + 1

    # Flush final block
    _flush_block()

    return blocks
