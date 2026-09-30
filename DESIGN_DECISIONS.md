# MEXC Rocket Transition Detector v3.0 — Design Decisions & Architecture

## 1. Executive Summary & Core Objective
The **MEXC Rocket Transition Detector v3.0** is an institutional-grade, quantitative Spot research and analysis system designed for MEXC USDT spot trading pairs. It mathematically detects early transition setups ("Rocket Setups"): assets that underwent a severe downtrend, experienced capitulation, settled into selling exhaustion and whale absorption, compressed their volatility, and executed a liquidity sweep/reclaim before an explosive momentum breakout occurs.

The system is strictly:
- **Spot Only**: USDT pairs exclusively. No futures, no margin, no short selling, no leverage.
- **Read-Only**: Pure quantitative analysis and alert dispatching; no automated order execution.
- **Zero Look-Ahead Bias**: Causal, closed-candle architecture with point-in-time universe and strictly lagged indicators.
- **Strict Separation of Concerns**: Internal quantitative mathematical rigor (probabilities, statistics, evidence scores) separated from external presentation branding (Arabic Telegram template).

---

## 2. Identified Discrepancies, Ambiguities & Architectural Resolutions

During our systematic review of the Master Prompt specification, five key design decisions and mathematical clarifications were resolved:

### Resolution 1: Risk/Reward (RR) Calculation vs Fixed Targets (TP1: +3%, TP2: +6%)
- **Identified Challenge**: The prompt specifies fixed Take Profit targets (TP1: +3.0%, TP2: +6.0%) and a Stop Loss placed below the swing low / accumulation support with an ATR buffer. In volatile micro-cap spot tokens, a swing low with an ATR buffer may sit 3.0% to 4.5% below entry. If RR is strictly evaluated against TP1 (+3.0%), any trade with an SL distance $> 3.0\%$ would yield $RR < 1.0$ and be rejected, despite having a massive +6.0% TP2 or higher continuation potential.
- **Design Decision**:
  1. We define three explicit RR metrics:
     - $RR_{\text{TP1}} = \frac{+3.0\%}{\text{SL Distance Pct}}$
     - $RR_{\text{TP2}} = \frac{+6.0\%}{\text{SL Distance Pct}}$
     - $RR_{\text{Blended}} = \frac{0.5 \times 3.0\% + 0.5 \times 6.0\%}{\text{SL Distance Pct}} = \frac{4.5\%}{\text{SL Distance Pct}}$
  2. For the **Hard Gate ($RR \ge 1:1$)**: We enforce that $RR_{\text{TP2}} \ge 1.0$ (i.e. Stop Loss distance must not exceed $6.0\%$, and ideally $RR_{\text{Blended}} \ge 1.0$, requiring $\text{SL Distance} \le 4.5\%$).
  3. In the Telegram output, the primary ratio displayed is $1:{RR_{\text{TP2}}}$ (or $1:{RR_{\text{Blended}}}$), transparently documented.

---

### Resolution 2: Market Location Hard Gate (100%) vs 4-Pillar Scoring Weights
- **Identified Challenge**: Section 3 defines Market Location as a "Hard Gate (100% or reject immediately)", yet it also represents one of the four weighted scoring pillars contributing to the composite Rocket Score ($0-100\%$) shown in the Telegram summary.
- **Design Decision**:
  1. **Dual Function**: Market Location serves both as a binary gate and a weighted component:
     - All 3 sub-criteria must be satisfied: (a) Drop $\ge 30\%$ from local 40-candle high, (b) Proximity to key historical support cluster ($\le 2.0 \times ATR$), (c) Macro RSI (4H/1D) $\le 35$ or recovering from oversold ($\le 45$ with positive slope).
     - If any sub-criterion fails, $\text{Market Location Score} = 0\%$, and the coin is immediately rejected (`SignalStatus.REJECTED`).
     - If all pass, $\text{Market Location Score} = 100\%$.
  2. **Rocket Score Weights**:
     $$\text{Rocket Score} = (0.25 \times \text{Market Location}) + (0.30 \times \text{Accumulation}) + (0.25 \times \text{Volume}) + (0.20 \times \text{Technical})$$
     A candidate must achieve $\text{Total Score} \ge 70.0\%$ to be approved.

---

### Resolution 3: Early Entry (Pre-Breakout) vs Micro-Trend Breakout
- **Identified Challenge**: The goal is to detect the setup *before* the obvious macro breakout occurs, yet avoid premature entries while the price is still falling.
- **Design Decision**:
  - We clearly demarcate:
    - **Macro Range Resistance Breakout**: NOT required for entry (buying at resistance is high risk).
    - **Micro Structure Shift (15M BOS / Lower High Break) & Reclaim**: REQUIRED. Entry is triggered when price performs a sweep of the range low, reclaims the support level, and breaks a minor 15M downward trendline or swing pivot inside the lower 30% of the accumulation range.
  - This ensures early entry at the bottom of the range with tight risk, before the macro breakout is visible to the public market.

---

### Resolution 4: Mathematical Definition of TP3 (Trailing/Breakeven)
- **Identified Challenge**: Section 4 specifies: "TP1: +3% (Partial profit + move SL to BE), TP2: +6%, TP3: Trailing Stop Trigger / Breakeven". Section 7 requires `{TP3_PRICE}` in the output template.
- **Design Decision**:
  - $\text{TP1 Price} = \text{Entry} \times 1.030$
  - $\text{TP2 Price} = \text{Entry} \times 1.060$
  - $\text{TP3 Price} = \text{Entry} \times 1.090$ (Trailing trigger level: upon reaching $+9.0\%$, an aggressive trailing stop of $2.0 \times ATR$ trails the price, allowing open-ended runner profits).
  - Breakeven execution rule: Once TP1 ($+3.0\%$) is reached, Stop Loss is moved strictly to $\text{Entry Price} \times 1.002$ (covering round-trip exchange fees).

---

### Resolution 5: Explosion Timing Classification Logic
- **Identified Challenge**: Categorizing expected breakout timing into deterministic, quant-driven buckets without subjective guessing.
- **Design Decision**:
  - `قريب جداً (1-4 ساعات)` [Immediate]:
    - 4H in tight volatility squeeze ($\text{ATR}_{14} / \text{SMA}(\text{ATR}_{14}, 30) \le 0.70$ or BB Bandwidth in 15th percentile).
    - 1H accumulation confirmed with positive volume divergence.
    - 15M confirmed micro-structure reclaim with volume acceleration $\ge 1.30\times$.
  - `قريب (4-12 ساعة)` [Imminent]:
    - 4H and 1H both in accumulation with volatility compression $\le 0.75$.
    - 15M oscillating in tight range near support, awaiting final volume push.
  - `متوسط (12-24 ساعة)` [Developing]:
    - 4H deep accumulation established, but 1H still forming its secondary test / higher low.

---

## 3. High-Level Modular System Architecture

```
┌──────────────────────────────────────────────────────────────┐
│                    MEXC Public Market Data                   │
│  (CCXT REST/WebSocket, Tickers, OrderBooks, Closed OHLCV)    │
└──────────────────────────────┬───────────────────────────────┘
                               │
                               ▼
┌──────────────────────────────────────────────────────────────┐
│                  PHASE 3: Data Layer & Cache                 │
│  - Universe Filtering (USDT spot pairs, Tier A/B/C liquidity)│
│  - Data Sanitizer: Gap detection, Closed Candle enforcement   │
│  - In-Memory & Parquet Timeframe Store (4H, 1H, 15M)        │
└──────────────────────────────┬───────────────────────────────┘
                               │
                               ▼
┌──────────────────────────────────────────────────────────────┐
│              PHASE 4 & 5: Indicators & Structure             │
│  - Causal Indicators: ATR, RSI, OBV, Volume Medians          │
│  - Strictly Causal Pivots (left_bars=5, right_bars=3)        │
│  - Micro-Structure Shift & Range Low Liquidity Sweep/Reclaim │
└──────────────────────────────┬───────────────────────────────┘
                               │
                               ▼
┌──────────────────────────────────────────────────────────────┐
│             PHASE 6: Rocket Scoring Engine (v3.0)            │
│  - Hard Gate: Market Location (100% or REJECT)               │
│  - Pillar 2: Accumulation Strength Score (0-100%)            │
│  - Pillar 3: Volume Momentum & Whale Absorption (0-100%)     │
│  - Pillar 4: Technical Setup & Reversal Candlesticks (0-100%)│
│  - Composite Rocket Score >= 70%                             │
└──────────────────────────────┬───────────────────────────────┘
                               │
                               ▼
┌──────────────────────────────────────────────────────────────┐
│             PHASE 7: Risk & Trade Mechanics Engine           │
│  - Entry Zone (Support bounds & 15m Reclaim)                 │
│  - Stop Loss (Below Swing Low - 0.5 ATR buffer)              │
│  - Targets: TP1 (+3%), TP2 (+6%), TP3 (+9% Trailing trigger) │
│  - Risk / Reward Validation (RR >= 1:1)                      │
│  - Position Sizing (2% - 3% Capital Risk per trade)          │
└──────────────────────────────┬───────────────────────────────┘
                               │
                               ▼
┌──────────────────────────────────────────────────────────────┐
│            PHASE 8: VectorBT Gate & Validation Tests         │
│  - Historical In-Sample & Out-of-Sample Walk-Forward Backtest│
│  - Realistic Fee (0.10% Taker / 0.05% Maker) & Slippage (0.1%)│
│  - Anti-Lookahead Synthetic Integrity Tests                  │
└──────────────────────────────┬───────────────────────────────┘
                               │
                               ▼
┌──────────────────────────────────────────────────────────────┐
│          PHASE 10: Strict Arabic Telegram Notifier           │
│  - Formats output exactly matching Section 7 Master Template │
│  - Deduplication via signal hash to prevent repeat alerts    │
└──────────────────────────────────────────────────────────────┘
```

---

## 4. Quality & Testing Gates Matrix

| Gate ID | Target Metric | Enforcement Mechanism |
| :--- | :--- | :--- |
| **QG-1** | Zero Lookahead Bias | Synthetic future-extension invariance unit test (`test_no_lookahead.py`) |
| **QG-2** | Data Integrity | Rejection of incomplete candles and gaps $> 2$ intervals |
| **QG-3** | Market Location Gate | 100% binary pass on Downtrend + Support + Macro RSI |
| **QG-4** | Risk/Reward Gate | Blended RR $\ge 1:1$ and TP2 RR $\ge 1:1$ |
| **QG-5** | Backtest Robustness | VectorBT Win Rate $\ge 55\%$, Profit Factor $\ge 1.25$ |
| **QG-6** | Format Conformance | Exact string-level regex match of Arabic Telegram output template |
