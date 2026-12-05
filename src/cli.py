"""Command-line interface for deterministic bond pricing, elasticity, and benchmarks."""

from __future__ import annotations

import argparse
from dataclasses import asdict
from decimal import Decimal
import json
from pathlib import Path
import sys
from typing import Any

from src.benchmark import BenchmarkReport, run_benchmark
from src.elasticity import compute_elasticity
from src.models import (
    BondPricingResult,
    BondTermSheet,
    DemandShockInput,
    ElasticityResult,
    configure_decimal_context,
    round_currency,
    round_metric,
    round_rate,
)
from src.pricing import price_bond, solve_ytm

configure_decimal_context()

DEFAULT_DATA_PATH = Path(__file__).resolve().parent.parent / "data" / "sample_bonds.json"


def _json_default(obj: Any) -> Any:
    if isinstance(obj, Decimal):
        return str(obj)
    if hasattr(obj, "isoformat"):
        return obj.isoformat()
    if hasattr(obj, "value"):
        return obj.value
    raise TypeError(f"Object of type {type(obj).__name__} is not JSON serializable")


def load_bonds_from_json(path: Path) -> list[BondTermSheet]:
    """Load BondTermSheet records from JSON without ever touching binary floats."""
    with path.open("r", encoding="utf-8") as handle:
        raw = json.load(handle, parse_float=Decimal, parse_int=Decimal)

    records = raw["bonds"] if isinstance(raw, dict) and "bonds" in raw else raw
    bonds: list[BondTermSheet] = []
    for item in records:
        shock_raw = item.get("demand_shock")
        shock = (
            DemandShockInput(
                base_quantity=shock_raw["base_quantity"],
                shocked_quantity=shock_raw["shocked_quantity"],
                shocked_yield=shock_raw.get("shocked_yield"),
                shocked_price=shock_raw.get("shocked_price"),
            )
            if shock_raw is not None
            else None
        )
        bonds.append(
            BondTermSheet(
                bond_id=item["bond_id"],
                issuer=item.get("issuer", "Corporate"),
                issue_date=item["issue_date"],
                settlement_date=item["settlement_date"],
                maturity_date=item["maturity_date"],
                face_value=item["face_value"],
                coupon_rate=item["coupon_rate"],
                frequency=item["frequency"],
                day_count=item["day_count"],
                market_yield=item.get("market_yield"),
                market_clean_price=item.get("market_clean_price"),
                demand_shock=shock,
            )
        )
    return bonds


def evaluate_portfolio(
    bonds: list[BondTermSheet],
) -> list[dict[str, Any]]:
    """Run pricing, YTM round-trip check, and elasticity for every bond."""
    results: list[dict[str, Any]] = []
    for bond in bonds:
        pricing: BondPricingResult = price_bond(bond)
        ytm_roundtrip = solve_ytm(bond, pricing.clean_price, price_type="clean")
        ytm_error = abs(ytm_roundtrip - pricing.yield_to_maturity)
        elasticity: ElasticityResult = compute_elasticity(
            bond, pricing_result=pricing, yield_shock_bps="50"
        )
        results.append(
            {
                "bond_id": bond.bond_id,
                "issuer": bond.issuer,
                "day_count": bond.day_count.value,
                "frequency": bond.frequency,
                "face_value": round_currency(bond.face_value),
                "coupon_rate": round_rate(bond.coupon_rate),
                "ytm": round_rate(pricing.yield_to_maturity),
                "ytm_roundtrip_abs_err": str(ytm_error.normalize()),
                "dirty_price": round_currency(pricing.dirty_price, 4),
                "clean_price": round_currency(pricing.clean_price, 4),
                "accrued_interest": round_currency(pricing.accrued_interest, 4),
                "macaulay_duration": round_metric(pricing.macaulay_duration),
                "modified_duration": round_metric(pricing.modified_duration),
                "convexity": round_metric(pricing.convexity),
                "dv01": round_currency(pricing.dv01, 4),
                "cash_flow_count": len(pricing.cash_flows),
                "yield_price_elasticity": round_metric(elasticity.yield_price_elasticity),
                "demand_price_elasticity": (
                    round_metric(elasticity.demand_price_elasticity)
                    if elasticity.demand_price_elasticity is not None
                    else None
                ),
                "demand_regime": elasticity.demand_regime,
            }
        )
    return results


def _print_portfolio_table(rows: list[dict[str, Any]]) -> None:
    print("\n=== YUBI HIGH-PRECISION BOND PRICING ENGINE: SAMPLE PORTFOLIO ===")
    header = (
        f"{'Bond ID':<17} {'Conv':<7} {'Freq':>4} {'YTM':>10} "
        f"{'Clean Px':>12} {'Dirty Px':>12} {'Accrued':>10} "
        f"{'ModDur':>8} {'Convex':>10} {'YldElast':>9} {'DemElast':>9}"
    )
    print(header)
    print("-" * len(header))
    for r in rows:
        dem = (
            f"{r['demand_price_elasticity']}"
            if r["demand_price_elasticity"] is not None
            else "N/A"
        )
        print(
            f"{r['bond_id']:<17} {r['day_count']:<7} {r['frequency']:>4} "
            f"{str(r['ytm']):>10} {str(r['clean_price']):>12} {str(r['dirty_price']):>12} "
            f"{str(r['accrued_interest']):>10} {str(r['modified_duration']):>8} "
            f"{str(r['convexity']):>10} {str(r['yield_price_elasticity']):>9} {dem:>9}"
        )


def _print_benchmark_report(report: BenchmarkReport) -> None:
    print("\n=== SYNTHETIC BENCHMARK & INVARIANT STRESS VERIFICATION ===")
    print(f"Portfolio Size       : {report.bond_count} bonds (seed={report.seed})")
    print(f"Total Wall Time      : {report.total_elapsed_ms:.3f} ms")
    print(f"Valuation Throughput : {report.throughput_bonds_per_sec:.2f} bonds/sec")
    print(
        f"Latency Percentiles  : p50={report.p50_ms:.4f} ms | "
        f"p95={report.p95_ms:.4f} ms | p99={report.p99_ms:.4f} ms | "
        f"mean={report.mean_ms:.4f} ms"
    )
    print(
        f"Invariants Checked   : {report.invariants_passed}/{report.invariants_checked} passed "
        f"({report.invariants_failed} failed)"
    )


def build_parser() -> argparse.ArgumentParser:
    """Build CLI argument parser."""
    parser = argparse.ArgumentParser(
        prog="yubi-bond-engine",
        description="Deterministic High-Precision Decimal Bond Pricing & Elasticity Engine",
    )
    sub = parser.add_subparsers(dest="command", required=True)

    price_cmd = sub.add_parser("price", help="Price bonds from a JSON file.")
    price_cmd.add_argument("--input", type=Path, default=DEFAULT_DATA_PATH)
    price_cmd.add_argument("--json", action="store_true", help="Emit JSON output.")

    bench_cmd = sub.add_parser("benchmark", help="Run synthetic portfolio benchmark.")
    bench_cmd.add_argument("--count", type=int, default=500)
    bench_cmd.add_argument("--seed", type=int, default=42)
    bench_cmd.add_argument("--json", action="store_true", help="Emit JSON output.")

    all_cmd = sub.add_parser(
        "run-all", help="Run sample valuation, elasticity, and synthetic benchmark."
    )
    all_cmd.add_argument("--input", type=Path, default=DEFAULT_DATA_PATH)
    all_cmd.add_argument("--count", type=int, default=500)
    all_cmd.add_argument("--seed", type=int, default=42)
    all_cmd.add_argument("--json", action="store_true", help="Emit JSON output.")
    return parser


def main(argv: list[str] | None = None) -> int:
    """CLI entrypoint."""
    parser = build_parser()
    args = parser.parse_args(argv)

    if args.command == "price":
        bonds = load_bonds_from_json(args.input)
        rows = evaluate_portfolio(bonds)
        if args.json:
            print(json.dumps({"bonds": rows}, indent=2, default=_json_default))
        else:
            _print_portfolio_table(rows)
        return 0

    if args.command == "benchmark":
        report = run_benchmark(count=args.count, seed=args.seed, verify_invariants=True)
        if args.json:
            print(json.dumps(asdict(report), indent=2))
        else:
            _print_benchmark_report(report)
        return 0 if report.invariants_failed == 0 else 1

    if args.command == "run-all":
        bonds = load_bonds_from_json(args.input)
        rows = evaluate_portfolio(bonds)
        report = run_benchmark(count=args.count, seed=args.seed, verify_invariants=True)
        if args.json:
            print(
                json.dumps(
                    {"portfolio": rows, "benchmark": asdict(report)},
                    indent=2,
                    default=_json_default,
                )
            )
        else:
            _print_portfolio_table(rows)
            _print_benchmark_report(report)
        return 0 if report.invariants_failed == 0 else 1

    return 1


if __name__ == "__main__":
    sys.exit(main())
