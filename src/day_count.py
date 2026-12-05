"""Deterministic day-count convention calculations using Decimal arithmetic."""

from __future__ import annotations

import calendar
from datetime import date
from decimal import Decimal

from src.models import (
    BondValidationError,
    DayCountConvention,
    configure_decimal_context,
    parse_date,
)

configure_decimal_context()


def _is_last_day_of_february(d: date) -> bool:
    """Return True if `d` is the last calendar day of February (28 or 29)."""
    return d.month == 2 and d.day == calendar.monthrange(d.year, 2)[1]


def day_count_days(
    start_date: date | str,
    end_date: date | str,
    convention: DayCountConvention | str,
) -> int:
    """Compute numerator day count between `start_date` and `end_date`.

    Supports:
    - 30/360 (US 30U/360 SIA/PSA with February EOM rule)
    - ACT/360 (Actual calendar days over 360)
    - ACT/365 (Actual calendar days over 365 Fixed)
    """
    start = parse_date(start_date, "start_date")
    end = parse_date(end_date, "end_date")
    if end < start:
        raise BondValidationError(
            f"end_date ({end}) cannot precede start_date ({start})."
        )
    if end == start:
        return 0

    conv = (
        convention
        if isinstance(convention, DayCountConvention)
        else DayCountConvention(str(convention).strip().upper())
    )

    if conv in (DayCountConvention.ACT_360, DayCountConvention.ACT_365):
        return (end - start).days

    # US 30U/360 (SIA / PSA Bond Basis)
    d1 = start.day
    d2 = end.day

    start_feb_eom = _is_last_day_of_february(start)
    end_feb_eom = _is_last_day_of_february(end)

    if start_feb_eom and end_feb_eom:
        d2 = 30
    if start_feb_eom or d1 == 31:
        d1 = 30
    if d2 == 31 and d1 == 30:
        d2 = 30

    return 360 * (end.year - start.year) + 30 * (end.month - start.month) + (d2 - d1)


def year_fraction(
    start_date: date | str,
    end_date: date | str,
    convention: DayCountConvention | str,
) -> Decimal:
    """Compute exact Decimal year fraction between two dates."""
    conv = (
        convention
        if isinstance(convention, DayCountConvention)
        else DayCountConvention(str(convention).strip().upper())
    )
    days = day_count_days(start_date, end_date, conv)
    denominator = (
        Decimal("365") if conv == DayCountConvention.ACT_365 else Decimal("360")
    )
    return Decimal(days) / denominator


def period_fraction(
    period_start: date | str,
    target_date: date | str,
    period_end: date | str,
    convention: DayCountConvention | str,
) -> Decimal:
    """Compute fractional progress `(target - period_start) / (period_end - period_start)`."""
    p_start = parse_date(period_start, "period_start")
    target = parse_date(target_date, "target_date")
    p_end = parse_date(period_end, "period_end")
    if not (p_start <= target <= p_end):
        raise BondValidationError(
            f"target_date ({target}) must lie within [{p_start}, {p_end}]."
        )
    if p_end == p_start:
        raise BondValidationError("period_end must be strictly after period_start.")

    full_period = year_fraction(p_start, p_end, convention)
    if full_period <= Decimal("0"):
        raise BondValidationError(
            f"Day-count period fraction is non-positive for [{p_start}, {p_end}] under {convention}."
        )
    elapsed = year_fraction(p_start, target, convention)
    return elapsed / full_period
