# MEXC Rocket Transition Detector v3.0 — Strategy Specification

## 1. Sequence of Transition
The system evaluates pairs strictly through an ordered transition pipeline:

$$\text{Strong Downtrend} \longrightarrow \text{Capitulation} \longrightarrow \text{Selling Exhaustion} \longrightarrow \text{Absorption / Accumulation} \longrightarrow \text{Volatility Compression} \longrightarrow \text{Liquidity Sweep / Reclaim} \longrightarrow \text{Early Entry Setup}$$

---

## 2. Mathematical Definitions of Core Concepts

### 2.1 Strong Downtrend ($\text{DOWNTREND}$)
- **Timeframe**: Macro (4H / 1D).
- **Peak-to-Trough Decline**:
  $$\text{Drawdown}_{\text{macro}} = \frac{\max(\text{High}_{t-N \dots t}) - \text{Close}_t}{\max(\text{High}_{t-N \dots t})} \ge 0.30 \quad (30\%)$$
  where lookback $N = 40$ bars on the 4H timeframe.
- **Trend Slope**:
  $$\text{EMA}_{20} < \text{EMA}_{50} \quad \text{and} \quad \text{Close}_t < \text{EMA}_{50}$$
  confirming clear bearish macro trend prior to the base formation.

---

### 2.2 Capitulation ($\text{CAPITULATION}$)
The panic sell-off event that clears leveraged/weak positions and marks the terminal phase of the downtrend:
- **Volume Spike**:
  $$\text{Volume}_k \ge 2.50 \times \text{Median}(\text{Volume}_{k-30 \dots k-1})$$
  occurring within the last 30 bars.
- **Range Expansion**:
  $$\text{Range}_k = (\text{High}_k - \text{Low}_k) \ge 2.0 \times \text{ATR}_{14}(k)$$
- **Bearish Closing**:
  $$\text{Close}_k < \text{Open}_k \quad \text{with high downward momentum}.$$

---

### 2.3 Selling Exhaustion ($\text{EXHAUSTION}$)
The point where aggressive market sellers run out of supply, evidenced by price deceleration:
- **Decline Velocity Contraction**:
  Divide the recent decline into two equal halves (Window $W = 20$, Half $H = 10$):
  $$\Delta P_{\text{earlier}} = \text{High}_{t-20 \dots t-11} - \text{Low}_{t-20 \dots t-11}$$
  $$\Delta P_{\text{recent}} = \text{High}_{t-10 \dots t} - \text{Low}_{t-10 \dots t}$$
  $$\text{Momentum Decay Ratio} = \frac{\Delta P_{\text{recent}}}{\max(\Delta P_{\text{earlier}}, 0.5 \times \text{ATR}_{14})} \le 0.70$$
- **Support Clustering**:
  The lows of the last 15 bars cluster within a tight horizontal tolerance:
  $$\max(\text{Lows}_{t-15 \dots t}) - \min(\text{Lows}_{t-15 \dots t}) \le 1.8 \times \text{ATR}_{14}$$
  indicating price is repeatedly refusing to make fresh lower lows.

---

### 2.4 Selling Absorption & Whale Accumulation ($\text{ABSORPTION}$)
Institutional limit-buy orders absorbing market sell orders without allowing price to fall:
- **Whale Absorption Metric**:
  Elevated sell-side volume with constrained price drop:
  $$\text{Volume Surge Ratio} = \frac{\text{Mean}(\text{Volume}_{t-5 \dots t})}{\text{Median}(\text{Volume}_{t-30 \dots t-6})} \ge 1.30$$
  $$\text{Downward Price Progress} = \frac{\max(\text{Close}_{t-5 \dots t}) - \min(\text{Close}_{t-5 \dots t})}{\text{Close}_t} \le 0.025 \quad (2.5\%)$$
- **Lower Wick Absorption**:
  Presence of long lower shadows rejecting lower levels:
  $$\text{Lower Wick Pct} = \frac{\min(\text{Open}_i, \text{Close}_i) - \text{Low}_i}{\text{High}_i - \text{Low}_i + \epsilon} \ge 0.35 \quad (35\%)$$
  in at least 2 of the last 5 candles.

---

### 2.5 Volatility Compression ($\text{COMPRESSION}$)
Equilibrium reached as supply and demand balance before an explosive move:
- **ATR / Range Compression Ratio**:
  $$\text{Range Pct}_i = \frac{\text{High}_i - \text{Low}_i}{\text{Close}_i}$$
  $$\text{Compression Ratio} = \frac{\text{Median}(\text{Range Pct}_{t-9 \dots t})}{\text{Median}(\text{Range Pct}_{t-29 \dots t})} \le 0.70$$
- **Bollinger Band Squeeze**:
  $$\text{Bandwidth}_t = \frac{\text{Upper BB}_{20,2} - \text{Lower BB}_{20,2}}{\text{SMA}_{20}} \le \text{Percentile}_{20}(\text{Bandwidth}_{t-60 \dots t})$$

---

### 2.6 Liquidity Sweep and Reclaim ($\text{SWEEP\_RECLAIM}$)
Liquidity grab below the range lows followed by an immediate causal reclaim:
- Let $L_{\text{key}} = \min(\text{Low}_{t-30 \dots t-4})$ be a confirmed swing low.
- At bar $s \in [t-3, t-1]$:
  $$\text{Low}_s < L_{\text{key}} \quad (\text{Sweep of liquidity below support})$$
- At closed bar $t$:
  $$\text{Close}_t > L_{\text{key}} \quad (\text{Immediate bullish reclaim})$$
  with $\text{Close}_t > \text{Open}_t$ or bullish engulfing characteristic.

---

### 2.7 Volume Momentum & Divergence ($\text{VOLUME\_MOMENTUM}$)
- **On-Balance Volume (OBV) Divergence**:
  Between bar $A$ (prior swing low) and bar $B$ (current swing low):
  $$\text{Price}(B) \le \text{Price}(A) \times 1.01 \quad \text{and} \quad \text{OBV}(B) > \text{OBV}(A)$$
  Proving accumulation during flat or declining prices.
- **Volume Ratio Shift**:
  $$\text{Volume Ratio} = \frac{\text{Volume}_t}{\text{Median}(\text{Volume}_{t-20 \dots t-1})} \ge 1.25$$

---

## 3. Rocket Scoring Engine Formulation

The Rocket Score ($S_{\text{rocket}} \in [0, 100]$) is calculated across four pillars:

$$S_{\text{rocket}} = w_1 S_{\text{market}} + w_2 S_{\text{accum}} + w_3 S_{\text{volume}} + w_4 S_{\text{tech}}$$

Where:
- $w_1 = 0.25$ (Market Location)
- $w_2 = 0.30$ (Accumulation Strength)
- $w_3 = 0.25$ (Volume Momentum)
- $w_4 = 0.20$ (Technical Setup)

### Pillar 1: Market Location Score ($S_{\text{market}}$) — HARD GATE
Must equal $100\%$ or trade is rejected:
$$S_{\text{market}} = \begin{cases} 100\% & \text{if } \text{Drawdown} \ge 30\% \land \text{At Support} \land \text{Macro RSI} \le 45 \\ 0\% & \text{otherwise} \implies \text{REJECTED} \end{cases}$$

### Pillar 2: Accumulation Strength Score ($S_{\text{accum}}$)
- Range Stability: $35$ points (price staying within $\pm 2.0 \times \text{ATR}$)
- Volatility Compression Ratio $\le 0.70$: $35$ points
- Failed Breakdown / Sweep Reclaim: $30$ points
- Maximum = $100$ points.

### Pillar 3: Volume Momentum Score ($S_{\text{volume}}$)
- Whale Absorption detected: $40$ points
- Positive OBV Divergence: $35$ points
- Volume Ratio $\ge 1.30\times$: $25$ points
- Maximum = $100$ points.

### Pillar 4: Technical Setup Score ($S_{\text{tech}}$)
- Bullish Reversal Candlestick at Support (Hammer, Bullish Engulfing, Piercing): $40$ points
- Micro-Downtrend Break (15M BOS): $35$ points
- Momentum Indicator Cross (RSI Cross above 45 / MACD Bullish Crossover): $25$ points
- Maximum = $100$ points.

**Qualification Threshold**:
$$\text{Total Score} \ge 70.0\% \quad \text{AND} \quad S_{\text{market}} = 100\%$$

---

## 4. Trade Mechanics & Risk Management

### 4.1 Levels Calculation
1. **Entry Price ($P_{\text{entry}}$)**:
   $$P_{\text{entry}} = \text{Close}_t \quad (\text{Current confirmed candle close at reclaim/breakout})$$
   $$\text{Entry Zone} = [P_{\text{entry}} \times 0.995, P_{\text{entry}} \times 1.005]$$
2. **Stop Loss ($P_{\text{SL}}$)**:
   $$P_{\text{SL}} = \min(\text{Lows of accumulation base}) - 0.5 \times \text{ATR}_{14}$$
   $$\text{SL Distance Pct} = \frac{P_{\text{entry}} - P_{\text{SL}}}{P_{\text{entry}}}$$
3. **Take Profit Targets**:
   - $\text{TP1} = P_{\text{entry}} \times 1.030 \quad (+3.0\%)$
   - $\text{TP2} = P_{\text{entry}} \times 1.060 \quad (+6.0\%)$
   - $\text{TP3} = P_{\text{entry}} \times 1.090 \quad (+9.0\% \text{ Trailing Stop Trigger / Breakeven})$
4. **Risk-to-Reward (RR)**:
   $$RR = \frac{6.0\%}{\text{SL Distance Pct}} \quad \text{and} \quad RR_{\text{blended}} = \frac{4.5\%}{\text{SL Distance Pct}}$$
   **Mandatory Rule**: If $RR < 1.0$, the signal is automatically **REJECTED**.

### 4.2 Capital Allocation
- Recommended risk per trade: $2.0\% - 3.0\%$ of portfolio equity.
- Position Size (USDT):
  $$\text{Position Size} = \frac{\text{Capital} \times \text{RiskPct}}{\text{SL Distance Pct}}$$

---

## 5. Explosion Timing Classification

| Classification | Arabic Label | Quantitative Criteria |
| :--- | :--- | :--- |
| **Immediate (1-4 Hours)** | `قريب جداً (1-4 ساعات)` | 4H Compression Ratio $\le 0.70$ + 1H Positive OBV Divergence + 15M Micro BOS with Volume $\ge 1.4\times$ |
| **Imminent (4-12 Hours)** | `قريب (4-12 ساعة)` | 4H & 1H both in confirmed accumulation + Volatility Squeeze active + 15M consolidating near support |
| **Developing (12-24 Hours)** | `متوسط (12-24 ساعة)` | 4H in deep accumulation + 1H forming secondary test / sweep reclaim in progress |

---

## 6. Zero Look-Ahead Bias Guarantee (Causal Invariance)

To ensure zero lookahead bias:
1. **Closed Candle Rule**: Candle at index $t$ is only processed after timestamp $t + \Delta t$.
2. **Lagged Rolling Statistics**: All rolling medians, means, and ATRs are calculated using `.shift(1)` so bar $t$ never contributes to its own baseline threshold.
3. **Strictly Causal Pivots**: A swing low at index $p$ requiring right window $r=3$ is only registered at evaluation bar $t \ge p + 3$. Appending future bars $t+1 \dots t+k$ cannot alter past registered pivots or past trade signals.
