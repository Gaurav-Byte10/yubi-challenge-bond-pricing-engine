# Yubi Engineering Campus Challenge — Problem 1: High-Precision Bond Pricing Engine

A deterministic, fixed-precision (`decimal.Decimal`, 50-digit arithmetic context, `ROUND_HALF_UP`) fixed-income valuation, Yield-to-Maturity (YTM) solver, risk sensitivity, and price elasticity engine engineered for auditability, invariant safety, and predictable low-latency throughput.

---

## Table of Contents

1. [Single-Command Execution](#single-command-execution)
2. [Problem Context & Design Goals](#problem-context--design-goals)
3. [Repository Architecture](#repository-architecture)
4. [Quantitative & Mathematical Formulation](#quantitative--mathematical-formulation)
5. [Validation & Exception Hierarchy](#validation--exception-hierarchy)
6. [CLI Reference & Sample Portfolio](#cli-reference--sample-portfolio)
7. [Automated Invariant & Edge-Case Verification](#automated-invariant--edge-case-verification)
8. [Empirical Benchmarks & Performance Optimization](#empirical-benchmarks--performance-optimization)
9. [Local & Docker Setup](#local--docker-setup)

---

## Single-Command Execution

Run the full automated verification suite (`47` tests), sample portfolio valuation (`8` instruments), elasticity evaluation, and `500`-bond synthetic invariant stress benchmark in a single command (`~5 seconds` total wall time):

```bash
make run
```

Or run the complete pipeline inside an isolated, strictly pinned `python:3.11-slim` container:

```bash
make docker-run
```

---

## Problem Context & Design Goals

Standard IEEE-754 binary floating-point (`float64`) introduces base-2 rounding drift across decimal coupon fractions, day-count ratios, and multi-period discounting. That drift breaks fundamental fixed-income accounting identities (`Dirty Price = Clean Price + Accrued Interest`, par-coupon equivalence on coupon dates) and produces non-reproducible differences across runtimes.

This engine enforces five core engineering guarantees:
1. **Zero Binary Floats in Financial Calculations:** Every monetary, rate, accrual, duration, convexity, and elasticity operation runs in `decimal.Decimal` (`prec=50`, `ROUND_HALF_UP`). Both programmatic constructors (`to_decimal`) and JSON ingestion (`parse_float=Decimal, parse_int=Decimal`) reject or bypass IEEE-754 floats.
2. **Dynamic Evaluation Only:** Zero lookup tables or hardcoded instrument outputs. All cash-flow dates, accruals, prices, YTMs, sensitivities, and elasticities are derived directly from term sheets and market inputs.
3. **Safeguarded Numerical Inversion:** YTM solving combines analytical-derivative Newton-Raphson with dynamic bracket expansion and stall-guarded bisection fallback so extreme yields and high-convexity schedules converge reliably without overshoot or infinite loops.
4. **Convention Completeness:** Supports `30/360` (US 30U/360 SIA/PSA with February EOM adjustment), `ACT/360`, and `ACT/365` (Actual/365 Fixed) across annual (`1`), semi-annual (`2`), quarterly (`4`), and monthly (`12`) coupon frequencies, including short stub periods, leap-year EOM schedules, and zero-coupon bonds.
5. **Reproducible Build & Verification:** Strictly pinned dependencies (`requirements.txt`, `python:3.11-slim` in `Dockerfile`) and deterministic PRNG seeding (`random.Random(seed)`) for out-of-sample stress verification.

---

## Repository Architecture

```text
yubi-challenge-bond-pricing-engine/
├── README.md                         # Architecture, quantitative spec, CLI & execution guide
├── SUBMISSION.md                     # Technical defense write-up (<= 800 words)
├── Dockerfile                        # Reproducible python:3.11-slim container definition
├── requirements.txt                  # Exact pinned runtime & test dependencies
├── Makefile                          # One-command install, test, run, and Docker targets
├── data/
│   └── sample_bonds.json             # 8-bond evaluation portfolio spanning conventions & edge cases
├── src/
│   ├── __init__.py                   # Public package API exports
│   ├── models.py                     # Decimal context, rounding helpers, validation, domain dataclasses
│   ├── day_count.py                  # 30/360 (Feb EOM), ACT/360, and ACT/365 year-fraction engine
│   ├── schedule.py                   # Backward EOM-preserving cash-flow scheduler & stub detector
│   ├── pricing.py                    # PV, clean/dirty price, accrued interest, YTM solver, risk metrics
│   ├── elasticity.py                 # Yield-price elasticity, semi-elasticity, demand-curve elasticity
│   ├── benchmark.py                  # Synthetic portfolio generator, latency percentiles, invariant audit
│   └── cli.py                        # Structured table and --json CLI (price, benchmark, run-all)
└── tests/
    ├── __init__.py
    ├── test_day_count.py             # Convention rules, leap-year boundaries, period fractions
    ├── test_pricing_invariants.py    # Monotonicity, Clean+Accrued=Dirty, Par identity, convexity bound
    ├── test_edge_cases.py            # Stubs, leap EOM, float rejection, validation & solver errors
    └── test_benchmark_stress.py      # 500-bond stress invariants, determinism, CLI JSON E2E test
```

### Data & Execution Flow

```mermaid
flowchart LR
    A["JSON / Python Input (parse_float=Decimal)"] --> B["BondTermSheet Validation (src/models.py)"]
    B --> C["Backward EOM Scheduler (src/schedule.py)"]
    C --> D["Day-Count Engine: 30/360, ACT/360, ACT/365 (src/day_count.py)"]
    D --> C
    C --> E["Pricing & Risk Engine / YTM Solver (src/pricing.py)"]
    E --> F["Elasticity Analyzer (src/elasticity.py)"]
    E --> G["Invariant & Stress Benchmark (src/benchmark.py)"]
    F --> H["CLI Table / JSON Output (src/cli.py)"]
    G --> H
```

---

## Quantitative & Mathematical Formulation

### 1. Decimal Precision & Financial Rounding (`src/models.py`)
- **Execution Context:** `getcontext().prec = 50` and `getcontext().rounding = ROUND_HALF_UP`.
- **Input Guard (`to_decimal`):** Accepts `Decimal`, `int`, or numeric `str`; explicitly raises `PricingDomainError` on `float` and `BondValidationError` on `bool` or malformed strings.
- **Output Quantization Helpers:**
  - `round_currency(value, decimals=2)` — monetary prices, accrued interest, DV01 (`ROUND_HALF_UP`).
  - `round_rate(value, decimals=8)` — annual coupon rates and solved yields.
  - `round_metric(value, decimals=6)` — duration, convexity, and elasticity ratios.
- All intermediate computations keep full 50-digit `Decimal` precision so downstream algebraic identities (`Dirty - Clean - Accrued == 0`, YTM round-trip) are unaffected by presentation rounding.

### 2. Day-Count Conventions (`src/day_count.py`)
Given $d_{\text{start}} = (Y_1, M_1, D_1)$ and $d_{\text{end}} = (Y_2, M_2, D_2)$ with $d_{\text{end}} \ge d_{\text{start}}$:

| Convention | Numerator Days | Year Denominator | Notes |
| :--- | :--- | :--- | :--- |
| **`30/360`** | $360(Y_2 - Y_1) + 30(M_2 - M_1) + (D'_2 - D'_1)$ | `360` | US 30U/360 (SIA/PSA): if both dates are last day of Feb, $D'_2 = 30$; if start is last day of Feb or $D_1 = 31$, $D'_1 = 30$; if $D_2 = 31$ and $D'_1 = 30$, $D'_2 = 30$. |
| **`ACT/360`** | Actual calendar days $(d_{\text{end}} - d_{\text{start}})$ | `360` | Leap-year sensitive numerator (e.g., 366 days in 2024). |
| **`ACT/365`** | Actual calendar days $(d_{\text{end}} - d_{\text{start}})$ | `365` | Actual/365 Fixed denominator regardless of leap year. |

Period progress fraction within $[t_{\text{prev}}, t_{\text{next}}]$ is computed as:

$$\alpha = \frac{\text{year\_fraction}(t_{\text{prev}}, t_{\text{settle}}, \text{conv})}{\text{year\_fraction}(t_{\text{prev}}, t_{\text{next}}, \text{conv})}, \qquad w = 1 - \alpha$$

### 3. Cash-Flow Schedule & Stub Periods (`src/schedule.py`)
- Dates are stepped backward from `maturity_date` in increments of `12 // frequency` months until reaching or crossing `issue_date`.
- **End-of-Month (EOM) Preservation:** Enabled when both `maturity_date` and `issue_date` fall on the last calendar day of their respective months (e.g., `2024-02-29` to `2028-02-29` aligns cleanly on `Aug 31` / `Feb 28` / `Feb 29` with zero spurious stubs).
- **Short Stub Handling:** When the backward grid crosses `issue_date` (`theoretical_prev < issue_date`), the first period is flagged `is_stub=True`:
  - Stub coupon cash flow: $CF_1 = F \cdot c \cdot \text{year\_fraction}(t_{\text{issue}}, t_{\text{next}}, \text{conv})$.
  - Regular coupon cash flow: $CF_k = F \cdot c / f$.
  - Remaining period fraction $w$ during the stub is normalized against the full theoretical coupon cycle $[t_{\text{theoretical\_prev}}, t_{\text{next}}]$.
- **Zero-Coupon Bonds (`coupon_rate == 0`):** Emits a single principal redemption cash flow $F$ at `maturity_date` with $t_N = (N - 1) + w$ and `accrued_interest = 0`.

### 4. Valuation, Risk Sensitivities & YTM Inversion (`src/pricing.py`)
Let $f \in \{1, 2, 4, 12\}$ be coupon frequency, $y$ the annual nominal yield compounded $f$ times per year (requiring $1 + y/f > 0$), and $t_k = (k - 1) + w$ the time in periods to future cash flow $CF_k$:

- **Dirty Price:**
  $$P_{\text{dirty}}(y) = \sum_{k=1}^{N} \frac{CF_k}{\left(1 + \frac{y}{f}\right)^{t_k}}$$
- **Accrued Interest & Clean Price:**
  $$AI = \begin{cases} 0 & \text{if } c = 0 \text{ or } t_{\text{settle}} = t_{\text{prev}} \\ F \cdot c \cdot \text{year\_fraction}(t_{\text{prev}}, t_{\text{settle}}, \text{conv}) & \text{otherwise} \end{cases}, \qquad P_{\text{clean}} = P_{\text{dirty}} - AI$$
- **Macaulay Duration (years) & Modified Duration (years):**
  $$D_{\text{Mac}} = \frac{1}{P_{\text{dirty}}} \sum_{k=1}^{N} \left(\frac{t_k}{f}\right) \frac{CF_k}{\left(1 + \frac{y}{f}\right)^{t_k}}, \qquad D_{\text{Mod}} = \frac{D_{\text{Mac}}}{1 + \frac{y}{f}}$$
- **Convexity ($\text{years}^2$) & DV01:**
  $$C = \frac{1}{P_{\text{dirty}} \cdot f^2 \cdot \left(1 + \frac{y}{f}\right)^2} \sum_{k=1}^{N} \frac{t_k (t_k + 1) CF_k}{\left(1 + \frac{y}{f}\right)^{t_k}}, \qquad \text{DV01} = P_{\text{dirty}} \cdot D_{\text{Mod}} \cdot 10^{-4}$$
- **Safeguarded YTM Solver (`solve_ytm`):**
  1. Converts clean price target to `target_dirty = target_clean + AI`.
  2. Rejects yield-invariant schedules where all future cash flows have `time_in_periods == 0` (e.g., `30/360` 30th-to-31st boundary).
  3. Brackets $[y_{\text{low}}, y_{\text{high}}]$ dynamically over $(-f, +\infty)$ by shrinking distance to $-f$ and doubling $y_{\text{high}}$.
  4. Iterates analytical-derivative Newton-Raphson ($y_{n+1} = y_n - (P(y_n) - P^*) / P'(y_n)$) bounded inside $(y_{\text{low}}, y_{\text{high}})$, tracking bracket contraction (`width > 0.75 * prev_width`) and forcing bisection if two consecutive Newton steps stall, up to `tol = 1e-12` (`max_iter = 200`).

### 5. Price Elasticity of Demand (`src/elasticity.py`)
- **Yield-Induced Price Elasticity & Semi-Elasticity:**
  $$\epsilon_{P, y} = \frac{dP / P}{dy / y} = -D_{\text{Mod}} \cdot y, \qquad \text{Semi-Elasticity} = -D_{\text{Mod}}$$
- **Arc Yield Elasticity (over shock $\Delta y$):**
  $$\epsilon_{P, y}^{\text{arc}} = \frac{(P_1 - P_0) / P_0}{(y_1 - y_0) / y_0}$$
- **Demand-Curve Price Elasticity of Demand (when `DemandShockInput` is supplied):**
  $$\epsilon_d = \frac{(Q_1 - Q_0) / Q_0}{(P_1 - P_0) / P_0}, \qquad \epsilon_{d, \text{arc}} = \frac{(Q_1 - Q_0) / \bar{Q}}{(P_1 - P_0) / \bar{P}}$$
  Classified into `perfectly_inelastic` ($|\epsilon_d| = 0$), `unit_elastic` ($|\epsilon_d| = 1$ within `1e-9`), `elastic` ($|\epsilon_d| > 1$), or `inelastic` ($|\epsilon_d| < 1$).

---

## Validation & Exception Hierarchy

All domain errors inherit from `BondEngineError` in [src/models.py](file:///Users/gauravsharma/Desktop/High-Precision%20Bond%20Pricing%20Engine/yubi-challenge-bond-pricing-engine/src/models.py):

| Exception | Trigger Conditions |
| :--- | :--- |
| **`BondValidationError`** | Empty `bond_id`; `settlement_date < issue_date`; `maturity_date <= settlement_date`; `face_value <= 0`; `coupon_rate < 0`; `frequency` not in `{1, 2, 4, 12}`; unsupported `day_count`; invalid ISO date; missing both `market_yield` and `market_clean_price`; `end_date < start_date` in day-count calculations; `target_date` outside `[period_start, period_end]`. |
| **`PricingDomainError`** | Any binary `float` passed to `to_decimal` or model fields; non-finite `Decimal`; `1 + y/f <= 0` (non-positive discount base); `target_price <= 0` in `solve_ytm`; `base_quantity <= 0`, `shocked_quantity < 0`, or `shocked_price <= 0`; zero price delta ($\Delta P = 0$) in `compute_elasticity`. |
| **`ConvergenceError`** | Target dirty price exceeds maximum achievable negative-yield bound or fails upper bracketing; all cash flows sit at `t == 0`; `solve_ytm` exceeds `max_iter` without meeting `tol`. |

---

## CLI Reference & Sample Portfolio

### Commands

```bash
# Run sample portfolio pricing, elasticity, and 500-bond benchmark (human-readable table)
.venv/bin/python -m src.cli run-all --input data/sample_bonds.json --count 500 --seed 42

# Emit full machine-readable JSON output (Decimal values serialized as strings)
.venv/bin/python -m src.cli run-all --json

# Price a custom JSON portfolio only
.venv/bin/python -m src.cli price --input data/sample_bonds.json [--json]

# Run standalone synthetic stress benchmark
.venv/bin/python -m src.cli benchmark --count 1000 --seed 42 [--json]
```

### Sample Evaluation Portfolio (`data/sample_bonds.json`)

| Bond ID | Convention | Freq | Purpose / Scenario Covered |
| :--- | :--- | :---: | :--- |
| `YUBI-CORP-30360` | `30/360` | `2` | Exact par coupon-date identity (`coupon == yield == 7.50%`, `accrued == 0`) |
| `YUBI-NCD-ACT365` | `ACT/365` | `2` | Mid-period Indian corporate NCD (`face=100,000`, positive accrued interest) |
| `YUBI-FRN-ACT360` | `ACT/360` | `4` | Quarterly bond quoted by `market_clean_price = 982.50` (exercises `solve_ytm`) |
| `YUBI-MTH-ACT365` | `ACT/365` | `12` | High-frequency monthly cash-flow schedule |
| `YUBI-LEAP-30360` | `30/360` | `1` | Annual bond issued on leap day `2024-02-29` with EOM alignment |
| `YUBI-STUB-ACT365` | `ACT/365` | `2` | Irregular short first stub period (`2026-02-10` to `2026-06-15`) |
| `YUBI-ZERO-ACT365` | `ACT/365` | `2` | Zero-coupon strip (`coupon_rate = 0`, `accrued = 0`) |
| `YUBI-LONG-30360` | `30/360` | `2` | 20-year high-duration/high-convexity infrastructure bond |

### Verified `make run` Output

```text
=== YUBI HIGH-PRECISION BOND PRICING ENGINE: SAMPLE PORTFOLIO ===
Bond ID           Conv    Freq        YTM     Clean Px     Dirty Px    Accrued   ModDur     Convex  YldElast  DemElast
----------------------------------------------------------------------------------------------------------------------
YUBI-CORP-30360   30/360     2 0.07500000    1000.0000    1000.0000     0.0000 4.106394  20.569471 -0.307980 -1.683379
YUBI-NCD-ACT365   ACT/365    2 0.08250000  101153.2475  103646.3982  2493.1507 2.326315   6.955946 -0.191921 -6.236394
YUBI-FRN-ACT360   ACT/360    4 0.07400317     982.5000     990.5000     8.0000 1.736200   3.560924 -0.128484 -9.260669
YUBI-MTH-ACT365   ACT/365   12 0.08600000    1006.0908    1009.7894     3.6986 1.501912   2.488900 -0.129164 -2.983784
YUBI-LEAP-30360   30/360     1 0.06850000    1016.2732    1024.2732     8.0000 4.656789  28.326558 -0.318990 -3.052230
YUBI-STUB-ACT365  ACT/365    2 0.07900000    1002.7508    1013.7097    10.9589 2.751185   9.462264 -0.217344 -2.199667
YUBI-ZERO-ACT365  ACT/365    2 0.07100000     705.5032     705.5032     0.0000 4.828585  25.646759 -0.342830 -3.777479
YUBI-LONG-30360   30/360     2 0.08800000    1063.5148    1084.0982    20.5833 8.811822 120.551383 -0.775440 -1.572533
```

---

## Automated Invariant & Edge-Case Verification

Run all `47` automated `pytest` tests via `make test`:

- **`tests/test_day_count.py` (4 tests):** US `30/360` 31st-day rules, leap-year Feb EOM rules (`2024-02-29` -> `2024-08-31 = 180` days), `ACT/360` vs `ACT/365` leap/non-leap year fractions, zero-day identity, reversed-date rejection, and period fraction boundaries.
- **`tests/test_pricing_invariants.py` (29 tests):**
  1. **Monotonicity:** Price strictly decreases across yields `-1%` to `+25%` for all 12 `(frequency × convention)` pairs.
  2. **Clean/Dirty Identity:** `|Dirty - (Clean + Accrued)| <= 1e-35` across all conventions.
  3. **Par Boundary:** When `coupon_rate == market_yield` on a coupon date, `Clean == Dirty == Par` within `1e-35` across all 12 `(frequency × convention)` pairs.
  4. **Zero-Coupon Parity:** Matches closed-form `F / (1 + y/f)^N` to `1e-35` and `P(0) == F`.
  5. **Convexity Taylor Bound:** For yield shifts `±50bp` and `±200bp`, actual price strictly exceeds linear duration approximation and second-order convexity Taylor error stays tighter than linear error.
  6. **YTM & Elasticity Consistency:** Clean and dirty YTM round-trips recover `0.065` within `1e-12`, and point/demand elasticities match analytical definitions.
- **`tests/test_edge_cases.py` (11 tests):** Leap-year EOM schedule alignment, short stub pricing, `85%` high-yield YTM inversion, strict `float` rejection, invalid term-sheet parameterizations, non-positive discount bases, impossible YTM targets, tight `max_iter=1` guard, `30/360` zero-day-count yield-invariance `ConvergenceError`, and undefined zero-price-delta demand elasticity.
- **`tests/test_benchmark_stress.py` (3 tests):** 500-bond out-of-sample stress test (`2000/2000` invariants passing), deterministic cross-run bit-exact Decimal reproducibility, and end-to-end CLI `--json` subprocess verification.

---

## Empirical Benchmarks & Performance Optimization

- **Test Environment:** macOS (Apple Silicon arm64), Python `3.11.18`, `numpy==2.1.3`, `pytest==8.3.4`, `prec=50`, `ROUND_HALF_UP`.
- **Synthetic Workload:** `500` deterministically generated bonds (`seed=42`, tenors `1–20` years, frequencies `1/2/4/12`, all 3 day-count conventions, `10%` zero-coupon bonds, yields `1%–13%`), executing full schedule generation, `price_bond`, `solve_ytm` round-trip, `compute_elasticity`, and `4` invariant checks per bond (`2,000` total invariant assertions).
- **Algorithmic Optimization (`27x` Speedup):** Evaluating `base ** (-cf.time_in_periods)` inside every cash-flow iteration initially caused $O(N)$ 50-digit `exp/ln` calls per valuation (`9.6 bonds/sec`, `p99 = 581.27 ms`). Refactoring `_pv_and_dp_dy` and `_evaluate_schedule` to compute `base ** (-stub_fraction_periods)` **once** per evaluation and advance via multiplicative recurrence (`df *= inv_base`) boosted throughput to `~259–263 bonds/sec` with zero precision loss.

### Observed Benchmark Metrics (`make run`)

| Metric | Observed Value |
| :--- | :--- |
| Full `make run` (47 tests + sample portfolio + 500-bond benchmark) | `~5.0 s` |
| Synthetic Benchmark Wall Time (`500` bonds) | `2107.599 ms` |
| Valuation Throughput | `258.61 bonds/sec` |
| Median Latency (`p50`) | `3.3532 ms` |
| `p95` Latency | `8.3053 ms` |
| `p99` Latency | `11.0431 ms` |
| Invariant Pass Rate | `2000 / 2000 passed (0 failed)` |

---

## Local & Docker Setup

### Local Setup (Python 3.11+)

```bash
# 1. Create virtual environment and install strictly pinned dependencies
make install

# 2. Run pytest verification suite
make test

# 3. Run full end-to-end suite, sample portfolio, and synthetic benchmark
make run
```

### Docker Execution (`python:3.11-slim`)

`requirements.txt` pins every direct and transitive package (`iniconfig==2.3.1`, `numpy==2.1.3`, `packaging==26.4`, `pluggy==1.7.0`, `pytest==8.3.4`).

```bash
# Build image and run container entrypoint (pytest -q && python -m src.cli run-all --count 500 --seed 42)
make docker-run

# Or invoke docker directly:
docker build -t yubi-bond-pricing-engine .
docker run --rm yubi-bond-pricing-engine
```
