"""Command line: ``aqpipe run [--days N]``."""

from __future__ import annotations

import argparse
import logging
import sys

from aqpipe.config import Settings
from aqpipe.pipeline import run


def main(argv: list[str] | None = None) -> int:
    for stream in (sys.stdout, sys.stderr):
        if hasattr(stream, "reconfigure"):
            stream.reconfigure(encoding="utf-8")
    parser = argparse.ArgumentParser(prog="aqpipe", description="Air quality ELT pipeline")
    sub = parser.add_subparsers(dest="command", required=True)
    p = sub.add_parser("run", help="extract, load, transform, check and report")
    p.add_argument("--days", type=int, default=30, help="history to keep up to date (max 92)")
    args = parser.parse_args(argv)

    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(message)s")
    summary = run(Settings.from_env(), days=min(args.days, 92))

    print(
        f"\n{len(summary.files)} raw files, {summary.rows_loaded} rows loaded, "
        f"{summary.rows_skipped} invalid values skipped"
    )
    for check in summary.checks:
        print(f"  [{check.status.upper():4}] {check.name:<20} {check.detail}")
    print(f"Report: {summary.report}")
    return 0 if summary.ok else 1


if __name__ == "__main__":
    raise SystemExit(main())
