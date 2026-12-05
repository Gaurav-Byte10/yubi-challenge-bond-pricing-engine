"""Yubi High-Precision Bond Pricing Engine package."""

from src.benchmark import BenchmarkReport, generate_synthetic_portfolio, run_benchmark
from src.day_count import day_count_days, period_fraction, year_fraction
from src.elasticity import compute_elasticity
from src.models import (
    BondEngineError,
    BondPricingResult,
    BondTermSheet,
    BondValidationError,
    CashFlow,
    CashFlowSchedule,
    ConvergenceError,
    DayCountConvention,
    DemandShockInput,
    ElasticityResult,
    PricingDomainError,
    configure_decimal_context,
    round_currency,
    round_metric,
    round_rate,
    to_decimal,
)
from src.pricing import price_bond, price_from_yield, solve_ytm
from src.schedule import generate_cash_flow_schedule

__all__ = [
    "BenchmarkReport",
    "BondEngineError",
    "BondPricingResult",
    "BondTermSheet",
    "BondValidationError",
    "CashFlow",
    "CashFlowSchedule",
    "ConvergenceError",
    "DayCountConvention",
    "DemandShockInput",
    "ElasticityResult",
    "PricingDomainError",
    "compute_elasticity",
    "configure_decimal_context",
    "day_count_days",
    "generate_cash_flow_schedule",
    "generate_synthetic_portfolio",
    "period_fraction",
    "price_bond",
    "price_from_yield",
    "round_currency",
    "round_metric",
    "round_rate",
    "run_benchmark",
    "solve_ytm",
    "to_decimal",
    "year_fraction",
]
