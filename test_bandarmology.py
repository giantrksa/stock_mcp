#!/usr/bin/env python3
"""
Test script for bandarmology analysis on Indonesian stocks
"""

import sys
from pathlib import Path

# Add src to path
sys.path.insert(0, str(Path(__file__).parent / "src"))

import yfinance as yf
from mcp_server import calculate_bandarmology, ensure_idx_ticker
import json


def test_bandarmology(symbol: str, period: str = "6mo"):
    """Test bandarmology analysis for a given stock"""
    print(f"\n{'='*60}")
    print(f"Testing Bandarmology Analysis for {symbol}")
    print(f"{'='*60}\n")

    try:
        # Get stock data
        ticker = ensure_idx_ticker(symbol)
        print(f"Fetching data for {ticker}...")
        stock = yf.Ticker(ticker)
        hist = stock.history(period=period)

        if hist.empty:
            print(f"❌ No data available for {ticker}")
            return False

        print(f"✓ Retrieved {len(hist)} days of data\n")

        # Run bandarmology analysis
        print("Running bandarmology analysis...")
        result = calculate_bandarmology(hist)

        # Display results
        print(f"\n{'─'*60}")
        print("BANDARMOLOGY ANALYSIS RESULTS")
        print(f"{'─'*60}\n")

        print(f"Score:        {result['score']}/100")
        print(f"Phase:        {result['phase']}")
        print(f"Setup:        {result['setup']['type']}")
        print(f"\nGuidance:     {result['setup']['guidance']}\n")

        print(f"{'─'*30}")
        print("SIGNALS")
        print(f"{'─'*30}")

        # Flow signals
        flow = result['signals'].get('flow', {})
        print(f"\nFlow Indicators:")
        print(f"  OBV Slope:  {flow.get('obv_slope', 'N/A')}")
        print(f"  ADL Slope:  {flow.get('adl_slope', 'N/A')}")
        print(f"  VPT Slope:  {flow.get('vpt_slope', 'N/A')}")

        # Volume signals
        volume = result['signals'].get('volume', {})
        print(f"\nVolume:")
        print(f"  Latest Ratio:  {volume.get('latest_vol_ratio', 'N/A')}x")
        print(f"  Recent Ratio:  {volume.get('recent_vol_ratio', 'N/A')}x")

        # MFI signals
        mfi = result['signals'].get('mfi', {})
        print(f"\nMoney Flow Index:")
        print(f"  Value:  {mfi.get('value', 'N/A')}")
        print(f"  Trend:  {mfi.get('trend', 'N/A')}")
        print(f"  State:  {mfi.get('state', 'N/A')}")

        # Structure signals
        structure = result['signals'].get('structure', {})
        print(f"\nStructure:")
        print(f"  Above EMA20:    {structure.get('above_ema20', 'N/A')}")
        print(f"  Above SMA50:    {structure.get('above_sma50', 'N/A')}")
        print(f"  Compression:    {structure.get('compression', 'N/A')}")
        print(f"  Absorption:     {structure.get('absorption', 'N/A')}")

        # Trigger signals
        trigger = result['signals'].get('trigger', {})
        print(f"\nTrigger:")
        print(f"  Breakout Now:   {trigger.get('breakout_now', 'N/A')}")

        # Levels
        levels = result.get('levels', {})
        print(f"\n{'─'*30}")
        print("PRICE LEVELS")
        print(f"{'─'*30}")
        print(f"Current Price:   {levels.get('price', 'N/A')}")
        print(f"Breakout Level:  {levels.get('breakout', 'N/A')}")
        print(f"Support EMA20:   {levels.get('support_ema20', 'N/A')}")
        print(f"Recent Low (20): {levels.get('recent_low_20', 'N/A')}")

        # Risk metrics
        risk = result.get('risk', {})
        print(f"\n{'─'*30}")
        print("RISK METRICS")
        print(f"{'─'*30}")
        print(f"ATR:              {risk.get('atr', 'N/A')}")
        print(f"ATR %:            {risk.get('atr_pct', 'N/A')}%")
        print(f"Suggested Stop:   {risk.get('suggested_stop_atr', 'N/A')} ATR")
        print(f"Suggested TP:     {risk.get('suggested_tp_atr', 'N/A')} ATR")

        print(f"\n{'='*60}\n")

        # Detailed JSON output
        print("Full JSON Output:")
        print(json.dumps(result, indent=2))

        return True

    except Exception as e:
        print(f"\n❌ Error testing {symbol}: {e}")
        import traceback
        traceback.print_exc()
        return False


if __name__ == "__main__":
    # Test with multiple Indonesian stocks
    test_stocks = [
        "BBCA",  # Bank Central Asia (Banking - Large Cap)
        "ADRO",  # Adaro Energy (Coal - Commodity)
        "TLKM",  # Telkom Indonesia (Telco - Large Cap)
        "GOTO",  # GoTo (Tech - Growth)
    ]

    print("\n" + "="*60)
    print("BANDARMOLOGY TEST SUITE FOR INDONESIAN STOCKS")
    print("="*60)

    results = {}
    for symbol in test_stocks:
        success = test_bandarmology(symbol)
        results[symbol] = "✓ PASS" if success else "✗ FAIL"

    # Summary
    print("\n" + "="*60)
    print("TEST SUMMARY")
    print("="*60)
    for symbol, result in results.items():
        print(f"{symbol:10} {result}")
    print("="*60 + "\n")
