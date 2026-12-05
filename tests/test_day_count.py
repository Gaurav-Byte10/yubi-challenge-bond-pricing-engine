"""Unit tests for 30/360, ACT/360, and ACT/365 day-count conventions."""

from datetime import date
from decimal import Decimal
import pytest

from src.day_count import day_count_days, period_fraction, year_fraction
from src.models import BondValidationError, DayCountConvention


def test_thirty_360_regular_and_eom_rules() -> None:
    # Exact 6-month coupon period on 15th
    assert day_count_days(date(2025, 1, 15), date(2025, 7, 15), DayCountConvention.THIRTY_360) == 180
    assert year_fraction(date(2025, 1, 15), date(2025, 7, 15), "30/360") == Decimal("0.5")

    # 31st-to-31st adjustment: Mar 31 -> Apr 30 = 30 days, Mar 30 -> Mar 31 = 0 days
    assert day_count_days(date(2025, 3, 30), date(2025, 3, 31), DayCountConvention.THIRTY_360) == 0
    assert day_count_days(date(2025, 3, 31), date(2025, 4, 30), DayCountConvention.THIRTY_360) == 30
    assert day_count_days(date(2025, 1, 31), date(2025, 7, 31), DayCountConvention.THIRTY_360) == 180

    # Leap-year February EOM rule: Feb 29, 2024 -> Aug 31, 2024 = 180 days (0.5 yr)
    assert day_count_days(date(2024, 2, 29), date(2024, 8, 31), DayCountConvention.THIRTY_360) == 180
    assert day_count_days(date(2024, 2, 29), date(2025, 2, 28), DayCountConvention.THIRTY_360) == 360

    # Non-EOM Feb 28 in leap year 2024 (2024 has 29 days in Feb)
    assert day_count_days(date(2024, 2, 28), date(2024, 3, 15), DayCountConvention.THIRTY_360) == 17


def test_act_360_and_act_365_leap_and_non_leap() -> None:
    # Full leap year 2024-01-01 to 2025-01-01 has 366 actual days
    assert day_count_days(date(2024, 1, 1), date(2025, 1, 1), DayCountConvention.ACT_360) == 366
    assert day_count_days(date(2024, 1, 1), date(2025, 1, 1), DayCountConvention.ACT_365) == 366

    yf_360 = year_fraction(date(2024, 1, 1), date(2025, 1, 1), DayCountConvention.ACT_360)
    yf_365 = year_fraction(date(2024, 1, 1), date(2025, 1, 1), DayCountConvention.ACT_365)
    assert yf_360 == Decimal(366) / Decimal(360)
    assert yf_365 == Decimal(366) / Decimal(365)
    assert yf_360 > yf_365

    # Non-leap year 2025-01-01 to 2026-01-01 has 365 actual days
    assert year_fraction(date(2025, 1, 1), date(2026, 1, 1), DayCountConvention.ACT_365) == Decimal("1")


def test_zero_days_and_invalid_date_order() -> None:
    d = date(2026, 6, 30)
    for conv in DayCountConvention:
        assert day_count_days(d, d, conv) == 0
        assert year_fraction(d, d, conv) == Decimal("0")

    with pytest.raises(BondValidationError):
        day_count_days(date(2026, 6, 30), date(2026, 6, 29), DayCountConvention.ACT_365)


def test_period_fraction_boundaries() -> None:
    start, mid, end = date(2026, 1, 1), date(2026, 4, 1), date(2026, 7, 1)
    assert period_fraction(start, start, end, DayCountConvention.ACT_365) == Decimal("0")
    assert period_fraction(start, end, end, DayCountConvention.ACT_365) == Decimal("1")
    frac = period_fraction(start, mid, end, DayCountConvention.ACT_365)
    assert frac == Decimal(90) / Decimal(181)

    with pytest.raises(BondValidationError):
        period_fraction(start, date(2025, 12, 31), end, DayCountConvention.ACT_365)
