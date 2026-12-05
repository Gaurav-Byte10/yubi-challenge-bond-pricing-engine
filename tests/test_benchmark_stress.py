"""Out-of-sample stress testing, determinism, and CLI integration tests."""

import json
from pathlib import Path
import subprocess
import sys

from src.benchmark import generate_synthetic_portfolio, run_benchmark
from src.pricing import price_bond


def test_synthetic_portfolio_stress_invariants() -> None:
    report = run_benchmark(count=500, seed=2026, verify_invariants=True)
    assert report.bond_count == 500
    assert report.invariants_checked == 2000
    assert report.invariants_failed == 0
    assert report.invariants_passed == 2000
    assert report.throughput_bonds_per_sec > 50.0
    assert report.total_elapsed_ms < 15000.0


def test_deterministic_reproducibility_across_runs() -> None:
    p1 = generate_synthetic_portfolio(count=50, seed=99)
    p2 = generate_synthetic_portfolio(count=50, seed=99)
    prices1 = [price_bond(b).dirty_price for b in p1]
    prices2 = [price_bond(b).dirty_price for b in p2]
    assert prices1 == prices2


def test_cli_run_all_json_end_to_end() -> None:
    repo_root = Path(__file__).resolve().parent.parent
    proc = subprocess.run(
        [sys.executable, "-m", "src.cli", "run-all", "--count", "100", "--json"],
        cwd=repo_root,
        capture_output=True,
        text=True,
        check=True,
    )
    payload = json.loads(proc.stdout)
    assert len(payload["portfolio"]) == 8
    assert payload["benchmark"]["bond_count"] == 100
    assert payload["benchmark"]["invariants_failed"] == 0
    for row in payload["portfolio"]:
        assert float(row["ytm_roundtrip_abs_err"]) <= 1e-10
