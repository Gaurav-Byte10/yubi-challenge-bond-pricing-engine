"""Yield-price elasticity and market demand price elasticity calculations."""

from __future__ import annotations

from decimal import Decimal
from typing import Optional

from src.models import (
    BondPricingResult,
    BondTermSheet,
    CashFlowSchedule,
    DemandShockInput,
    ElasticityResult,
    PricingDomainError,
    configure_decimal_context,
    to_decimal,
)
from src.pricing import price_bond, price_from_yield

configure_decimal_context()


def _classify_demand_regime(elasticity: Decimal) -> str:
    """Classify price elasticity of demand into standard economic regimes."""
    abs_e = abs(elasticity)
    if abs_e == Decimal("0"):
        return "perfectly_inelastic"
    if abs(abs_e - Decimal("1")) <= Decimal("1e-9"):
        return "unit_elastic"
    if abs_e > Decimal("1"):
        return "elastic"
    return "inelastic"


def compute_elasticity(
    bond: BondTermSheet,
    pricing_result: Optional[BondPricingResult] = None,
    demand_shock: Optional[DemandShockInput] = None,
    yield_shock_bps: Optional[Decimal | int | str] = None,
    schedule: Optional[CashFlowSchedule] = None,
) -> ElasticityResult:
    """Compute yield-induced price elasticity and optional demand-curve elasticity."""
    base_res = (
        pricing_result
        if pricing_result is not None
        else price_bond(bond, schedule=schedule)
    )
    y0 = base_res.yield_to_maturity
    p0 = base_res.dirty_price

    semi_elasticity = -base_res.modified_duration
    yield_price_elasticity = semi_elasticity * y0

    shock_input = demand_shock if demand_shock is not None else bond.demand_shock

    arc_yield_elasticity: Optional[Decimal] = None
    demand_price_elasticity: Optional[Decimal] = None
    demand_arc_elasticity: Optional[Decimal] = None
    demand_regime: Optional[str] = None
    shocked_price: Optional[Decimal] = None
    price_pct_change: Optional[Decimal] = None
    quantity_pct_change: Optional[Decimal] = None

    shocked_yield: Optional[Decimal] = None
    if shock_input is not None and shock_input.shocked_yield is not None:
        shocked_yield = shock_input.shocked_yield
    elif yield_shock_bps is not None:
        bps = to_decimal(yield_shock_bps, "yield_shock_bps")
        shocked_yield = y0 + bps / Decimal("10000")

    if shocked_yield is not None:
        shocked_res = price_from_yield(bond, shocked_yield, schedule=schedule)
        shocked_price = shocked_res.dirty_price
        if y0 != Decimal("0") and shocked_yield != y0:
            p_pct = (shocked_price - p0) / p0
            y_pct = (shocked_yield - y0) / y0
            arc_yield_elasticity = p_pct / y_pct

    if shock_input is not None:
        if shock_input.shocked_price is not None:
            p1 = shock_input.shocked_price
        else:
            assert shocked_price is not None
            p1 = shocked_price

        if p1 == p0:
            raise PricingDomainError(
                "Zero price delta between base and shocked price; demand elasticity is undefined."
            )

        q0 = shock_input.base_quantity
        q1 = shock_input.shocked_quantity

        price_pct_change = (p1 - p0) / p0
        quantity_pct_change = (q1 - q0) / q0
        demand_price_elasticity = quantity_pct_change / price_pct_change

        avg_q = (q1 + q0) / Decimal("2")
        avg_p = (p1 + p0) / Decimal("2")
        if avg_q > Decimal("0") and avg_p > Decimal("0"):
            demand_arc_elasticity = ((q1 - q0) / avg_q) / ((p1 - p0) / avg_p)

        demand_regime = _classify_demand_regime(demand_price_elasticity)
        shocked_price = p1

    return ElasticityResult(
        bond_id=bond.bond_id,
        yield_rate=y0,
        yield_price_elasticity=yield_price_elasticity,
        semi_elasticity=semi_elasticity,
        arc_yield_elasticity=arc_yield_elasticity,
        demand_price_elasticity=demand_price_elasticity,
        demand_arc_elasticity=demand_arc_elasticity,
        demand_regime=demand_regime,
        base_price=p0,
        shocked_price=shocked_price,
        price_pct_change=price_pct_change,
        quantity_pct_change=quantity_pct_change,
    )
