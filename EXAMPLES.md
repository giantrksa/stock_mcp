# Usage Examples - Indonesian Stock MCP

## Example Conversations with Claude Code

### Example 1: Quick Price Check

**You**: What's the current price of BBCA?

**Claude Code**: *Uses get_stock_price tool*

```
BBCA.JK (Bank Central Asia)
Current Price: Rp 9,750
Change: +75 (+0.77%)
Volume: 12,450,000
Market Cap: Rp 1,175 trillion
Sector: Financial Services
```

---

### Example 2: Technical Analysis

**You**: Show me technical indicators for TLKM

**Claude Code**: *Uses get_technical_indicators tool*

```
TLKM.JK Technical Analysis (2025-10-25)

Current Price: Rp 3,540

Indicators:
- RSI(14): 45.2 → NEUTRAL
- MACD: -12.5 (below signal) → BEARISH
- SMA(20): Rp 3,580
- SMA(50): Rp 3,620
- Price vs SMA(50): Below → BEARISH

Bollinger Bands:
- Upper: Rp 3,680
- Middle: Rp 3,540
- Lower: Rp 3,400
- Position: Near middle → NEUTRAL

Signals:
- Trend: DOWNTREND (SMA20 < SMA50)
- Momentum: WEAK
- Overall: NEUTRAL to BEARISH
```

---

### Example 3: Buy/Sell Decision

**You**: Should I buy BBRI right now?

**Claude Code**: *Uses multiple tools: get_stock_price, get_technical_indicators, get_fundamentals*

```
BBRI.JK Analysis (2025-10-25 14:30 WIB)

Current Price: Rp 5,125

Technical Analysis:
✓ RSI: 32.1 (OVERSOLD - potential buy signal)
✓ MACD: Positive crossover (BULLISH)
✗ Price below SMA(50): Rp 5,280 (BEARISH trend)
✓ Near lower Bollinger Band (potential bounce)

Fundamental Analysis:
✓ P/E Ratio: 8.5 (undervalued vs sector avg 12)
✓ P/B Ratio: 1.8 (reasonable)
✓ ROE: 18.2% (strong profitability)
✓ Dividend Yield: 4.2% (attractive)
✗ Revenue Growth: 3.1% (slowing)

RECOMMENDATION: BUY
Confidence: MEDIUM

Reasoning:
BBRI shows oversold conditions (RSI 32) with MACD bullish crossover.
Fundamentals are strong with attractive P/E of 8.5 and 4.2% dividend yield.
However, overall market trend is bearish. Suitable for value investors
with medium-term horizon. Consider dollar-cost averaging.

Entry: Rp 5,100-5,150
Target: Rp 5,500 (7.3% upside)
Stop Loss: Rp 4,900 (4.4% downside)
```

**Claude Code**: *Uses log_recommendation tool to save this*

---

### Example 4: Market Overview

**You**: Show me today's top market movers

**Claude Code**: *Uses get_market_movers tool*

```
Indonesian Market Movers (2025-10-25)

Top Gainers:
1. AMMN.JK +8.2% → Rp 2,890
2. EMTK.JK +5.1% → Rp 1,450
3. BBCA.JK +3.4% → Rp 9,750
4. ICBP.JK +2.8% → Rp 11,200
5. UNVR.JK +2.1% → Rp 3,680

Top Losers:
1. ANTM.JK -6.5% → Rp 1,120
2. ADRO.JK -4.2% → Rp 2,340
3. PTBA.JK -3.8% → Rp 2,580
4. INTP.JK -2.9% → Rp 8,450
5. GGRM.JK -2.3% → Rp 24,500

Market Sentiment: MIXED
Financials and Consumer stocks up, Mining/Commodities down
```

---

### Example 5: Compare Two Stocks

**You**: Compare BBCA and BBRI, which is better to buy?

**Claude Code**: *Uses get_stock_price, get_fundamentals, get_technical_indicators for both*

```
BBCA vs BBRI Comparison

Price & Performance:
- BBCA: Rp 9,750 (+0.77% today)
- BBRI: Rp 5,125 (-1.2% today)

Valuation:
                BBCA    BBRI
P/E Ratio:      18.5    8.5
P/B Ratio:      4.2     1.8
Dividend Yield: 2.1%    4.2%
ROE:            22.5%   18.2%

Technical:
                BBCA        BBRI
RSI:            68 (near OB) 32 (oversold)
Trend:          UPTREND     DOWNTREND
MACD:           BULLISH     BULLISH

Analysis:

BBCA (Bank Central Asia):
+ Premium quality bank with highest ROE
+ Strong uptrend with bullish momentum
- Expensive valuation (P/E 18.5, P/B 4.2)
- Low dividend yield
- RSI approaching overbought (68)

BBRI (Bank Rakyat Indonesia):
+ Value play with P/E 8.5
+ High dividend yield (4.2%)
+ Oversold RSI (32) - potential bounce
+ Government-backed stability
- Downtrend still in effect
- Lower profitability vs BBCA

RECOMMENDATION:

For Growth Investors: HOLD on BBCA (wait for pullback)
For Value/Income Investors: BUY BBRI (oversold + high dividend)

Risk-Adjusted Choice: BBRI
- Better risk/reward at current levels
- Oversold condition offers entry opportunity
- Higher margin of safety

Allocation Suggestion:
60% BBRI (value + dividend)
40% BBCA (wait for dip to Rp 9,400)
```

---

### Example 6: Check Recommendation History

**You**: Show me my recommendation history for the last 7 days

**Claude Code**: *Uses get_recommendation_history tool*

```
Recommendation History (Last 7 Days)

Total Recommendations: 12

2025-10-25 14:30 - BBRI.JK
Action: BUY @ Rp 5,125
Confidence: MEDIUM
Reason: Oversold RSI + strong fundamentals

2025-10-25 10:15 - ASII.JK
Action: HOLD @ Rp 5,850
Confidence: HIGH
Reason: Consolidating near resistance

2025-10-24 14:00 - TLKM.JK
Action: SELL @ Rp 3,580
Confidence: MEDIUM
Reason: Broken support + weak technicals

2025-10-24 11:30 - BBCA.JK
Action: HOLD @ Rp 9,650
Confidence: HIGH
Reason: Extended rally, wait for pullback

2025-10-23 15:45 - UNVR.JK
Action: BUY @ Rp 3,600
Confidence: LOW
Reason: Defensive play in uncertain market

[...7 more recommendations...]

Performance Tracking:
- BUY recommendations: 5
- SELL recommendations: 2
- HOLD recommendations: 5
```

---

### Example 7: Hourly Check (During Market Hours)

**You**: Give me the hourly market update

**Claude Code**: *Runs full analysis of watchlist*

```
Hourly Market Update - 2025-10-25 13:00 WIB (Session 2)

Market Status: OPEN
Time: Mid-afternoon session

Index Overview:
- IHSG: 7,245 (+0.35%)
- Trading Activity: MODERATE

Actionable Opportunities:

BUY Signals:
1. BBRI.JK @ Rp 5,125
   - RSI oversold (32)
   - Near support
   - Confidence: MEDIUM

2. UNTR.JK @ Rp 24,800
   - Bullish MACD crossover
   - Volume spike
   - Confidence: MEDIUM

SELL Signals:
1. GGRM.JK @ Rp 24,500
   - RSI overbought (76)
   - Bearish divergence
   - Confidence: HIGH

HOLD/Watch:
- BBCA, ASII, TLKM - No clear signals

Next Update: 14:00 WIB (1 hour)
```

---

## Tips for Best Results

1. **Be Specific**: Ask about specific stocks by their ticker symbol
2. **Context Matters**: Mention your investment timeframe (day trading, swing, long-term)
3. **Risk Tolerance**: Share your risk appetite for better recommendations
4. **Combine Analysis**: Ask for both technical AND fundamental analysis
5. **Regular Updates**: Check hourly during market hours for active opportunities

## Sample Questions to Ask

- "What are the best value stocks in banking sector?"
- "Is ASII breaking out? Show me the chart pattern"
- "BBCA just dropped 3%, should I buy the dip?"
- "Compare all telecommunication stocks (TLKM, EXCL)"
- "What's the sentiment on mining stocks today?"
- "My portfolio: BBCA, BBRI, ASII - what should I adjust?"
- "Find me stocks with RSI below 30 (oversold)"
- "Which stocks have P/E ratio under 10?"

The MCP server provides all the data - you just ask naturally! 🚀
