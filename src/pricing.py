"""High-precision Decimal bond pricing, YTM solver, duration, and convexity."""

from __future__ import annotations

from decimal import Decimal
from typing import Optional

from src.models import (
    BondPricingResult,
    BondTermSheet,
    BondValidationError,
    CashFlowSchedule,
    ConvergenceError,
    PricingDomainError,
    configure_decimal_context,
    to_decimal,
)
from src.schedule import generate_cash_flow_schedule

configure_decimal_context()

DEFAULT_YTM_TOL = Decimal("1e-12")
DEFAULT_MAX_ITER = 200


def _pv_and_dp_dy(
    schedule: CashFlowSchedule,
    frequency: int,
    yield_rate: Decimal,
) -> tuple[Decimal, Decimal]:
    """Lightweight evaluation of `(dirty_price, dP_dy)` using O(1) fractional pow."""
    freq = Decimal(frequency)
    base = Decimal("1") + yield_rate / freq
    if base <= Decimal("0"):
        raise PricingDomainError(
            f"Yield ({yield_rate}) yields non-positive discount base ({base}) for frequency {frequency}."
        )

    flows = schedule.flows
    if len(flows) == 1:
        cf = flows[0]
        df = base ** (-cf.time_in_periods)
        pv = cf.total_amount * df
        dp_dy = -(cf.time_in_periods / freq) * (pv / base)
        return pv, dp_dy

    inv_base = Decimal("1") / base
    df = base ** (-schedule.stub_fraction_periods)
    dirty_price = Decimal("0")
    dp_dy = Decimal("0")
    for cf in flows:
        pv = cf.total_amount * df
        dirty_price += pv
        dp_dy -= (cf.time_in_periods / freq) * (pv * inv_base)
        df *= inv_base
    return dirty_price, dp_dy


def _evaluate_schedule(
    schedule: CashFlowSchedule,
    frequency: int,
    yield_rate: Decimal,
) -> tuple[Decimal, Decimal, Decimal, Decimal]:
    """Return `(dirty_price, dP_dy, weighted_years_pv, convexity_numerator)`."""
    freq = Decimal(frequency)
    base = Decimal("1") + yield_rate / freq
    if base <= Decimal("0"):
        raise PricingDomainError(
            f"Yield ({yield_rate}) yields non-positive discount base ({base}) for frequency {frequency}."
        )

    flows = schedule.flows
    if len(flows) == 1:
        cf = flows[0]
        df = base ** (-cf.time_in_periods)
        pv = cf.total_amount * df
        dp_dy = -(cf.time_in_periods / freq) * (pv / base)
        weighted_years_pv = cf.time_in_years * pv
        convexity_num = cf.time_in_periods * (cf.time_in_periods + Decimal("1")) * pv
        return pv, dp_dy, weighted_years_pv, convexity_num

    inv_base = Decimal("1") / base
    df = base ** (-schedule.stub_fraction_periods)
    dirty_price = Decimal("0")
    dp_dy = Decimal("0")
    weighted_years_pv = Decimal("0")
    convexity_num = Decimal("0")

    for cf in flows:
        pv = cf.total_amount * df
        dirty_price += pv
        weighted_years_pv += cf.time_in_years * pv
        dp_dy -= (cf.time_in_periods / freq) * (pv * inv_base)
        convexity_num += cf.time_in_periods * (cf.time_in_periods + Decimal("1")) * pv
        df *= inv_base

    return dirty_price, dp_dy, weighted_years_pv, convexity_num


def price_from_yield(
    bond: BondTermSheet,
    yield_rate: Decimal | int | str,
    schedule: Optional[CashFlowSchedule] = None,
) -> BondPricingResult:
    """Compute dirty/clean price, accrued interest, durations, convexity, and DV01."""
    y = to_decimal(yield_rate, "yield_rate")
    sched = schedule if schedule is not None else generate_cash_flow_schedule(bond)
    dirty_price, _, weighted_years_pv, convexity_num = _evaluate_schedule(
        sched, bond.frequency, y
    )
    clean_price = dirty_price - sched.accrued_interest

    freq = Decimal(bond.frequency)
    base = Decimal("1") + y / freq

    if dirty_price <= Decimal("0"):
        raise PricingDomainError(f"Computed dirty price must be positive, got {dirty_price}.")

    macaulay_duration = weighted_years_pv / dirty_price
    modified_duration = macaulay_duration / base
    convexity = convexity_num / (dirty_price * (freq ** 2) * (base ** 2))
    dv01 = dirty_price * modified_duration * Decimal("0.0001")

    return BondPricingResult(
        bond_id=bond.bond_id,
        day_count=bond.day_count,
        yield_to_maturity=y,
        dirty_price=dirty_price,
        clean_price=clean_price,
        accrued_interest=sched.accrued_interest,
        macaulay_duration=macaulay_duration,
        modified_duration=modified_duration,
        convexity=convexity,
        dv01=dv01,
        cash_flows=sched.flows,
    )


def solve_ytm(
    bond: BondTermSheet,
    target_price: Decimal | int | str,
    price_type: str = "clean",
    schedule: Optional[CashFlowSchedule] = None,
    tol: Decimal = DEFAULT_YTM_TOL,
    max_iter: int = DEFAULT_MAX_ITER,
) -> Decimal:
    """Solve Yield-to-Maturity via bracketed Newton-Raphson with bisection fallback."""
    price_dec = to_decimal(target_price, "target_price")
    if price_dec <= Decimal("0"):
        raise PricingDomainError(f"target_price must be strictly positive, got {price_dec}.")
    mode = price_type.strip().lower()
    if mode not in {"clean", "dirty"}:
        raise BondValidationError(f"price_type must be 'clean' or 'dirty', got {price_type!r}.")

    sched = schedule if schedule is not None else generate_cash_flow_schedule(bond)
    target_dirty = (
        price_dec + sched.accrued_interest if mode == "clean" else price_dec
    )
    if target_dirty <= Decimal("0"):
        raise PricingDomainError(
            f"Implied dirty price must be strictly positive, got {target_dirty}."
        )

    # Check sensitivity: if all cash flows sit at t == 0, price is yield-invariant
    if all(cf.time_in_periods == Decimal("0") for cf in sched.flows):
        raise ConvergenceError(
            "Cannot solve YTM when all future cash flows have zero day-count time."
        )

    freq = Decimal(bond.frequency)
    y_min_domain = -freq

    # Bracket [y_low, y_high] such that P(y_low) >= target_dirty >= P(y_high)
    y_low = max(Decimal("-0.5"), y_min_domain + Decimal("0.0001"))
    pv_low, _ = _pv_and_dp_dy(sched, bond.frequency, y_low)
    step_eps = Decimal("0.01")
    while pv_low < target_dirty:
        step_eps /= Decimal("10")
        if step_eps < Decimal("1e-12"):
            raise ConvergenceError(
                f"Target dirty price ({target_dirty}) exceeds maximum achievable bond price."
            )
        y_low = y_min_domain + step_eps
        pv_low, _ = _pv_and_dp_dy(sched, bond.frequency, y_low)

    y_high = Decimal("0.5")
    pv_high, _ = _pv_and_dp_dy(sched, bond.frequency, y_high)
    for _ in range(25):
        if pv_high <= target_dirty:
            break
        y_high *= Decimal("2")
        pv_high, _ = _pv_and_dp_dy(sched, bond.frequency, y_high)
    if pv_high > target_dirty:
        raise ConvergenceError(
            f"Failed to bracket upper YTM bound for target dirty price ({target_dirty})."
        )

    if abs(pv_low - target_dirty) <= tol:
        return y_low
    if abs(pv_high - target_dirty) <= tol:
        return y_high

    y = (
        bond.coupon_rate
        if y_low < bond.coupon_rate < y_high
        else (y_low + y_high) / Decimal("2")
    )

    prev_width = y_high - y_low
    stagnant_newton_steps = 0

    for _ in range(max_iter):
        pv, dp_dy = _pv_and_dp_dy(sched, bond.frequency, y)
        err = pv - target_dirty
        if abs(err) <= tol:
            return y

        if err > Decimal("0"):
            y_low = y
        else:
            y_high = y

        width = y_high - y_low
        if width <= tol:
            return (y_low + y_high) / Decimal("2")

        if width > prev_width * Decimal("0.75"):
            stagnant_newton_steps += 1
        else:
            stagnant_newton_steps = 0
        prev_width = width

        y_next = (y_low + y_high) / Decimal("2")
        if stagnant_newton_steps < 2 and dp_dy != Decimal("0"):
            newton_candidate = y - err / dp_dy
            if y_low < newton_candidate < y_high:
                y_next = newton_candidate

        y = y_next

    raise ConvergenceError(
        f"YTM solver did not converge within {max_iter} iterations (bracket=[{y_low}, {y_high}])."
    )


def price_bond(
    bond: BondTermSheet,
    schedule: Optional[CashFlowSchedule] = None,
) -> BondPricingResult:
    """Price a BondTermSheet from either market_yield or market_clean_price."""
    sched = schedule if schedule is not None else generate_cash_flow_schedule(bond)
    if bond.market_yield is not None:
        return price_from_yield(bond, bond.market_yield, schedule=sched)
    if bond.market_clean_price is not None:
        ytm = solve_ytm(
            bond, bond.market_clean_price, price_type="clean", schedule=sched
        )
        return price_from_yield(bond, ytm, schedule=sched)
    raise BondValidationError(
        f"Bond {bond.bond_id!r} requires either market_yield or market_clean_price."
    )
