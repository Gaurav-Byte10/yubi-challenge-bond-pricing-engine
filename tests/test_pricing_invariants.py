"""System invariant verification tests for pricing, YTM, duration, convexity, and elasticity."""

from datetime import date
from decimal import Decimal
import pytest

from src.elasticity import compute_elasticity
from src.models import BondTermSheet, DayCountConvention, DemandShockInput
from src.pricing import price_bond, price_from_yield, solve_ytm


@pytest.mark.parametrize("convention", list(DayCountConvention))
@pytest.mark.parametrize("frequency", [1, 2, 4, 12])
def test_monotonicity_price_decreases_with_yield(
    convention: DayCountConvention,
    frequency: int,
) -> None:
    bond = BondTermSheet(
        bond_id=f"MONO-{convention.value}-{frequency}",
        issue_date=date(2025, 1, 15),
        settlement_date=date(2026, 4, 20),
        maturity_date=date(2031, 1, 15),
        face_value=Decimal("1000"),
        coupon_rate=Decimal("0.075"),
        frequency=frequency,
        day_count=convention,
        market_yield=Decimal("0.07"),
    )
    yields = [Decimal("-0.01"), Decimal("0"), Decimal("0.04"), Decimal("0.075"), Decimal("0.15"), Decimal("0.25")]
    prices = [price_from_yield(bond, y).dirty_price for y in yields]
    for earlier, later in zip(prices, prices[1:]):
        assert isinstance(earlier, Decimal)
        assert earlier > later


@pytest.mark.parametrize("convention", list(DayCountConvention))
def test_clean_dirty_accrued_identity(convention: DayCountConvention) -> None:
    bond = BondTermSheet(
        bond_id=f"IDENTITY-{convention.value}",
        issue_date=date(2024, 3, 15),
        settlement_date=date(2026, 7, 11),
        maturity_date=date(2030, 3, 15),
        face_value=Decimal("10000"),
        coupon_rate=Decimal("0.0825"),
        frequency=2,
        day_count=convention,
        market_yield=Decimal("0.079"),
    )
    res = price_bond(bond)
    assert isinstance(res.dirty_price, Decimal)
    assert isinstance(res.clean_price, Decimal)
    assert isinstance(res.accrued_interest, Decimal)
    assert res.accrued_interest > Decimal("0")
    assert abs(res.dirty_price - (res.clean_price + res.accrued_interest)) <= Decimal("1e-35")


@pytest.mark.parametrize("convention", list(DayCountConvention))
@pytest.mark.parametrize("frequency", [1, 2, 4, 12])
def test_par_boundary_on_coupon_date(
    convention: DayCountConvention,
    frequency: int,
) -> None:
    coupon = Decimal("0.068")
    bond = BondTermSheet(
        bond_id=f"PAR-{convention.value}-{frequency}",
        issue_date=date(2025, 1, 15),
        settlement_date=date(2026, 1, 15),
        maturity_date=date(2030, 1, 15),
        face_value=Decimal("1000"),
        coupon_rate=coupon,
        frequency=frequency,
        day_count=convention,
        market_yield=coupon,
    )
    res = price_bond(bond)
    assert res.accrued_interest == Decimal("0")
    assert abs(res.clean_price - bond.face_value) <= Decimal("1e-35")
    assert abs(res.dirty_price - bond.face_value) <= Decimal("1e-35")


def test_zero_coupon_consistency() -> None:
    bond = BondTermSheet(
        bond_id="ZERO-PARITY",
        issue_date=date(2025, 1, 1),
        settlement_date=date(2026, 1, 1),
        maturity_date=date(2030, 1, 1),
        face_value=Decimal("1000"),
        coupon_rate=Decimal("0"),
        frequency=2,
        day_count=DayCountConvention.ACT_365,
        market_yield=Decimal("0.08"),
    )
    res = price_bond(bond)
    expected = Decimal("1000") / (Decimal("1.04") ** 8)
    assert res.accrued_interest == Decimal("0")
    assert res.clean_price == res.dirty_price
    assert abs(res.dirty_price - expected) <= Decimal("1e-35")

    # Zero yield => price equals face value
    zero_y = price_from_yield(bond, Decimal("0"))
    assert abs(zero_y.dirty_price - Decimal("1000")) <= Decimal("1e-35")


def test_duration_convexity_directional_taylor_bound() -> None:
    bond = BondTermSheet(
        bond_id="CONVEXITY-CHECK",
        issue_date=date(2024, 5, 1),
        settlement_date=date(2026, 8, 12),
        maturity_date=date(2036, 5, 1),
        face_value=Decimal("1000"),
        coupon_rate=Decimal("0.075"),
        frequency=2,
        day_count=DayCountConvention.ACT_365,
        market_yield=Decimal("0.08"),
    )
    base = price_bond(bond)
    assert base.macaulay_duration > base.modified_duration > Decimal("0")
    assert base.convexity > Decimal("0")

    for dy in (Decimal("-0.02"), Decimal("-0.005"), Decimal("0.005"), Decimal("0.02")):
        shifted = price_from_yield(bond, base.yield_to_maturity + dy)
        linear_approx = base.dirty_price * (Decimal("1") - base.modified_duration * dy)
        # Positive convexity guarantees actual price strictly exceeds linear duration tangent
        assert shifted.dirty_price > linear_approx

        taylor2 = base.dirty_price * (
            Decimal("1")
            - base.modified_duration * dy
            + Decimal("0.5") * base.convexity * (dy ** 2)
        )
        assert abs(shifted.dirty_price - taylor2) < abs(shifted.dirty_price - linear_approx)


def test_ytm_roundtrip_and_elasticity_consistency() -> None:
    bond = BondTermSheet(
        bond_id="YTM-ELAST",
        issue_date=date(2025, 1, 15),
        settlement_date=date(2026, 4, 15),
        maturity_date=date(2031, 1, 15),
        face_value=Decimal("1000"),
        coupon_rate=Decimal("0.07"),
        frequency=2,
        day_count=DayCountConvention.THIRTY_360,
        market_yield=Decimal("0.065"),
        demand_shock=DemandShockInput(
            base_quantity=Decimal("1000"),
            shocked_quantity=Decimal("940"),
            shocked_yield=Decimal("0.060"),
        ),
    )
    res = price_bond(bond)
    ytm_from_clean = solve_ytm(bond, res.clean_price, price_type="clean")
    ytm_from_dirty = solve_ytm(bond, res.dirty_price, price_type="dirty")
    assert abs(ytm_from_clean - Decimal("0.065")) <= Decimal("1e-12")
    assert abs(ytm_from_dirty - Decimal("0.065")) <= Decimal("1e-12")

    elast = compute_elasticity(bond, pricing_result=res)
    assert elast.yield_price_elasticity == -res.modified_duration * res.yield_to_maturity
    assert elast.demand_price_elasticity is not None
    # Price increases as yield falls (0.065 -> 0.060) while quantity falls (1000 -> 940), so negative demand elasticity
    assert elast.demand_price_elasticity < Decimal("0")
    expected_dp_pct = (elast.shocked_price - elast.base_price) / elast.base_price
    expected_dq_pct = Decimal("-60") / Decimal("1000")
    assert abs(elast.demand_price_elasticity - (expected_dq_pct / expected_dp_pct)) <= Decimal("1e-35")
