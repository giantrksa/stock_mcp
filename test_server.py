#!/usr/bin/env python3
"""Test script for the MCP server"""

import asyncio
import sys
from pathlib import Path

# Add src to path
sys.path.insert(0, str(Path(__file__).parent / "src"))

from mcp_server import ensure_idx_ticker, log_recommendation

def test_ticker_format():
    """Test ticker formatting"""
    print("Testing ticker format...")
    assert ensure_idx_ticker("BBCA") == "BBCA.JK"
    assert ensure_idx_ticker("bbca") == "BBCA.JK"
    assert ensure_idx_ticker("BBCA.JK") == "BBCA.JK"
    print("✓ Ticker format tests passed")

def test_logging():
    """Test recommendation logging"""
    print("\nTesting logging system...")
    rec = log_recommendation(
        symbol="BBCA.JK",
        action="BUY",
        price=9750.0,
        reason="Test recommendation",
        confidence="HIGH",
        metadata={"rsi": 35, "macd": "bullish"}
    )
    print(f"✓ Logged recommendation: {rec['action']} {rec['symbol']} at {rec['price']}")

def test_stock_data():
    """Test fetching stock data"""
    print("\nTesting stock data fetching...")
    try:
        import yfinance as yf
        stock = yf.Ticker("BBCA.JK")
        hist = stock.history(period="5d")
        if not hist.empty:
            print(f"✓ Successfully fetched data for BBCA.JK")
            print(f"  Latest price: {hist['Close'].iloc[-1]:.2f}")
        else:
            print("⚠ No data returned (market may be closed)")
    except Exception as e:
        print(f"✗ Error fetching stock data: {e}")

def test_technical_indicators():
    """Test technical indicator calculations"""
    print("\nTesting technical indicators...")
    try:
        import yfinance as yf
        from ta.momentum import RSIIndicator
        from ta.trend import MACD

        stock = yf.Ticker("BBCA.JK")
        df = stock.history(period="3mo")

        if len(df) >= 50:
            # Calculate RSI
            rsi = RSIIndicator(close=df['Close'], window=14)
            latest_rsi = rsi.rsi().iloc[-1]

            # Calculate MACD
            macd = MACD(close=df['Close'])
            latest_macd = macd.macd().iloc[-1]

            print(f"✓ Technical indicators calculated successfully")
            print(f"  RSI: {latest_rsi:.2f}")
            print(f"  MACD: {latest_macd:.2f}")
        else:
            print("⚠ Insufficient data for indicators")
    except Exception as e:
        print(f"✗ Error calculating indicators: {e}")

async def test_mcp_server():
    """Test that MCP server can be imported and initialized"""
    print("\nTesting MCP server initialization...")
    try:
        from mcp_server import app
        tools = await app._tool_manager._list_tools()
        print(f"✓ MCP server initialized with {len(tools)} tools:")
        for tool in tools:
            print(f"  - {tool.name}")
    except Exception as e:
        print(f"✗ Error initializing MCP server: {e}")
        import traceback
        traceback.print_exc()

if __name__ == "__main__":
    print("=" * 60)
    print("Indonesian Stock MCP Server - Test Suite")
    print("=" * 60)

    test_ticker_format()
    test_logging()
    test_stock_data()
    test_technical_indicators()

    # Run async test
    asyncio.run(test_mcp_server())

    print("\n" + "=" * 60)
    print("✓ All tests completed!")
    print("=" * 60)
    print("\nNext steps:")
    print("1. Add the MCP config to Claude Code settings")
    print("2. Restart Claude Code")
    print("3. Ask: 'What's the current price of BBCA?'")
    print()
