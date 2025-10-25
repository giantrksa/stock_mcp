# Setup Guide - Indonesian Stock MCP Server

## Prerequisites

- Python 3.10 or higher
- Claude Code installed
- pip or uv package manager

## Installation

### 1. Install Dependencies

```bash
cd /Users/antariksa/Project/stock_ai_agent

# Using pip
pip install -r requirements.txt

# OR using uv (faster)
pip install uv
uv pip install -r requirements.txt
```

**Note**: If you have trouble installing `ta-lib`, you can skip it and the server will still work (just without some advanced technical indicators). On macOS:

```bash
brew install ta-lib
pip install ta-lib
```

### 2. Configure Claude Code

You need to add the MCP server to Claude Code's configuration. The location depends on your setup:

**Option A: Claude Desktop Config** (if using Claude Desktop)
- Location: `~/Library/Application Support/Claude/claude_desktop_config.json` (macOS)
- Location: `%APPDATA%/Claude/claude_desktop_config.json` (Windows)

**Option B: Claude Code MCP Settings** (if using CLI)
- Location: `~/.config/claude-code/mcp_settings.json`

Add this configuration:

```json
{
  "mcpServers": {
    "idx-stock-analysis": {
      "command": "python",
      "args": [
        "-m",
        "src.mcp_server"
      ],
      "cwd": "/Users/antariksa/Project/stock_ai_agent"
    }
  }
}
```

**Important**: Replace the `cwd` path with the actual path to your project!

### 3. Verify Installation

Restart Claude Code, then test the MCP server:

```
In Claude Code, ask:
"Use the get_stock_price tool to check BBCA stock"
```

If it works, you'll see the current price of BBCA.JK (Bank Central Asia).

## Usage

### Basic Stock Analysis

Ask Claude Code questions like:

- "What's the current price of BBCA?"
- "Show me technical indicators for TLKM"
- "Analyze BBRI fundamentals"
- "What are the top market movers today?"

### Buy/Sell Recommendations

For hourly recommendations during market hours:

- "Should I buy or sell BBCA right now?"
- "Analyze ASII and tell me if it's a good buy"
- "Compare BBRI and BBCA, which should I invest in?"

Claude Code will use the MCP tools to:
1. Fetch current price
2. Calculate technical indicators
3. Check fundamentals
4. Provide buy/sell/hold recommendation
5. Log the recommendation to `logs/` folder

### Check Recommendation History

- "Show me my recommendation history for the last 30 days"
- "What did I recommend for BBCA last week?"

## Market Hours

Indonesian Stock Exchange (IDX) trading hours (WIB):
- Pre-open: 08:45-09:00
- Session 1: 09:00-12:00
- Break: 12:00-13:30
- Session 2: 13:30-16:00

For best results, use during market hours when stocks are actively trading.

## Common Indonesian Stocks

Major IDX stocks (use without .JK suffix):
- **Banking**: BBCA, BBRI, BMRI, BBNI
- **Telecom**: TLKM, EXCL
- **Consumer**: UNVR, INDF, ICBP
- **Auto**: ASII, UNTR
- **Mining**: ADRO, PTBA, ANTM
- **Cement**: SMGR, INTP

## Logs

All recommendations are saved to:
```
logs/recommendations_YYYYMM.jsonl
```

Each log entry contains:
- Timestamp
- Symbol
- Action (BUY/SELL/HOLD)
- Price
- Reason
- Confidence level
- Metadata (indicators, fundamentals)

## Troubleshooting

### MCP Server Not Found

If Claude Code says "Unknown tool", check:
1. MCP config file has correct path in `cwd`
2. You restarted Claude Code after adding config
3. Dependencies are installed (`pip list | grep mcp`)

### No Data for Stock

If you get "No data available":
1. Verify the stock symbol is correct (e.g., "BBCA" not "BBCA.JK")
2. Check if the stock is actually listed on IDX
3. Try a different stock to test the connection

### Import Errors

If you see Python import errors:
1. Make sure you're in the right directory
2. Verify all dependencies are installed
3. Check Python version (needs 3.10+)

```bash
python --version
pip list | grep -E "mcp|yfinance|pandas"
```

## Advanced Configuration

### Custom Watchlist

Edit the `idx_stocks` list in `src/mcp_server.py:get_market_movers()` to add your favorite stocks.

### Adjust Indicator Parameters

Technical indicators can be customized in `src/mcp_server.py:get_technical_indicators()`:
- RSI period (default: 14)
- MACD settings (default: 12, 26, 9)
- Moving averages (default: 20, 50)
- Bollinger Bands (default: 20, 2)

## Next Steps

Once set up, you can:
1. Ask for stock analysis anytime during trading hours
2. Review logs to track your decisions
3. Build a systematic trading strategy based on logged recommendations
4. Expand the MCP server with more tools (news scraping, sentiment analysis, etc.)

Enjoy your AI-powered Indonesian stock analysis! 🚀
