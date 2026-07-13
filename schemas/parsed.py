"""ParsedBlock model — output of DOCUMENT_PARSING stage.

See docs/interface_contracts.md §Payload Model Sketches and docs/schema_spec.md §1.
"""

from __future__ import annotations

from typing import Literal, Optional

from pydantic import BaseModel, Field

from .versions import SCHEMA_VERSION


class TableGrid(BaseModel):
    """Detected markdown pipe-table structure."""

    headers: list[str] = Field(description="Column headers")
    rows: list[list[str]] = Field(description="Row data, each row a list of cell values")
    row_count: int = Field(description="Number of data rows (excluding header)")
    col_count: int = Field(description="Number of columns")


class ParsedBlock(BaseModel):
    """A section-tagged text block with byte-offset provenance.

    One ParsedBlock per line in the DOCUMENT_PARSING JSONL output.
    """

    block_id: str = Field(description="{paper_id}:block:{seq}")
    paper_id: str
    section: Literal[
        "abstract", "experimental", "results", "table", "figure_caption", "other"
    ]
    byte_start: int = Field(description="Byte offset in source .md (inclusive)")
    byte_end: int = Field(description="Byte offset in source .md (exclusive)")
    text: str = Field(description="Extracted text content of this block")
    table_structure: Optional[TableGrid] = Field(
        default=None, description="Structured table data, only when section='table'"
    )
    seq: int = Field(description="Sequence number, assigned by ascending (byte_start, byte_end)")
    schema_version: str = Field(default=SCHEMA_VERSION)
