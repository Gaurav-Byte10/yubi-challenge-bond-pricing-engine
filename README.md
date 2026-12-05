# Yubi Engineering Campus Challenge — Problem 1: High-Precision Bond Pricing Engine

Deterministic, fixed-precision (`decimal.Decimal`, 50-digit context, `ROUND_HALF_UP`) fixed-income valuation, Yield-to-Maturity (YTM) solver, sensitivity analytics, and price elasticity engine.

## Single-Command Execution

Run the full automated test suite, sample portfolio valuation (`data/sample_bonds.json`), elasticity computation, and 500-bond synthetic benchmark end-to-end in a single command:

```bash
make run
```

Or using Docker (`python:3.11-slim`):

```bash
make docker-run
```

## Architecture Overview

```
yubi-challenge-bond-pricing-engine/
├── data/sample_bonds.json      # Diverse evaluation portfolio (30/360, ACT/360, ACT/365, stubs, zero-coupon)
├── src/
│   ├── models.py               # Decimal configuration, financial rounding, strict domain validation & exceptions
│   ├── day_count.py            # US 30U/360 (with Feb EOM rule), ACT/360, ACT/365 day-count fractions
│   ├── schedule.py             # Backward EOM-preserving cash-flow scheduler & short-stub handling
│   ├── pricing.py              # Dirty/clean price, accrued interest, safeguarded Newton-Bisection YTM, duration, convexity, DV01
│   ├── elasticity.py           # Yield-price elasticity, semi-elasticity, arc & demand-curve elasticity (ΔQ/Q ÷ ΔP/P)
│   ├── benchmark.py            # Deterministic synthetic portfolio generator & p50/p95/p99 latency + invariant runner
│   └── cli.py                  # Structured table & JSON CLI (price, benchmark, run-all)
└── tests/
    ├── test_day_count.py           # Convention & leap-year / month-end boundary tests
    ├── test_pricing_invariants.py  # Monotonicity, Clean+Accrued=Dirty, Par identity, convexity Taylor bound
    ├── test_edge_cases.py          # Stubs, extreme yields, binary-float rejection, domain & convergence errors
    └── test_benchmark_stress.py    # Out-of-sample 500-bond stress suite, reproducibility & CLI integration
```

## Key Quantitative & Engineering Guarantees

- **Zero Binary Floats in Financial Math**: All inputs are coerced via `to_decimal()` (which rejects `float` arguments) and JSON is parsed with `json.load(..., parse_float=Decimal, parse_int=Decimal)`. Intermediate calculations run at 50 decimal digits with `ROUND_HALF_UP`.
- **Day-Count Conventions**: Supports US 30U/360 (SIA/PSA with February EOM rule), `ACT/360`, and `ACT/365` (Actual/365 Fixed) across frequencies `1, 2, 4, 12`.
- **Safeguarded YTM Solver**: Hybrid bracketed Newton-Raphson with dynamic bracket expansion and stall-guarded bisection fallback guarantees convergence to `1e-12` without divergence on high-convexity or extreme-yield bonds.
- **Price Elasticity**: Computes both yield-induced elasticity ($\epsilon_{P,y} = -D_{\text{Mod}} \cdot y$) and market demand elasticity ($\epsilon_d = \frac{\Delta Q / Q}{\Delta P / P}$ plus midpoint arc elasticity and economic regime classification).

## Local Setup & Commands

```bash
# 1. Create Python 3.11+ virtual environment and install pinned dependencies
make install

# 2. Run full pytest verification suite
make test

# 3. Run end-to-end verification, sample portfolio valuation, and benchmark
make run

# 4. Run CLI directly for JSON output
.venv/bin/python -m src.cli price --input data/sample_bonds.json --json
.venv/bin/python -m src.cli benchmark --count 1000 --seed 42
```

## Docker Execution

```bash
docker build -t yubi-bond-pricing-engine .
docker run --rm yubi-bond-pricing-engine
```
