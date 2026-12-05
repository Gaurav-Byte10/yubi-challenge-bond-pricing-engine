"""Cash-flow schedule generation with EOM preservation and stub-period handling."""

from __future__ import annotations

import calendar
from datetime import date
from decimal import Decimal

from src.day_count import period_fraction, year_fraction
from src.models import (
    BondTermSheet,
    CashFlow,
    CashFlowSchedule,
    configure_decimal_context,
)

configure_decimal_context()


def _is_month_end(d: date) -> bool:
    """Return True if `d` falls on the last calendar day of its month."""
    return d.day == calendar.monthrange(d.year, d.month)[1]


def _subtract_months(anchor: date, months: int, preserve_eom: bool) -> date:
    """Subtract `months` calendar months from `anchor`, clamping or preserving EOM."""
    total_months = anchor.year * 12 + (anchor.month - 1) - months
    year, month_zero = divmod(total_months, 12)
    month = month_zero + 1
    last_day = calendar.monthrange(year, month)[1]
    day = last_day if preserve_eom else min(anchor.day, last_day)
    return date(year, month, day)


def generate_cash_flow_schedule(bond: BondTermSheet) -> CashFlowSchedule:
    """Generate the future cash-flow schedule and accrued interest as of settlement_date."""
    months_per_period = 12 // bond.frequency
    preserve_eom = _is_month_end(bond.maturity_date) and _is_month_end(bond.issue_date)

    dates_desc: list[date] = [bond.maturity_date]
    step = 1
    while True:
        candidate = _subtract_months(
            bond.maturity_date, step * months_per_period, preserve_eom
        )
        if candidate <= bond.issue_date:
            theoretical_prev_before_issue = candidate
            break
        dates_desc.append(candidate)
        step += 1

    is_first_period_stub = theoretical_prev_before_issue < bond.issue_date
    boundaries = [bond.issue_date] + list(reversed(dates_desc))

    # Locate the coupon period enclosing bond.settlement_date
    prev_coupon_date = boundaries[0]
    next_coupon_date = boundaries[-1]
    in_first_period = False
    for idx in range(len(boundaries) - 1):
        p_start = boundaries[idx]
        p_end = boundaries[idx + 1]
        if p_start <= bond.settlement_date < p_end:
            prev_coupon_date = p_start
            next_coupon_date = p_end
            in_first_period = idx == 0
            break

    # Fractional period remaining until next_coupon_date
    if in_first_period and is_first_period_stub:
        # Stub periods measure remaining time relative to the full theoretical coupon cycle
        w = period_fraction(
            theoretical_prev_before_issue,
            bond.settlement_date,
            next_coupon_date,
            bond.day_count,
        )
        # period_fraction returns elapsed fraction; remaining fraction is 1 - elapsed
        stub_fraction_periods = Decimal("1") - w
    else:
        elapsed_frac = period_fraction(
            prev_coupon_date,
            bond.settlement_date,
            next_coupon_date,
            bond.day_count,
        )
        stub_fraction_periods = Decimal("1") - elapsed_frac

    accrued_fraction_years = year_fraction(
        prev_coupon_date, bond.settlement_date, bond.day_count
    )
    if bond.coupon_rate == Decimal("0"):
        accrued_interest = Decimal("0")
    else:
        accrued_interest = (
            bond.face_value * bond.coupon_rate * accrued_fraction_years
        )

    regular_coupon = (
        bond.face_value * bond.coupon_rate / Decimal(bond.frequency)
    )

    future_periods = [
        (boundaries[i], boundaries[i + 1], i == 0 and is_first_period_stub)
        for i in range(len(boundaries) - 1)
        if boundaries[i + 1] > bond.settlement_date
    ]

    flows: list[CashFlow] = []
    if bond.coupon_rate == Decimal("0"):
        num_periods = len(future_periods)
        t_periods = Decimal(num_periods - 1) + stub_fraction_periods
        t_years = t_periods / Decimal(bond.frequency)
        flows.append(
            CashFlow(
                period_index=num_periods,
                accrual_start=bond.issue_date,
                payment_date=bond.maturity_date,
                coupon_amount=Decimal("0"),
                principal_amount=bond.face_value,
                total_amount=bond.face_value,
                time_in_periods=t_periods,
                time_in_years=t_years,
                is_stub=is_first_period_stub,
            )
        )
    else:
        for k, (p_start, p_end, is_stub) in enumerate(future_periods, start=1):
            t_periods = Decimal(k - 1) + stub_fraction_periods
            t_years = t_periods / Decimal(bond.frequency)
            if is_stub:
                coupon_amt = (
                    bond.face_value
                    * bond.coupon_rate
                    * year_fraction(p_start, p_end, bond.day_count)
                )
            else:
                coupon_amt = regular_coupon
            principal_amt = (
                bond.face_value if p_end == bond.maturity_date else Decimal("0")
            )
            flows.append(
                CashFlow(
                    period_index=k,
                    accrual_start=p_start,
                    payment_date=p_end,
                    coupon_amount=coupon_amt,
                    principal_amount=principal_amt,
                    total_amount=coupon_amt + principal_amt,
                    time_in_periods=t_periods,
                    time_in_years=t_years,
                    is_stub=is_stub,
                )
            )

    return CashFlowSchedule(
        prev_coupon_date=prev_coupon_date,
        next_coupon_date=next_coupon_date,
        accrued_fraction_years=accrued_fraction_years,
        stub_fraction_periods=stub_fraction_periods,
        accrued_interest=accrued_interest,
        flows=tuple(flows),
    )
