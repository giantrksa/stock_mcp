# Quick Start Guide

## Installation (5 minutes)

### Step 1: Setup Environment

The conda environment is already created! Activate it:

```bash
conda activate stock_agent
```

All dependencies are installed and tested ✓

### Step 2: Configure Claude Code

Add this to your Claude Code MCP settings:

**Location**: `~/.config/claude-code/mcp_settings.json` or `~/Library/Application Support/Claude/claude_desktop_config.json`

```json
{
  "mcpServers": {
    "idx-stock-analysis": {
      "command": "/opt/anaconda3/envs/stock_agent/bin/python",
      "args": ["-m", "src.mcp_server"],
      "cwd": "/Users/antariksa/Project/stock_ai_agent"
    }
  }
}
```

**Important**: Use the FULL path to the conda environment Python!

### Step 3: Restart Claude Code

Close and reopen Claude Code to load the MCP server.

### Step 4: Test It!

Ask Claude Code:

```
What's the current price of BBCA?
```

You should see the stock price and details!

## What You Can Ask

### Basic Queries
- "What's the price of TLKM?"
- "Show me BBRI technical indicators"
- "Get ASII fundamentals"
- "What are today's top market movers?"

### Buy/Sell Analysis
- "Should I buy BBCA right now?"
- "Analyze BBRI and tell me if I should sell"
- "Compare BBCA vs BMRI - which is better?"
- "Is TLKM oversold?"

### Advanced Queries
- "Find stocks with RSI below 30"
- "Show me banking stocks with high dividend yield"
- "Analyze the entire IDX30 index"
- "Give me hourly updates on my watchlist: BBCA, BBRI, TLKM"

## Available MCP Tools

Claude Code can use these 7 tools:

1. **get_stock_price** - Current price & basic info
2. **get_historical_data** - Price history (OHLCV)
3. **get_technical_indicators** - RSI, MACD, MA, Bollinger Bands
4. **get_fundamentals** - P/E, P/B, ROE, margins, etc.
5. **get_market_movers** - Top gainers/losers
6. **log_recommendation** - Save buy/sell decisions
7. **get_recommendation_history** - View past recommendations

## Logging

All recommendations are automatically saved to:
```
logs/recommendations_YYYYMM.jsonl
```

Each entry includes:
- Timestamp
- Symbol
- Action (BUY/SELL/HOLD)
- Price
- Reason
- Confidence level
- Technical/fundamental data

## Common Indonesian Stocks

Major IDX stocks (just use the code without .JK):

**Banking**: BBCA, BBRI, BMRI, BBNI, BBTN
**Telecom**: TLKM, EXCL
**Consumer**: UNVR, INDF, ICBP
**Automotive**: ASII, UNTR
**Mining**: ADRO, PTBA, ANTM, ITMG
**Cement**: SMGR, INTP
**Energy**: PGAS

## Market Hours (WIB)

- Pre-open: 08:45-09:00
- Session 1: 09:00-12:00
- Break: 12:00-13:30
- Session 2: 13:30-16:00

## Troubleshooting

**MCP tools not showing up?**
- Check the `cwd` path in config is correct
- Use FULL path to conda python: `/opt/anaconda3/envs/stock_agent/bin/python`
- Restart Claude Code

**No data for stock?**
- Market may be closed (check time)
- Verify ticker symbol is correct
- Try a major stock like BBCA first

**Import errors?**
- Activate conda environment: `conda activate stock_agent`
- Verify installation: `python test_server.py`

## Example Session

```
You: What's the current price of BBCA?

Claude: *uses get_stock_price tool*
BBCA.JK (Bank Central Asia)
Current Price: Rp 8,275
Change: -25 (-0.30%)
Volume: 15,234,500
Market Cap: Rp 997 trillion

You: Should I buy it?

Claude: *uses get_technical_indicators and get_fundamentals tools*

Let me analyze BBCA...

Technical Analysis:
- RSI: 62.02 (Neutral, slightly bullish momentum)
- MACD: 95.23 (Above signal line - bullish)
- Price vs SMA50: Above (uptrend confirmed)

Fundamental Analysis:
- P/E Ratio: 18.5 (premium valuation)
- ROE: 22.5% (excellent profitability)
- P/B: 4.2 (expensive vs peers)

RECOMMENDATION: HOLD
Confidence: MEDIUM

Reason: BBCA is a quality bank with strong fundamentals, but
currently trading at premium valuation. RSI at 62 suggests some
bullish momentum remaining, but limited upside. Better entry
would be at Rp 8,000-8,100 level.

*logs this recommendation automatically*
```

## Daily Usage Pattern

**Morning (09:00)**: Ask for market movers
```
Show me today's top market movers
```

**Hourly Updates (during trading)**:
```
Analyze my watchlist: BBCA, BBRI, TLKM, ASII
Give me buy/sell signals for each
```

**Before Market Close (15:30)**:
```
Summary of my recommendations today
Any last minute opportunities?
```

**After Close (16:30)**:
```
Show my recommendation history for today
Calculate my potential P&L if I followed all BUY signals
```

Happy trading! 🚀
