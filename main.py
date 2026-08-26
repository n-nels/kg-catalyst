"""H₂-SCR Knowledge Graph — pipeline CLI.

Usage::

    python main.py                          # run full pipeline
    python main.py --stages DOCUMENT_PARSING,NORMALIZATION_LAYER
    python main.py --force                  # re-run everything
    python main.py --config path/to/config.yaml
    python main.py list-stages              # print available stages
"""

from __future__ import annotations

import argparse
import logging
import sys

from dotenv import load_dotenv

from src.orchestration import PipelineOrchestrator, STAGE_ORDER

logger = logging.getLogger(__name__)


def _setup_logging(verbose: bool = False) -> None:
    level = logging.DEBUG if verbose else logging.INFO
    logging.basicConfig(
        level=level,
        format="%(asctime)s [%(levelname)s] %(name)s: %(message)s",
        datefmt="%H:%M:%S",
    )


def main() -> None:
    parser = argparse.ArgumentParser(
        description="H₂-SCR Knowledge Graph Pipeline",
    )
    parser.add_argument(
        "--config",
        type=str,
        default=None,
        help="Path to YAML config file (default: configs/default.yaml)",
    )
    parser.add_argument(
        "--stages",
        type=str,
        default=None,
        help=(
            "Comma-separated stage names to run "
            f"(default: all). Available: {', '.join(STAGE_ORDER)}"
        ),
    )
    parser.add_argument(
        "--force",
        action="store_true",
        help="Re-run stages even if output already exists",
    )
    parser.add_argument(
        "--verbose",
        action="store_true",
        help="Enable debug-level logging",
    )

    subparsers = parser.add_subparsers(dest="command")

    # ``list-stages`` subcommand
    subparsers.add_parser(
        "list-stages",
        help="Print available pipeline stages and exit",
    )

    args = parser.parse_args()

    _setup_logging(verbose=args.verbose)

    # Load .env (OPENAI_API_KEY, ANTHROPIC_API_KEY, NEO4J_*) into os.environ
    # before the orchestrator is built so LiteLLM / Neo4j pick them up.
    load_dotenv()

    # Handle subcommands
    if args.command == "list-stages":
        print("Available pipeline stages (in order):")
        for i, stage in enumerate(STAGE_ORDER, 1):
            print(f"  {i:2d}. {stage}")
        return

    # Resolve stage filter
    stages: list[str] | None = None
    if args.stages:
        stages = [s.strip().upper() for s in args.stages.split(",")]

    # Build and run orchestrator
    orchestrator = PipelineOrchestrator(config=args.config)
    try:
        orchestrator.run_all(force=args.force, stages=stages)
    except KeyboardInterrupt:
        logger.warning("Pipeline interrupted by user.")
        sys.exit(1)
    finally:
        orchestrator.close()


if __name__ == "__main__":
    main()
