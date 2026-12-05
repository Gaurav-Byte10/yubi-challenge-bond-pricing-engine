"""Deterministic synthetic portfolio generator and latency/throughput benchmarks."""

from __future__ import annotations

from dataclasses import dataclass
from datetime import date, timedelta
from decimal import Decimal
import random
import time

import numpy as np

from src.elasticity import compute_elasticity
from src.models import (
    BondTermSheet,
    DayCountConvention,
    DemandShockInput,
    configure_decimal_context,
)
from src.pricing import price_bond, price_from_yield, solve_ytm
from src.schedule import generate_cash_flow_schedule

configure_decimal_context()


@dataclass(frozen=True)
class BenchmarkReport:
    """Quantitative benchmark and invariant verification summary."""

    bond_count: int
    seed: int
    total_elapsed_ms: float
    throughput_bonds_per_sec: float
    p50_ms: float
    p95_ms: float
    p99_ms: float
    mean_ms: float
    min_ms: float
    max_ms: float
    invariants_checked: int
    invariants_passed: int
    invariants_failed: int


def generate_synthetic_portfolio(
    count: int = 500,
    seed: int = 42,
) -> list[BondTermSheet]:
    """Generate a deterministic, out-of-sample portfolio of synthetic bonds."""
    rng = random.Random(seed)
    conventions = (
        DayCountConvention.THIRTY_360,
        DayCountConvention.ACT_360,
        DayCountConvention.ACT_365,
    )
    frequencies = (1, 2, 4, 12)
    base_issue_dates = (
        date(2024, 2, 29),
        date(2024, 1, 31),
        date(2024, 6, 15),
        date(2025, 3, 1),
        date(2025, 11, 30),
    )

    bonds: list[BondTermSheet] = []
    for idx in range(count):
        issue = rng.choice(base_issue_dates)
        settle_offset_days = rng.randint(0, 320)
        settlement = issue + timedelta(days=settle_offset_days)
        tenor_years = rng.randint(1, 20)
        # Ensure maturity is strictly after settlement even with leap-year Feb 29 issue dates
        mat_year = settlement.year + tenor_years
        mat_month = issue.month
        mat_day = min(issue.day, 28) if mat_month == 2 else issue.day
        maturity = date(mat_year, mat_month, mat_day)
        if maturity <= settlement:
            maturity = date(mat_year + 1, mat_month, mat_day)

        freq = rng.choice(frequencies)
        conv = rng.choice(conventions)
        face = Decimal(str(rng.choice((100, 1000, 10000, 100000))))

        # 10% zero-coupon bonds, 90% coupon-bearing
        if idx % 10 == 0:
            coupon_rate = Decimal("0")
        else:
            bps_coupon = rng.randint(150, 1150)
            coupon_rate = Decimal(bps_coupon) / Decimal("10000")

        bps_yield = rng.randint(100, 1300)
        mkt_yield = Decimal(bps_yield) / Decimal("10000")

        shock_bps = rng.choice((-100, -50, 25, 50, 100))
        shocked_yield = mkt_yield + Decimal(shock_bps) / Decimal("10000")
        base_qty = Decimal(str(rng.randint(500, 5000)))
        # Negative correlation with price (positive correlation with yield if inelastic/elastic)
        qty_delta_pct = Decimal(str(rng.randint(-15, 15))) / Decimal("100")
        if qty_delta_pct == Decimal("0"):
            qty_delta_pct = Decimal("0.05")
        shocked_qty = (base_qty * (Decimal("1") + qty_delta_pct)).quantize(Decimal("1"))

        bonds.append(
            BondTermSheet(
                bond_id=f"SYNTH-{idx + 1:04d}",
                issuer=f"Synthetic Issuer {idx % 25 + 1}",
                issue_date=issue,
                settlement_date=settlement,
                maturity_date=maturity,
                face_value=face,
                coupon_rate=coupon_rate,
                frequency=freq,
                day_count=conv,
                market_yield=mkt_yield,
                demand_shock=DemandShockInput(
                    base_quantity=base_qty,
                    shocked_quantity=shocked_qty,
                    shocked_yield=shocked_yield,
                ),
            )
        )
    return bonds


def run_benchmark(
    count: int = 500,
    seed: int = 42,
    verify_invariants: bool = True,
) -> BenchmarkReport:
    """Execute end-to-end pricing, YTM round-trip, elasticity, and invariant checks."""
    portfolio = generate_synthetic_portfolio(count=count, seed=seed)
    latencies_ns: list[int] = []
    invariants_checked = 0
    invariants_passed = 0
    invariants_failed = 0

    wall_start = time.perf_counter_ns()
    for bond in portfolio:
        t0 = time.perf_counter_ns()
        sched = generate_cash_flow_schedule(bond)
        res = price_bond(bond, schedule=sched)
        solved_y = solve_ytm(bond, res.clean_price, price_type="clean", schedule=sched)
        _ = compute_elasticity(bond, pricing_result=res, schedule=sched)
        t1 = time.perf_counter_ns()
        latencies_ns.append(t1 - t0)

        if verify_invariants:
            invariants_checked += 4
            # 1. Dirty = Clean + Accrued
            identity_ok = (
                abs(res.dirty_price - (res.clean_price + res.accrued_interest))
                <= Decimal("1e-24")
            )
            # 2. YTM round-trip parity
            ytm_ok = abs(solved_y - res.yield_to_maturity) <= Decimal("1e-10")
            # 3. Monotonicity (price strictly decreases for +1bp yield shift)
            up_shift = price_from_yield(
                bond, res.yield_to_maturity + Decimal("0.0001"), schedule=sched
            )
            mono_ok = up_shift.dirty_price < res.dirty_price
            # 4. Positive convexity bound for +50bp shift
            dy = Decimal("0.005")
            shift_50 = price_from_yield(
                bond, res.yield_to_maturity + dy, schedule=sched
            )
            linear_approx = res.dirty_price * (
                Decimal("1") - res.modified_duration * dy
            )
            conv_ok = res.convexity > Decimal("0") and shift_50.dirty_price > linear_approx

            for flag in (identity_ok, ytm_ok, mono_ok, conv_ok):
                if flag:
                    invariants_passed += 1
                else:
                    invariants_failed += 1

    wall_end = time.perf_counter_ns()
    latencies_ms = np.array(latencies_ns, dtype=np.float64) / 1_000_000.0
    valuation_elapsed_ms = float(np.sum(latencies_ms))
    total_elapsed_ms = (wall_end - wall_start) / 1_000_000.0
    throughput = (
        count / (valuation_elapsed_ms / 1000.0) if valuation_elapsed_ms > 0 else 0.0
    )

    return BenchmarkReport(
        bond_count=count,
        seed=seed,
        total_elapsed_ms=round(total_elapsed_ms, 3),
        throughput_bonds_per_sec=round(throughput, 2),
        p50_ms=round(float(np.percentile(latencies_ms, 50)), 4),
        p95_ms=round(float(np.percentile(latencies_ms, 95)), 4),
        p99_ms=round(float(np.percentile(latencies_ms, 99)), 4),
        mean_ms=round(float(np.mean(latencies_ms)), 4),
        min_ms=round(float(np.min(latencies_ms)), 4),
        max_ms=round(float(np.max(latencies_ms)), 4),
        invariants_checked=invariants_checked,
        invariants_passed=invariants_passed,
        invariants_failed=invariants_failed,
    )
