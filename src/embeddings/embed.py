"""Embedding runner — orchestrates embedding generation for a loaded paper.

Public API::

    runner = EmbeddingRunner(driver, database="neo4j", config=config)
    receipt = runner.run_paper(paper_id, doi_slug)
"""

from __future__ import annotations

import logging
import time
from typing import Any, Optional

from schemas.manifests import EmbeddingReceipt
from schemas.versions import EMBEDDING_VERSION

from .cypher import (
    CREATE_VECTOR_INDEX,
    FETCH_CATALYSTS_WITH_METALS,
    FETCH_FIRST_BLOCK,
    FETCH_PAPER,
    FETCH_PARSED_BLOCKS,
    FETCH_TEST_CONDITION_CATALYST,
    FETCH_TEST_CONDITION_FEED,
    FETCH_TEST_CONDITIONS,
    SET_CATALYST_EMBEDDING,
    SET_PARSED_BLOCK_EMBEDDING,
    SET_PAPER_EMBEDDING,
    SET_TEST_CONDITION_EMBEDDING,
)
from .text import (
    compose_catalyst_text,
    compose_paper_text,
    compose_parsedblock_text,
    compose_testcondition_text,
)

logger = logging.getLogger(__name__)


# ---------------------------------------------------------------------------
# Default config values
# ---------------------------------------------------------------------------

_DEFAULT_CONFIG: dict[str, Any] = {
    "model_name": "openai/text-embedding-3-small",
    "api_base": None,
    "dimensions": 1536,
    "batch_size": 64,
    "embedding_version": EMBEDDING_VERSION,
}


# ---------------------------------------------------------------------------
# Vector index definitions
# ---------------------------------------------------------------------------

_VECTOR_INDEXES: list[dict[str, Any]] = [
    {"index_name": "paper_embedding", "node_label": "Paper", "dimensions_key": "dimensions"},
    {"index_name": "testcondition_embedding", "node_label": "TestCondition", "dimensions_key": "dimensions"},
    {"index_name": "parsedblock_embedding", "node_label": "ParsedBlock", "dimensions_key": "dimensions"},
    {"index_name": "catalyst_embedding", "node_label": "Catalyst", "dimensions_key": "dimensions"},
]


# ---------------------------------------------------------------------------
# EmbeddingRunner
# ---------------------------------------------------------------------------

class EmbeddingRunner:
    """Embedding generation orchestrator.

    Args:
        driver: ``neo4j.Driver`` instance.
        database: Neo4j database name (default ``"neo4j"``).
        config: Embedding config dict (from ``configs/default.yaml``).
        embed_fn: Optional callable ``(texts: list[str]) -> list[list[float]]``
            for testing.  When None, uses LiteLLM embedding API.
    """

    def __init__(
        self,
        driver: Any,
        database: str = "neo4j",
        config: Optional[dict[str, Any]] = None,
        embed_fn: Optional[Any] = None,
    ) -> None:
        self._driver = driver
        self._database = database
        self._cfg: dict[str, Any] = {**_DEFAULT_CONFIG, **(config or {})}
        self._embed_fn = embed_fn

    # ------------------------------------------------------------------
    # Public API
    # ------------------------------------------------------------------

    def ensure_indexes(self) -> None:
        """Create vector indexes if they don't already exist."""
        dims = self._cfg["dimensions"]
        with self._driver.session(database=self._database) as session:
            for idx in _VECTOR_INDEXES:
                session.run(
                    CREATE_VECTOR_INDEX,
                    index_name=idx["index_name"],
                    node_label=idx["node_label"],
                    dimensions=dims,
                )
        logger.info("Vector indexes ensured (dimensions=%d)", dims)

    def run_paper(
        self,
        paper_id: str,
        doi_slug: str,
    ) -> EmbeddingReceipt:
        """Generate embeddings for all nodes belonging to one paper.

        Targets: Paper, TestCondition (narrative summary), ParsedBlock,
        Catalyst (compositional).
        """
        t0 = time.monotonic()
        model_name = self._cfg["model_name"]
        dimensions = self._cfg["dimensions"]
        embedding_version = self._cfg["embedding_version"]

        papers_embedded = 0
        test_conditions_embedded = 0
        parsed_blocks_embedded = 0
        catalysts_embedded = 0

        with self._driver.session(database=self._database) as session:
            # --- Paper embedding ---
            paper_rows = self._fetch(session, FETCH_PAPER, paper_id=paper_id)
            first_block_rows = self._fetch(session, FETCH_FIRST_BLOCK, paper_id=paper_id)
            if paper_rows:
                paper_text = compose_paper_text(
                    paper_rows[0],
                    first_block_text=first_block_rows[0]["text"] if first_block_rows else None,
                )
                embedding = self._embed(paper_text)
                self._set_embedding(
                    session, SET_PAPER_EMBEDDING,
                    node_id=paper_rows[0]["id"],
                    embedding=embedding,
                    model_name=model_name,
                    embedding_version=embedding_version,
                )
                papers_embedded = 1

            # --- TestCondition embeddings ---
            tc_rows = self._fetch(session, FETCH_TEST_CONDITIONS, paper_id=paper_id)
            tc_texts: list[str] = []
            tc_ids: list[str] = []
            for tc in tc_rows:
                tc_id = tc["id"]

                catalyst_rows = self._fetch(
                    session, FETCH_TEST_CONDITION_CATALYST, tc_id=tc_id,
                )
                feed_rows = self._fetch(
                    session, FETCH_TEST_CONDITION_FEED, tc_id=tc_id,
                )

                text = compose_testcondition_text(
                    tc,
                    catalyst=catalyst_rows[0] if catalyst_rows else None,
                    feed=feed_rows[0] if feed_rows else None,
                )
                tc_texts.append(text)
                tc_ids.append(tc_id)

            if tc_texts:
                embeddings = self._embed_batch(tc_texts)
                for tc_id, emb in zip(tc_ids, embeddings):
                    self._set_embedding(
                        session, SET_TEST_CONDITION_EMBEDDING,
                        node_id=tc_id,
                        embedding=emb,
                        model_name=model_name,
                        embedding_version=embedding_version,
                    )
                test_conditions_embedded = len(tc_texts)

            # --- ParsedBlock embeddings ---
            block_rows = self._fetch(session, FETCH_PARSED_BLOCKS, paper_id=paper_id)
            block_texts: list[str] = []
            block_ids: list[str] = []
            for block in block_rows:
                text = compose_parsedblock_text(block)
                if text.strip():
                    block_texts.append(text)
                    block_ids.append(block["block_id"])

            if block_texts:
                embeddings = self._embed_batch(block_texts)
                for block_id, emb in zip(block_ids, embeddings):
                    self._set_embedding(
                        session, SET_PARSED_BLOCK_EMBEDDING,
                        node_id=block_id,
                        embedding=emb,
                        model_name=model_name,
                        embedding_version=embedding_version,
                    )
                parsed_blocks_embedded = len(block_texts)

            # --- Catalyst embeddings (global scope, deduped) ---
            cat_rows = self._fetch(session, FETCH_CATALYSTS_WITH_METALS)
            cat_texts: list[str] = []
            cat_ids: list[str] = []
            for cat in cat_rows:
                text = compose_catalyst_text(cat)
                if text.strip():
                    cat_texts.append(text)
                    cat_ids.append(cat["id"])

            if cat_texts:
                embeddings = self._embed_batch(cat_texts)
                for cat_id, emb in zip(cat_ids, embeddings):
                    self._set_embedding(
                        session, SET_CATALYST_EMBEDDING,
                        node_id=cat_id,
                        embedding=emb,
                        model_name=model_name,
                        embedding_version=embedding_version,
                    )
                catalysts_embedded = len(cat_texts)

        wall_time = time.monotonic() - t0
        receipt = EmbeddingReceipt(
            paper_id=paper_id,
            doi_slug=doi_slug,
            papers_embedded=papers_embedded,
            test_conditions_embedded=test_conditions_embedded,
            parsed_blocks_embedded=parsed_blocks_embedded,
            catalysts_embedded=catalysts_embedded,
            model_name=model_name,
            dimensions=dimensions,
            embedding_version=embedding_version,
            wall_time_s=round(wall_time, 3),
        )

        logger.info(
            "Embedding %s: P=%d TC=%d PB=%d C=%d (%.3fs)",
            paper_id,
            papers_embedded,
            test_conditions_embedded,
            parsed_blocks_embedded,
            catalysts_embedded,
            receipt.wall_time_s or 0,
        )

        return receipt

    # ------------------------------------------------------------------
    # Private helpers
    # ------------------------------------------------------------------

    def _fetch(
        self, session: Any, query: str, **params: Any,
    ) -> list[dict[str, Any]]:
        """Execute a Cypher query and return records as list of dicts."""
        result = session.run(query, **params)
        return [dict(record) for record in result]

    def _set_embedding(
        self,
        session: Any,
        query: str,
        node_id: str,
        embedding: list[float],
        model_name: str,
        embedding_version: str,
    ) -> None:
        """Write an embedding vector onto a node."""
        session.run(
            query,
            id=node_id,
            embedding=embedding,
            embedding_model=model_name,
            embedding_version=embedding_version,
        )

    def _embed(self, text: str) -> list[float]:
        """Embed a single text string."""
        results = self._embed_batch([text])
        return results[0]

    def _embed_batch(self, texts: list[str]) -> list[list[float]]:
        """Embed a batch of text strings.

        Uses the provided ``embed_fn`` for testing, or calls the LiteLLM
        embedding API in production.
        """
        if self._embed_fn is not None:
            return self._embed_fn(texts)

        # Production path: LiteLLM embedding API
        try:
            import litellm
        except ImportError:
            raise RuntimeError(
                "litellm is required for embedding API calls. "
                "Install with: pip install litellm"
            )

        embed_kwargs: dict[str, Any] = {
            "model": self._cfg["model_name"],
            "input": texts,
        }
        if self._cfg.get("api_base"):
            embed_kwargs["api_base"] = self._cfg["api_base"]

        response = litellm.embedding(**embed_kwargs)

        # LiteLLM returns OpenAI-compatible response
        return [item["embedding"] for item in response.data]
