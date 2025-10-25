#!/usr/bin/env python3
"""
Indonesian Stock Analysis MCP Server

Provides tools for analyzing Indonesian stocks (IDX) through Model Context Protocol.
Use with Claude Code for real-time stock analysis and buy/sell recommendations.
"""

import json
import logging
import re
from datetime import datetime, timedelta
from pathlib import Path
from typing import Any, Optional, Dict, List
from urllib.parse import quote_plus

import pandas as pd
import yfinance as yf
import requests
from bs4 import BeautifulSoup
from mcp.server import Server
from mcp.server.stdio import stdio_server
from mcp.types import Tool, TextContent
from ta.momentum import RSIIndicator
from ta.trend import MACD, SMAIndicator, EMAIndicator
from ta.volatility import BollingerBands

# Setup logging
logging.basicConfig(level=logging.INFO)
logger = logging.getLogger("idx-stock-mcp")

# Create logs directory
LOGS_DIR = Path(__file__).parent.parent / "logs"
LOGS_DIR.mkdir(exist_ok=True)

# MCP Server instance
app = Server("idx-stock-analysis")


def ensure_idx_ticker(symbol: str) -> str:
    """Ensure ticker has .JK suffix for Indonesian stocks"""
    symbol = symbol.upper().strip()
    if not symbol.endswith(".JK"):
        symbol = f"{symbol}.JK"
    return symbol


def log_recommendation(
    symbol: str,
    action: str,
    price: float,
    reason: str,
    confidence: str,
    metadata: Optional[dict] = None
) -> dict:
    """Log buy/sell recommendation to knowledge base"""
    log_file = LOGS_DIR / f"recommendations_{datetime.now().strftime('%Y%m')}.jsonl"

    recommendation = {
        "timestamp": datetime.now().isoformat(),
        "symbol": symbol,
        "action": action,  # BUY, SELL, HOLD
        "price": price,
        "reason": reason,
        "confidence": confidence,  # HIGH, MEDIUM, LOW
        "metadata": metadata or {}
    }

    with open(log_file, "a") as f:
        f.write(json.dumps(recommendation) + "\n")

    return recommendation


@app.list_tools()
async def list_tools() -> list[Tool]:
    """List available MCP tools for stock analysis"""
    return [
        Tool(
            name="get_stock_price",
            description="Get current/latest price and basic info for an Indonesian stock (IDX). "
                       "Provide symbol without .JK suffix (e.g., 'BBCA' not 'BBCA.JK')",
            inputSchema={
                "type": "object",
                "properties": {
                    "symbol": {
                        "type": "string",
                        "description": "Stock ticker symbol (e.g., BBCA, BBRI, TLKM)"
                    }
                },
                "required": ["symbol"]
            }
        ),
        Tool(
            name="get_historical_data",
            description="Get historical OHLCV data for Indonesian stock analysis. "
                       "Returns daily price data for specified period.",
            inputSchema={
                "type": "object",
                "properties": {
                    "symbol": {
                        "type": "string",
                        "description": "Stock ticker symbol (e.g., BBCA, BBRI)"
                    },
                    "period": {
                        "type": "string",
                        "description": "Time period: 1d, 5d, 1mo, 3mo, 6mo, 1y, 2y, 5y, max",
                        "default": "3mo"
                    }
                },
                "required": ["symbol"]
            }
        ),
        Tool(
            name="get_technical_indicators",
            description="Calculate technical indicators (RSI, MACD, Moving Averages, Bollinger Bands) "
                       "for an Indonesian stock. Useful for identifying buy/sell signals.",
            inputSchema={
                "type": "object",
                "properties": {
                    "symbol": {
                        "type": "string",
                        "description": "Stock ticker symbol"
                    },
                    "period": {
                        "type": "string",
                        "description": "Historical period for calculation",
                        "default": "6mo"
                    }
                },
                "required": ["symbol"]
            }
        ),
        Tool(
            name="get_fundamentals",
            description="Get fundamental data for Indonesian stock (P/E, P/B, Market Cap, "
                       "EPS, Dividend Yield, etc.). Essential for value investing analysis.",
            inputSchema={
                "type": "object",
                "properties": {
                    "symbol": {
                        "type": "string",
                        "description": "Stock ticker symbol"
                    }
                },
                "required": ["symbol"]
            }
        ),
        Tool(
            name="log_recommendation",
            description="Log a buy/sell/hold recommendation to the knowledge base. "
                       "All recommendations are saved to logs/ directory for tracking.",
            inputSchema={
                "type": "object",
                "properties": {
                    "symbol": {
                        "type": "string",
                        "description": "Stock ticker symbol"
                    },
                    "action": {
                        "type": "string",
                        "enum": ["BUY", "SELL", "HOLD"],
                        "description": "Recommended action"
                    },
                    "price": {
                        "type": "number",
                        "description": "Current stock price"
                    },
                    "reason": {
                        "type": "string",
                        "description": "Analysis and reasoning for recommendation"
                    },
                    "confidence": {
                        "type": "string",
                        "enum": ["HIGH", "MEDIUM", "LOW"],
                        "description": "Confidence level in recommendation"
                    },
                    "metadata": {
                        "type": "object",
                        "description": "Additional metadata (indicators, fundamentals, etc.)",
                        "default": {}
                    }
                },
                "required": ["symbol", "action", "price", "reason", "confidence"]
            }
        ),
        Tool(
            name="get_recommendation_history",
            description="Get historical buy/sell recommendations from logs. "
                       "Useful for reviewing past decisions and performance.",
            inputSchema={
                "type": "object",
                "properties": {
                    "symbol": {
                        "type": "string",
                        "description": "Stock symbol (optional - if not provided, returns all)"
                    },
                    "days": {
                        "type": "integer",
                        "description": "Number of days to look back",
                        "default": 30
                    }
                },
                "required": []
            }
        ),
        Tool(
            name="get_market_movers",
            description="Get top gainers and losers in Indonesian market. "
                       "Analyzes a watchlist of major IDX stocks.",
            inputSchema={
                "type": "object",
                "properties": {
                    "limit": {
                        "type": "integer",
                        "description": "Number of stocks to return",
                        "default": 10
                    }
                },
                "required": []
            }
        )
    ]


@app.call_tool()
async def call_tool(name: str, arguments: Any) -> list[TextContent]:
    """Handle tool calls"""

    try:
        if name == "get_stock_price":
            symbol = ensure_idx_ticker(arguments["symbol"])
            stock = yf.Ticker(symbol)
            info = stock.info

            # Get latest price data
            hist = stock.history(period="1d")
            if hist.empty:
                return [TextContent(type="text", text=f"No data available for {symbol}")]

            latest = hist.iloc[-1]

            result = {
                "symbol": symbol,
                "name": info.get("longName", "N/A"),
                "current_price": float(latest['Close']),
                "open": float(latest['Open']),
                "high": float(latest['High']),
                "low": float(latest['Low']),
                "volume": int(latest['Volume']),
                "change": float(latest['Close'] - latest['Open']),
                "change_percent": float((latest['Close'] - latest['Open']) / latest['Open'] * 100),
                "currency": info.get("currency", "IDR"),
                "market_cap": info.get("marketCap", "N/A"),
                "sector": info.get("sector", "N/A"),
                "industry": info.get("industry", "N/A")
            }

            return [TextContent(
                type="text",
                text=json.dumps(result, indent=2, default=str)
            )]

        elif name == "get_historical_data":
            symbol = ensure_idx_ticker(arguments["symbol"])
            period = arguments.get("period", "3mo")

            stock = yf.Ticker(symbol)
            hist = stock.history(period=period)

            if hist.empty:
                return [TextContent(type="text", text=f"No historical data for {symbol}")]

            # Convert to JSON-friendly format
            result = {
                "symbol": symbol,
                "period": period,
                "data_points": len(hist),
                "start_date": hist.index[0].strftime("%Y-%m-%d"),
                "end_date": hist.index[-1].strftime("%Y-%m-%d"),
                "summary": {
                    "high": float(hist['High'].max()),
                    "low": float(hist['Low'].min()),
                    "avg_volume": int(hist['Volume'].mean()),
                    "price_change": float(hist['Close'].iloc[-1] - hist['Close'].iloc[0]),
                    "price_change_percent": float(
                        (hist['Close'].iloc[-1] - hist['Close'].iloc[0]) / hist['Close'].iloc[0] * 100
                    )
                },
                "recent_data": hist.tail(10).to_dict(orient="index")
            }

            # Convert datetime keys to strings
            if "recent_data" in result:
                result["recent_data"] = {
                    k.strftime("%Y-%m-%d"): v for k, v in result["recent_data"].items()
                }

            return [TextContent(
                type="text",
                text=json.dumps(result, indent=2, default=str)
            )]

        elif name == "get_technical_indicators":
            symbol = ensure_idx_ticker(arguments["symbol"])
            period = arguments.get("period", "6mo")

            stock = yf.Ticker(symbol)
            df = stock.history(period=period)

            if df.empty or len(df) < 50:
                return [TextContent(type="text", text=f"Insufficient data for {symbol}")]

            # Calculate indicators
            # RSI
            rsi_indicator = RSIIndicator(close=df['Close'], window=14)
            df['RSI'] = rsi_indicator.rsi()

            # MACD
            macd_indicator = MACD(close=df['Close'])
            df['MACD'] = macd_indicator.macd()
            df['MACD_signal'] = macd_indicator.macd_signal()
            df['MACD_hist'] = macd_indicator.macd_diff()

            # Moving Averages
            sma_20 = SMAIndicator(close=df['Close'], window=20)
            sma_50 = SMAIndicator(close=df['Close'], window=50)
            ema_20 = EMAIndicator(close=df['Close'], window=20)
            df['SMA_20'] = sma_20.sma_indicator()
            df['SMA_50'] = sma_50.sma_indicator()
            df['EMA_20'] = ema_20.ema_indicator()

            # Bollinger Bands
            bb_indicator = BollingerBands(close=df['Close'], window=20, window_dev=2)
            df['BB_upper'] = bb_indicator.bollinger_hband()
            df['BB_middle'] = bb_indicator.bollinger_mavg()
            df['BB_lower'] = bb_indicator.bollinger_lband()

            # Get latest values
            latest = df.iloc[-1]

            # Generate signals
            signals = {
                "rsi_signal": "OVERSOLD" if latest['RSI'] < 30 else "OVERBOUGHT" if latest['RSI'] > 70 else "NEUTRAL",
                "macd_signal": "BULLISH" if latest['MACD'] > latest['MACD_signal'] else "BEARISH",
                "ma_signal": "BULLISH" if latest['Close'] > latest['SMA_50'] else "BEARISH",
                "bb_signal": "OVERSOLD" if latest['Close'] < latest['BB_lower'] else "OVERBOUGHT" if latest['Close'] > latest['BB_upper'] else "NEUTRAL"
            }

            result = {
                "symbol": symbol,
                "date": df.index[-1].strftime("%Y-%m-%d"),
                "current_price": float(latest['Close']),
                "indicators": {
                    "RSI_14": float(latest['RSI']),
                    "MACD": float(latest['MACD']),
                    "MACD_signal": float(latest['MACD_signal']),
                    "MACD_histogram": float(latest['MACD_hist']),
                    "SMA_20": float(latest['SMA_20']),
                    "SMA_50": float(latest['SMA_50']),
                    "EMA_20": float(latest['EMA_20']),
                    "BB_upper": float(latest['BB_upper']),
                    "BB_middle": float(latest['BB_middle']),
                    "BB_lower": float(latest['BB_lower'])
                },
                "signals": signals,
                "interpretation": {
                    "trend": "UPTREND" if latest['SMA_20'] > latest['SMA_50'] else "DOWNTREND",
                    "momentum": "STRONG" if abs(latest['RSI'] - 50) > 20 else "WEAK",
                    "volatility": "HIGH" if (latest['BB_upper'] - latest['BB_lower']) / latest['BB_middle'] > 0.1 else "NORMAL"
                }
            }

            return [TextContent(
                type="text",
                text=json.dumps(result, indent=2, default=str)
            )]

        elif name == "get_fundamentals":
            symbol = ensure_idx_ticker(arguments["symbol"])
            stock = yf.Ticker(symbol)
            info = stock.info

            result = {
                "symbol": symbol,
                "name": info.get("longName", "N/A"),
                "sector": info.get("sector", "N/A"),
                "industry": info.get("industry", "N/A"),
                "market_cap": info.get("marketCap", "N/A"),
                "enterprise_value": info.get("enterpriseValue", "N/A"),
                "valuation": {
                    "PE_ratio": info.get("trailingPE", "N/A"),
                    "forward_PE": info.get("forwardPE", "N/A"),
                    "PB_ratio": info.get("priceToBook", "N/A"),
                    "PS_ratio": info.get("priceToSalesTrailing12Months", "N/A"),
                    "PEG_ratio": info.get("pegRatio", "N/A")
                },
                "profitability": {
                    "profit_margin": info.get("profitMargins", "N/A"),
                    "operating_margin": info.get("operatingMargins", "N/A"),
                    "ROE": info.get("returnOnEquity", "N/A"),
                    "ROA": info.get("returnOnAssets", "N/A")
                },
                "dividends": {
                    "dividend_yield": info.get("dividendYield", "N/A"),
                    "dividend_rate": info.get("dividendRate", "N/A"),
                    "payout_ratio": info.get("payoutRatio", "N/A")
                },
                "growth": {
                    "revenue_growth": info.get("revenueGrowth", "N/A"),
                    "earnings_growth": info.get("earningsGrowth", "N/A")
                },
                "financial_health": {
                    "total_cash": info.get("totalCash", "N/A"),
                    "total_debt": info.get("totalDebt", "N/A"),
                    "debt_to_equity": info.get("debtToEquity", "N/A"),
                    "current_ratio": info.get("currentRatio", "N/A"),
                    "quick_ratio": info.get("quickRatio", "N/A")
                },
                "per_share": {
                    "EPS": info.get("trailingEps", "N/A"),
                    "book_value": info.get("bookValue", "N/A")
                }
            }

            return [TextContent(
                type="text",
                text=json.dumps(result, indent=2, default=str)
            )]

        elif name == "log_recommendation":
            symbol = ensure_idx_ticker(arguments["symbol"])
            rec = log_recommendation(
                symbol=symbol,
                action=arguments["action"],
                price=arguments["price"],
                reason=arguments["reason"],
                confidence=arguments["confidence"],
                metadata=arguments.get("metadata", {})
            )

            return [TextContent(
                type="text",
                text=f"✓ Recommendation logged: {rec['action']} {symbol} at {rec['price']}\n" +
                     f"Confidence: {rec['confidence']}\n" +
                     f"Logged to: {LOGS_DIR}/recommendations_{datetime.now().strftime('%Y%m')}.jsonl"
            )]

        elif name == "get_recommendation_history":
            symbol_filter = arguments.get("symbol")
            if symbol_filter:
                symbol_filter = ensure_idx_ticker(symbol_filter)
            days = arguments.get("days", 30)
            cutoff_date = datetime.now() - timedelta(days=days)

            # Read all recommendation logs from the current and previous month
            recommendations = []
            for log_file in sorted(LOGS_DIR.glob("recommendations_*.jsonl"), reverse=True):
                try:
                    with open(log_file) as f:
                        for line in f:
                            rec = json.loads(line)
                            rec_date = datetime.fromisoformat(rec["timestamp"])

                            if rec_date >= cutoff_date:
                                if symbol_filter is None or rec["symbol"] == symbol_filter:
                                    recommendations.append(rec)
                except Exception as e:
                    logger.error(f"Error reading {log_file}: {e}")

            # Sort by timestamp descending
            recommendations.sort(key=lambda x: x["timestamp"], reverse=True)

            result = {
                "total_recommendations": len(recommendations),
                "period_days": days,
                "symbol_filter": symbol_filter,
                "recommendations": recommendations[:50]  # Limit to 50 most recent
            }

            return [TextContent(
                type="text",
                text=json.dumps(result, indent=2, default=str)
            )]

        elif name == "get_market_movers":
            limit = arguments.get("limit", 10)

            # IDX30 stocks (major Indonesian stocks)
            idx_stocks = [
                "BBCA", "BBRI", "BMRI", "TLKM", "ASII", "UNVR", "INDF", "ICBP",
                "KLBF", "HMSP", "GGRM", "SMGR", "PTBA", "INTP", "UNTR", "ADRO",
                "PGAS", "ITMG", "ANTM", "TKIM", "BBTN", "BBNI", "BRIS", "AMMN",
                "CPIN", "EMTK", "EXCL", "INKP", "MNCN", "TOWR"
            ]

            movers = []
            for symbol in idx_stocks:
                try:
                    ticker = ensure_idx_ticker(symbol)
                    stock = yf.Ticker(ticker)
                    hist = stock.history(period="5d")

                    if len(hist) >= 2:
                        latest = hist.iloc[-1]
                        prev = hist.iloc[-2]
                        change_pct = (latest['Close'] - prev['Close']) / prev['Close'] * 100

                        movers.append({
                            "symbol": ticker,
                            "name": stock.info.get("longName", symbol),
                            "price": float(latest['Close']),
                            "change_percent": float(change_pct),
                            "volume": int(latest['Volume'])
                        })
                except Exception as e:
                    logger.error(f"Error fetching {symbol}: {e}")
                    continue

            # Sort by absolute change
            movers.sort(key=lambda x: abs(x["change_percent"]), reverse=True)

            gainers = [m for m in movers if m["change_percent"] > 0][:limit]
            losers = [m for m in movers if m["change_percent"] < 0][:limit]

            result = {
                "top_gainers": gainers,
                "top_losers": losers,
                "timestamp": datetime.now().isoformat()
            }

            return [TextContent(
                type="text",
                text=json.dumps(result, indent=2, default=str)
            )]

        else:
            return [TextContent(
                type="text",
                text=f"Unknown tool: {name}"
            )]

    except Exception as e:
        logger.error(f"Error in {name}: {str(e)}")
        return [TextContent(
            type="text",
            text=f"Error executing {name}: {str(e)}"
        )]


async def main():
    """Run the MCP server"""
    async with stdio_server() as (read_stream, write_stream):
        logger.info("Indonesian Stock Analysis MCP Server starting...")
        await app.run(
            read_stream,
            write_stream,
            app.create_initialization_options()
        )


if __name__ == "__main__":
    import asyncio
    asyncio.run(main())
