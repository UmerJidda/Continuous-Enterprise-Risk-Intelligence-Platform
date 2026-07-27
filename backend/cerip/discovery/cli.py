"""
Discovery CLI — Task 5.

Usage:
    python -m cerip discover gcp --project-id PROJECT_ID

The CLI is the composition root for the discovery pipeline:
  - builds the SQLAlchemy Session from DATABASE_URL
  - wires InventoryService via the existing bootstrap module
  - constructs GCPAuthenticator, collector, normalizer, and GCPDiscoveryService
  - runs the pipeline and prints a human-readable summary

Environment variables:
    DATABASE_URL  PostgreSQL connection string (required).
                  Example: postgresql://cerip:cerip@localhost:5432/cerip
    GOOGLE_APPLICATION_CREDENTIALS  Path to a service account JSON (optional;
                  falls back to gcloud ADC if unset).
"""

from __future__ import annotations

import argparse
import logging
import os
import sys

logging.basicConfig(
    level=logging.WARNING,
    format="%(levelname)s %(name)s: %(message)s",
)
# Show INFO from our own discovery modules without flooding the GCP SDK logs.
logging.getLogger("cerip.discovery").setLevel(logging.INFO)


def _build_gcp_service(db_url: str, project_id: str):  # type: ignore[return]
    """Wire the full GCP discovery pipeline from a database URL."""
    from sqlalchemy import create_engine
    from sqlalchemy.orm import sessionmaker

    from cerip.bootstrap import build_inventory_service
    from cerip.discovery.gcp.auth import GCPAuthenticator
    from cerip.discovery.gcp.collector import ComputeInstanceCollector
    from cerip.discovery.gcp.normalizer import ComputeInstanceNormalizer
    from cerip.discovery.gcp.service import GCPDiscoveryService

    engine = create_engine(db_url)
    Session = sessionmaker(bind=engine, autocommit=False, autoflush=False)
    session = Session()

    authenticator = GCPAuthenticator()
    collector = ComputeInstanceCollector(authenticator)
    normalizer = ComputeInstanceNormalizer()
    inventory_svc = build_inventory_service(session)
    discovery_svc = GCPDiscoveryService(inventory_svc, collector, normalizer)

    return discovery_svc, session


def cmd_discover_gcp(project_id: str) -> int:
    """Run GCP Compute Engine discovery and print a summary. Returns exit code."""
    db_url = os.environ.get("DATABASE_URL", "")
    if not db_url:
        print("ERROR: DATABASE_URL environment variable is not set.", file=sys.stderr)
        print(
            "Example: export DATABASE_URL=postgresql://cerip:cerip@localhost:5432/cerip",
            file=sys.stderr,
        )
        return 1

    print(f"\nDiscovery Run Started")
    print(f"  Provider : GCP")
    print(f"  Project  : {project_id}")
    print()

    try:
        service, session = _build_gcp_service(db_url, project_id)
    except Exception as exc:
        print(f"ERROR: Failed to initialise discovery pipeline: {exc}", file=sys.stderr)
        return 1

    try:
        from cerip.discovery.gcp.service import DiscoveryResult
        result: DiscoveryResult = service.run(project_id)
    except Exception as exc:
        print(f"ERROR: Discovery pipeline raised an unexpected error: {exc}", file=sys.stderr)
        return 1
    finally:
        session.commit()
        session.close()

    print(f"Found {result.assets_discovered} Compute Instance(s)")
    print(f"Persisted {result.assets_created + result.assets_updated} Asset(s)")
    print(f"  Created : {result.assets_created}")
    print(f"  Updated : {result.assets_updated}")

    if result.errors:
        print(f"\nWarnings ({len(result.errors)}):")
        for err in result.errors:
            print(f"  - {err}")

    run = result.run
    print(f"\nDiscovery Run Complete")
    print(f"  Run ID : {run.id}")
    print(f"  Status : {run.status.value}")
    if run.completed_at:
        duration = (run.completed_at - run.started_at).total_seconds()
        print(f"  Duration : {duration:.1f}s")
    print()

    return 0 if result.success else 1


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        prog="cerip discover",
        description="CERIP cloud discovery CLI",
    )
    subparsers = parser.add_subparsers(dest="provider", required=True)

    gcp_parser = subparsers.add_parser("gcp", help="Discover GCP resources")
    gcp_parser.add_argument(
        "--project-id",
        required=True,
        metavar="PROJECT_ID",
        help="GCP project ID to scan",
    )

    args = parser.parse_args(argv)

    if args.provider == "gcp":
        return cmd_discover_gcp(args.project_id)

    parser.print_help()
    return 1


if __name__ == "__main__":
    sys.exit(main())
