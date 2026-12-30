from __future__ import annotations

from anvil.bench import SCENARIO_COUNT, run_bench
from anvil.cli import main


def test_bench_covers_thirty_plus_scenarios_and_full_catch() -> None:
    summary = run_bench()
    assert summary["scenarios"] >= 30
    assert summary["scenarios"] == SCENARIO_COUNT
    assert summary["failed"] == 0
    assert summary["catch_rate_pct"] == 100.0
    assert summary["caught"] == summary["adversarial"]


def test_cli_demo_and_audit(capsys: object) -> None:
    assert main(["demo"]) == 0
    assert main(["audit", "--demo"]) == 0
    assert main(["bench"]) == 0
