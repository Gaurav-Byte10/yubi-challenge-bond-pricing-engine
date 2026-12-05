"""Core domain models, configuration, and financial Decimal helpers."""

from __future__ import annotations

from dataclasses import dataclass
from datetime import date
from decimal import Decimal, ROUND_HALF_UP, getcontext
from enum import Enum
from typing import Optional, Union

HIGH_PRECISION_DIGITS = 50


def configure_decimal_context(prec: int = HIGH_PRECISION_DIGITS) -> None:
    """Configure thread-local Decimal arithmetic context for deterministic math."""
    ctx = getcontext()
    ctx.prec = prec
    ctx.rounding = ROUND_HALF_UP


configure_decimal_context()

DecimalLike = Union[Decimal, int, str]


class BondEngineError(Exception):
    """Base exception for all bond pricing engine domain and solver errors."""


class BondValidationError(BondEngineError):
    """Raised when term-sheet parameters or dates violate domain rules."""


class PricingDomainError(BondEngineError):
    """Raised when pricing, yield, or elasticity inputs are mathematically invalid."""


class ConvergenceError(BondEngineError):
    """Raised when the YTM root-finder fails to bracket or converge."""


class DayCountConvention(str, Enum):
    """Supported fixed-income day-count conventions."""

    THIRTY_360 = "30/360"
    ACT_360 = "ACT/360"
    ACT_365 = "ACT/365"


SUPPORTED_FREQUENCIES = frozenset({1, 2, 4, 12})


def to_decimal(value: DecimalLike, field_name: str = "value") -> Decimal:
    """Convert int, str, or Decimal to Decimal while strictly forbidding floats."""
    if isinstance(value, bool):
        raise BondValidationError(f"{field_name} cannot be a boolean.")
    if isinstance(value, float):
        raise PricingDomainError(
            f"Binary float is forbidden for '{field_name}'; pass Decimal, str, or int."
        )
    if isinstance(value, Decimal):
        if not value.is_finite():
            raise PricingDomainError(f"{field_name} must be finite, got {value}.")
        return value
    if isinstance(value, (int, str)):
        try:
            d = Decimal(str(value).strip()) if isinstance(value, str) else Decimal(value)
        except Exception as exc:  # noqa: BLE001
            raise BondValidationError(
                f"Invalid decimal representation for '{field_name}': {value!r}"
            ) from exc
        if not d.is_finite():
            raise PricingDomainError(f"{field_name} must be finite, got {d}.")
        return d
    raise BondValidationError(f"Unsupported type for '{field_name}': {type(value).__name__}")


def parse_date(value: Union[date, str], field_name: str = "date") -> date:
    """Parse an ISO-8601 date string (YYYY-MM-DD) or return an existing date."""
    if isinstance(value, date):
        return value
    if isinstance(value, str):
        try:
            return date.fromisoformat(value.strip())
        except ValueError as exc:
            raise BondValidationError(
                f"Invalid ISO date for '{field_name}': {value!r}"
            ) from exc
    raise BondValidationError(f"Invalid date type for '{field_name}': {type(value).__name__}")


def round_financial(value: Decimal, decimals: int) -> Decimal:
    """Round a Decimal to `decimals` places using ROUND_HALF_UP."""
    quantizer = Decimal("1") if decimals == 0 else Decimal(f"1e-{decimals}")
    return value.quantize(quantizer, rounding=ROUND_HALF_UP)


def round_currency(value: Decimal, decimals: int = 2) -> Decimal:
    """Round a monetary amount using financial ROUND_HALF_UP."""
    return round_financial(value, decimals)


def round_rate(value: Decimal, decimals: int = 8) -> Decimal:
    """Round an annual rate or yield using financial ROUND_HALF_UP."""
    return round_financial(value, decimals)


def round_metric(value: Decimal, decimals: int = 6) -> Decimal:
    """Round analytical sensitivity/elasticity metrics using ROUND_HALF_UP."""
    return round_financial(value, decimals)


@dataclass(frozen=True)
class DemandShockInput:
    """Market demand and price/yield shock observation for elasticity analysis."""

    base_quantity: Decimal
    shocked_quantity: Decimal
    shocked_yield: Optional[Decimal] = None
    shocked_price: Optional[Decimal] = None

    def __post_init__(self) -> None:
        base_q = to_decimal(self.base_quantity, "base_quantity")
        shocked_q = to_decimal(self.shocked_quantity, "shocked_quantity")
        if base_q <= Decimal("0"):
            raise PricingDomainError("base_quantity must be strictly positive.")
        if shocked_q < Decimal("0"):
            raise PricingDomainError("shocked_quantity cannot be negative.")
        object.__setattr__(self, "base_quantity", base_q)
        object.__setattr__(self, "shocked_quantity", shocked_q)

        if self.shocked_yield is not None:
            object.__setattr__(
                self, "shocked_yield", to_decimal(self.shocked_yield, "shocked_yield")
            )
        if self.shocked_price is not None:
            sp = to_decimal(self.shocked_price, "shocked_price")
            if sp <= Decimal("0"):
                raise PricingDomainError("shocked_price must be strictly positive.")
            object.__setattr__(self, "shocked_price", sp)
        if self.shocked_yield is None and self.shocked_price is None:
            raise BondValidationError(
                "DemandShockInput requires either shocked_yield or shocked_price."
            )


@dataclass(frozen=True)
class BondTermSheet:
    """Immutable validated bond term sheet and market quote."""

    bond_id: str
    issue_date: date
    settlement_date: date
    maturity_date: date
    face_value: Decimal
    coupon_rate: Decimal
    frequency: int
    day_count: DayCountConvention
    issuer: str = "Corporate"
    market_yield: Optional[Decimal] = None
    market_clean_price: Optional[Decimal] = None
    demand_shock: Optional[DemandShockInput] = None

    def __post_init__(self) -> None:
        if not isinstance(self.bond_id, str) or not self.bond_id.strip():
            raise BondValidationError("bond_id must be a non-empty string.")
        object.__setattr__(self, "bond_id", self.bond_id.strip())

        issue = parse_date(self.issue_date, "issue_date")
        settle = parse_date(self.settlement_date, "settlement_date")
        maturity = parse_date(self.maturity_date, "maturity_date")
        if settle < issue:
            raise BondValidationError(
                f"settlement_date ({settle}) cannot precede issue_date ({issue})."
            )
        if maturity <= settle:
            raise BondValidationError(
                f"maturity_date ({maturity}) must be strictly after settlement_date ({settle})."
            )
        object.__setattr__(self, "issue_date", issue)
        object.__setattr__(self, "settlement_date", settle)
        object.__setattr__(self, "maturity_date", maturity)

        face = to_decimal(self.face_value, "face_value")
        if face <= Decimal("0"):
            raise BondValidationError(f"face_value must be positive, got {face}.")
        object.__setattr__(self, "face_value", face)

        coupon = to_decimal(self.coupon_rate, "coupon_rate")
        if coupon < Decimal("0"):
            raise BondValidationError(f"coupon_rate cannot be negative, got {coupon}.")
        object.__setattr__(self, "coupon_rate", coupon)

        if isinstance(self.frequency, Decimal):
            if self.frequency != int(self.frequency):
                raise BondValidationError(f"frequency must be an integer, got {self.frequency}.")
            freq = int(self.frequency)
        elif isinstance(self.frequency, int) and not isinstance(self.frequency, bool):
            freq = self.frequency
        else:
            raise BondValidationError(
                f"frequency must be an int in {sorted(SUPPORTED_FREQUENCIES)}, got {self.frequency!r}."
            )
        if freq not in SUPPORTED_FREQUENCIES:
            raise BondValidationError(
                f"frequency must be one of {sorted(SUPPORTED_FREQUENCIES)}, got {freq}."
            )
        object.__setattr__(self, "frequency", freq)

        try:
            dc = (
                self.day_count
                if isinstance(self.day_count, DayCountConvention)
                else DayCountConvention(str(self.day_count).strip().upper())
            )
        except ValueError as exc:
            raise BondValidationError(
                f"Unsupported day_count convention: {self.day_count!r}"
            ) from exc
        object.__setattr__(self, "day_count", dc)

        if self.market_yield is not None:
            my = to_decimal(self.market_yield, "market_yield")
            if Decimal("1") + my / Decimal(freq) <= Decimal("0"):
                raise PricingDomainError(
                    f"market_yield ({my}) implies non-positive periodic discount base for frequency {freq}."
                )
            object.__setattr__(self, "market_yield", my)

        if self.market_clean_price is not None:
            mcp = to_decimal(self.market_clean_price, "market_clean_price")
            if mcp <= Decimal("0"):
                raise PricingDomainError(
                    f"market_clean_price must be strictly positive, got {mcp}."
                )
            object.__setattr__(self, "market_clean_price", mcp)

        if self.demand_shock is not None and self.demand_shock.shocked_yield is not None:
            sy = self.demand_shock.shocked_yield
            if Decimal("1") + sy / Decimal(freq) <= Decimal("0"):
                raise PricingDomainError(
                    f"shocked_yield ({sy}) implies non-positive periodic discount base."
                )


@dataclass(frozen=True)
class CashFlow:
    """Single future bond cash-flow event."""

    period_index: int
    accrual_start: date
    payment_date: date
    coupon_amount: Decimal
    principal_amount: Decimal
    total_amount: Decimal
    time_in_periods: Decimal
    time_in_years: Decimal
    is_stub: bool = False


@dataclass(frozen=True)
class CashFlowSchedule:
    """Complete future cash-flow schedule and settlement accrual state."""

    prev_coupon_date: date
    next_coupon_date: date
    accrued_fraction_years: Decimal
    stub_fraction_periods: Decimal
    accrued_interest: Decimal
    flows: tuple[CashFlow, ...]


@dataclass(frozen=True)
class BondPricingResult:
    """Deterministic full valuation and risk sensitivity output for a bond."""

    bond_id: str
    day_count: DayCountConvention
    yield_to_maturity: Decimal
    dirty_price: Decimal
    clean_price: Decimal
    accrued_interest: Decimal
    macaulay_duration: Decimal
    modified_duration: Decimal
    convexity: Decimal
    dv01: Decimal
    cash_flows: tuple[CashFlow, ...]


@dataclass(frozen=True)
class ElasticityResult:
    """Yield-price elasticity and market demand elasticity outputs."""

    bond_id: str
    yield_rate: Decimal
    yield_price_elasticity: Decimal
    semi_elasticity: Decimal
    arc_yield_elasticity: Optional[Decimal]
    demand_price_elasticity: Optional[Decimal]
    demand_arc_elasticity: Optional[Decimal]
    demand_regime: Optional[str]
    base_price: Decimal
    shocked_price: Optional[Decimal]
    price_pct_change: Optional[Decimal]
    quantity_pct_change: Optional[Decimal]
