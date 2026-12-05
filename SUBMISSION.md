# Submission Header

- **Problem Number & Title:** Problem 1 - High-Precision Bond Pricing Engine
- **Candidate Name:** Gaurav Sharma
- **Institution & Roll Identifier:** VIT Bhopal University | 23BET10036
- **GitHub Repository Link:** https://github.com/Gaurav-Byte10/yubi-challenge-bond-pricing-engine
- **Target Commit Hash:** c0662d4125b93ad5a0809d2ee73d3f2d3d7b2d26

## 1. Problem Definition

Fixed-income platforms require deterministic bond valuation, yield-to-maturity (YTM) inversion, risk sensitivities, and demand-elasticity analytics across heterogeneous term sheets. IEEE-754 binary floats introduce representation drift that breaks `Dirty = Clean + Accrued`, par-coupon identities, and cross-environment reproducibility. This engine eliminates float drift while supporting `30/360`, `ACT/360`, and `ACT/365` day-count conventions, leap-year and end-of-month (EOM) schedules, short stubs, zero-coupon bonds, safeguarded YTM solving, and price elasticity.

## 2. Solution Approach with Usecase

**User Flow:**
1. **Ingest:** Provide term sheets (`issue_date`, `settlement_date`, `maturity_date`, `face_value`, `coupon_rate`, `frequency`, `day_count`, `market_yield` or `market_clean_price`, optional `demand_shock`) via Python API or `data/sample_bonds.json`.
2. **Validate & Schedule:** `BondTermSheet` enforces date ordering, positive par, frequencies `1/2/4/12`, and rejects binary `float` inputs; `generate_cash_flow_schedule` generates backward EOM-aware dates and short stubs.
3. **Price & Invert:** `price_bond` prices from yield or solves YTM from clean price via bracketed Newton-Raphson with bisection fallback, computing dirty/clean prices, accrued interest, Macaulay/modified duration, convexity, and DV01.
4. **Elasticity & Benchmark:** `compute_elasticity` calculates yield-price elasticity and demand elasticity; `make run` executes all tests, sample valuation, and a 500-bond stress benchmark.

**Decision Trade-Off:** Selected Python `decimal.Decimal` (`prec=50`, `ROUND_HALF_UP`) over `float64` vectorization so accounting identities hold to `1e-35`, preserving exactness while keeping median latency near 3.35 ms.

## 3. User Interface Design

`src/cli.py` provides `price`, `benchmark`, and `run-all` subcommands. Standard output prints aligned tables for desk inspection; `--json` emits exact stringified `Decimal` payloads and ingests JSON via `parse_float=Decimal` to prevent float leakage at I/O boundaries.

## 4. System Architecture & Technical Approach

- **Formulation:** Dirty price is $P_{\text{dirty}}(y)=\sum_{k=1}^N CF_k(1+y/f)^{-t_k}$, with $t_k=(k-1)+w$ where $w$ is the remaining period fraction. Accrued interest is $AI=F\cdot c\cdot\text{dcf}(t_{\text{prev}},t_{\text{settle}})$, and $P_{\text{clean}}=P_{\text{dirty}}-AI$. Analytical moments yield Macaulay duration, modified duration, and convexity; yield elasticity is $-D_{\text{Mod}}\cdot y$ and demand elasticity is $(\Delta Q/Q)/(\Delta P/P)$.
- **Data Structures & Algorithms:** Frozen dataclasses (`BondTermSheet`, `CashFlow`, `BondPricingResult`) enforce immutability. `solve_ytm` brackets `(-f, +∞)` and runs analytical-derivative Newton-Raphson guarded by a stall counter that forces bisection if bracket contraction stalls. Evaluators compute `(1+y/f)^(-w)` once and iterate via multiplicative recurrence `df *= 1/(1+y/f)`.

## 5. Invariants, Concurrency & Edge Conditions

- **Invariants:** (1) Strict price-yield monotonicity; (2) `Dirty = Clean + Accrued` (`<= 1e-35`); (3) Par clean price when `coupon == yield` on coupon dates; (4) Positive convexity bound $P(y+\Delta y) > P(y)(1-D_{\text{Mod}}\Delta y)$; (5) YTM round-trip parity (`<= 1e-12`).
- **Concurrency & Edge Cases:** Stateless functions, immutable models, and thread-local `Decimal` context support lock-free parallel execution. Tests cover leap-year `2024-02-29` EOM schedules, short stubs, zero-coupon bonds, `85%` yields, `float` rejection, invalid dates, and `ConvergenceError` on yield-invariant `30/360` 30th–31st boundary dates.

## 6. Empirical Benchmarks & Performance Metrics

- **Environment:** macOS (Apple Silicon arm64), Python 3.11.18, `numpy==2.1.3`, `pytest==8.3.4`, `prec=50`, `ROUND_HALF_UP`.
- **Baseline:** 500 synthetic bonds (`seed=42`, 1–20Y tenors, frequencies `1/2/4/12`, all 3 conventions, 10% zero-coupon).
- **Results (`make run`):** End-to-end runtime `4.99 s` (47/47 pytest cases in `2.71 s` + sample portfolio + 500-bond benchmark in `2103.97 ms`). Throughput: `258.84 bonds/sec`; latency: `p50=3.3508 ms`, `p95=8.2614 ms`, `p99=10.9962 ms`, `mean=3.8635 ms`; invariants: `2000/2000 passed (0 failed)`.

## 7. Trade-Off Analysis & Scalability Limits

- **Trade-Off:** 50-digit `Decimal` precision trades SIMD `float64` speed for zero rounding drift.
- **10x Bottlenecks & Remediation:** At 10x scale (~2,500+ bonds/sec), the Python GIL and per-flow `Decimal` allocations saturate a single core. Remediation: (1) shard batches across `ProcessPoolExecutor` workers, (2) memoize static `CashFlowSchedule` instances per ISIN across yield ticks, and (3) compile fixed-point 128-bit pricing kernels in Rust/Cython for sub-millisecond p99.

## 8. AI Assistance Audit Log

- **Tools Used:** Google Antigravity IDE (Gemini).
- **Diagnosed Flaw & Fix:** Initial code computed `base ** (-cf.time_in_periods)` inside every cash-flow loop (`O(N)` fractional `exp/ln` calls at 50 digits), throttling throughput to `9.6 bonds/sec` (`p99=581.27 ms`). Profiling isolated the bottleneck; refactoring to compute `base ** (-stub_fraction)` once per evaluation plus recurrence `df *= inv_base` achieved `258.84 bonds/sec` (27x speedup) with identical precision. Also resolved a 2-vs-4-tuple unpack bug in `solve_ytm`.
