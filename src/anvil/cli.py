from __future__ import annotations

import argparse
import json
import sys
from typing import assert_never

from anvil.bench import format_bench, run_bench
from anvil.demo import run_demo
from anvil.governance_plane import run_audit_demo


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="anvil")
    sub = parser.add_subparsers(dest="command", required=True)

    bench = sub.add_parser("bench", help="Run adversarial and end-to-end control-plane scenarios")
    bench.add_argument("--json", action="store_true")

    sub.add_parser("demo", help="Run the three-blueprint showcase")

    audit = sub.add_parser("audit", help="Replay and tamper-check the governance ledger")
    audit.add_argument("--demo", action="store_true", required=True)

    args = parser.parse_args(argv)
    command = args.command
    match command:
        case "bench":
            summary = run_bench()
            if args.json:
                sys.stdout.write(json.dumps(summary, indent=2) + "\n")
            else:
                sys.stdout.write(format_bench(summary) + "\n")
            failed = summary["failed"]
            return 0 if failed == 0 else 1
        case "demo":
            sys.stdout.write(run_demo() + "\n")
            return 0
        case "audit":
            report = run_audit_demo()
            sys.stdout.write(json.dumps(report, indent=2) + "\n")
            if report["tamper_detected"] is True and report["replay_ok"] is True:
                return 0
            return 1
        case None:
            parser.error("command is required")
        case _:
            assert_never(command)
