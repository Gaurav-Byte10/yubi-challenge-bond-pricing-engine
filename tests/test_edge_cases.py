"""Edge-case, calendar boundary, and adversarial input error handling tests."""

from datetime import date
from decimal import Decimal
import pytest

from src.elasticity import compute_elasticity
from src.models import (
    BondTermSheet,
    BondValidationError,
    ConvergenceError,
    DayCountConvention,
    DemandShockInput,
    PricingDomainError,
    to_decimal,
)
from src.pricing import price_bond, price_from_yield, solve_ytm
from src.schedule import generate_cash_flow_schedule


def test_leap_year_and_month_end_schedule_alignment() -> None:
    bond = BondTermSheet(
        bond_id="LEAP-EOM",
        issue_date=date(2024, 2, 29),
        settlement_date=date(2026, 2, 28),
        maturity_date=date(2028, 2, 29),
        face_value=Decimal("1000"),
        coupon_rate=Decimal("0.06"),
        frequency=2,
        day_count=DayCountConvention.THIRTY_360,
        market_yield=Decimal("0.06"),
    )
    sched = generate_cash_flow_schedule(bond)
    payment_dates = [cf.payment_date for cf in sched.flows]
    assert payment_dates == [
        date(2026, 8, 31),
        date(2027, 2, 28),
        date(2027, 8, 31),
        date(2028, 2, 29),
    ]
    assert all(not cf.is_stub for cf in sched.flows)
    # 2026-02-28 is a coupon date for EOM semi-annual schedule, so clean == par
    res = price_bond(bond)
    assert res.accrued_interest == Decimal("0")
    assert abs(res.clean_price - Decimal("1000")) <= Decimal("1e-35")


def test_short_stub_first_period_pricing() -> None:
    bond = BondTermSheet(
        bond_id="SHORT-STUB",
        issue_date=date(2026, 2, 10),
        settlement_date=date(2026, 2, 10),
        maturity_date=date(2028, 6, 15),
        face_value=Decimal("1000"),
        coupon_rate=Decimal("0.08"),
        frequency=2,
        day_count=DayCountConvention.ACT_365,
        market_yield=Decimal("0.08"),
    )
    sched = generate_cash_flow_schedule(bond)
    assert sched.flows[0].is_stub is True
    assert sched.flows[0].payment_date == date(2026, 6, 15)
    assert sched.flows[0].coupon_amount < Decimal("40")
    assert sched.stub_fraction_periods < Decimal("1")
    res = price_bond(bond)
    assert res.accrued_interest == Decimal("0")
    assert res.dirty_price > Decimal("0")


def test_extreme_yields_and_high_yield_ytm_solver() -> None:
    bond = BondTermSheet(
        bond_id="HIGH-YIELD",
        issue_date=date(2025, 1, 1),
        settlement_date=date(2026, 3, 10),
        maturity_date=date(2029, 1, 1),
        face_value=Decimal("1000"),
        coupon_rate=Decimal("0.05"),
        frequency=2,
        day_count=DayCountConvention.ACT_365,
        market_yield=Decimal("0.85"),
    )
    res = price_bond(bond)
    solved = solve_ytm(bond, res.dirty_price, price_type="dirty")
    assert abs(solved - Decimal("0.85")) <= Decimal("1e-11")


def test_forbids_binary_float_inputs() -> None:
    with pytest.raises(PricingDomainError):
        to_decimal(0.075, "coupon_rate")

    with pytest.raises(PricingDomainError):
        BondTermSheet(
            bond_id="FLOAT-REJECT",
            issue_date=date(2025, 1, 1),
            settlement_date=date(2026, 1, 1),
            maturity_date=date(2028, 1, 1),
            face_value=1000.0,  # type: ignore[arg-type]
            coupon_rate=Decimal("0.05"),
            frequency=2,
            day_count=DayCountConvention.ACT_365,
            market_yield=Decimal("0.05"),
        )


@pytest.mark.parametrize(
    "kwargs",
    [
        # maturity <= settlement
        {
            "issue_date": date(2025, 1, 1),
            "settlement_date": date(2027, 1, 1),
            "maturity_date": date(2027, 1, 1),
            "face_value": Decimal("1000"),
            "coupon_rate": Decimal("0.05"),
            "frequency": 2,
            "day_count": DayCountConvention.ACT_365,
        },
        # settlement < issue
        {
            "issue_date": date(2026, 1, 1),
            "settlement_date": date(2025, 12, 31),
            "maturity_date": date(2028, 1, 1),
            "face_value": Decimal("1000"),
            "coupon_rate": Decimal("0.05"),
            "frequency": 2,
            "day_count": DayCountConvention.ACT_365,
        },
        # negative face value
        {
            "issue_date": date(2025, 1, 1),
            "settlement_date": date(2026, 1, 1),
            "maturity_date": date(2028, 1, 1),
            "face_value": Decimal("-1000"),
            "coupon_rate": Decimal("0.05"),
            "frequency": 2,
            "day_count": DayCountConvention.ACT_365,
        },
        # negative coupon rate
        {
            "issue_date": date(2025, 1, 1),
            "settlement_date": date(2026, 1, 1),
            "maturity_date": date(2028, 1, 1),
            "face_value": Decimal("1000"),
            "coupon_rate": Decimal("-0.01"),
            "frequency": 2,
            "day_count": DayCountConvention.ACT_365,
        },
        # unsupported frequency
        {
            "issue_date": date(2025, 1, 1),
            "settlement_date": date(2026, 1, 1),
            "maturity_date": date(2028, 1, 1),
            "face_value": Decimal("1000"),
            "coupon_rate": Decimal("0.05"),
            "frequency": 3,
            "day_count": DayCountConvention.ACT_365,
        },
    ],
)
def test_invalid_term_sheet_raises_validation_error(kwargs: dict) -> None:
    with pytest.raises(BondValidationError):
        BondTermSheet(bond_id="BAD-BOND", market_yield=Decimal("0.05"), **kwargs)


def test_domain_and_convergence_errors() -> None:
    bond = BondTermSheet(
        bond_id="DOMAIN-ERR",
        issue_date=date(2025, 1, 1),
        settlement_date=date(2026, 1, 1),
        maturity_date=date(2028, 1, 1),
        face_value=Decimal("1000"),
        coupon_rate=Decimal("0.05"),
        frequency=1,
        day_count=DayCountConvention.ACT_365,
        market_yield=Decimal("0.05"),
    )
    # Yield <= -frequency implies non-positive discount factor
    with pytest.raises(PricingDomainError):
        price_from_yield(bond, Decimal("-1.0"))

    # Negative/zero target price for YTM
    with pytest.raises(PricingDomainError):
        solve_ytm(bond, Decimal("0"))

    # Impossible huge target price that exceeds achievable negative-yield bound
    with pytest.raises(ConvergenceError):
        solve_ytm(bond, Decimal("1e50"), price_type="dirty")

    # Tight iteration guard triggers clean ConvergenceError
    with pytest.raises(ConvergenceError):
        solve_ytm(bond, Decimal("1040"), price_type="dirty", max_iter=1)

    # Zero day-count remaining (30th to 31st under 30/360) has yield-invariant price
    zero_dc_bond = BondTermSheet(
        bond_id="ZERO-DC-30360",
        issue_date=date(2025, 3, 30),
        settlement_date=date(2026, 3, 30),
        maturity_date=date(2026, 3, 31),
        face_value=Decimal("1000"),
        coupon_rate=Decimal("0.05"),
        frequency=2,
        day_count=DayCountConvention.THIRTY_360,
        market_yield=Decimal("0.05"),
    )
    with pytest.raises(ConvergenceError):
        solve_ytm(zero_dc_bond, Decimal("1000"), price_type="dirty")

    # Zero price delta makes demand elasticity undefined
    zero_delta_bond = BondTermSheet(
        bond_id="ZERO-DELTA-ELAST",
        issue_date=date(2025, 1, 1),
        settlement_date=date(2026, 1, 1),
        maturity_date=date(2028, 1, 1),
        face_value=Decimal("1000"),
        coupon_rate=Decimal("0.05"),
        frequency=2,
        day_count=DayCountConvention.ACT_365,
        market_yield=Decimal("0.05"),
        demand_shock=DemandShockInput(
            base_quantity=Decimal("100"),
            shocked_quantity=Decimal("110"),
            shocked_yield=Decimal("0.05"),
        ),
    )
    with pytest.raises(PricingDomainError):
        compute_elasticity(zero_delta_bond)
