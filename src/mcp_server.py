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

# Cache directory for stock lists
CACHE_DIR = Path(__file__).parent.parent / "cache"
CACHE_DIR.mkdir(exist_ok=True)
STOCK_LIST_CACHE = CACHE_DIR / "idx_stocks.json"
CACHE_EXPIRY_HOURS = 24

# MCP Server instance
app = Server("idx-stock-analysis")


def ensure_idx_ticker(symbol: str) -> str:
    """Ensure ticker has .JK suffix for Indonesian stocks"""
    symbol = symbol.upper().strip()
    if not symbol.endswith(".JK"):
        symbol = f"{symbol}.JK"
    return symbol


# Stock index definitions
STOCK_INDICES = {
    "LQ45": [
        # LQ45 - 45 Most Liquid Stocks (Updated regularly by IDX)
        "BBCA", "BBRI", "BMRI", "BBNI", "BRIS",  # Banking
        "TLKM", "EXCL", "ISAT",  # Telco
        "ASII", "UNTR", "AUTO",  # Automotive
        "UNVR", "ICBP", "INDF", "MYOR",  # Consumer Goods
        "KLBF", "KAEF", "SIDO",  # Pharma
        "HMSP", "GGRM", "WIIM",  # Tobacco
        "SMGR", "INTP", "WSBP",  # Cement
        "PTBA", "ADRO", "ITMG", "HRUM",  # Coal
        "ANTM", "INCO", "TINS",  # Mining
        "PGAS", "MEDC",  # Oil & Gas
        "CPIN", "JPFA",  # Poultry
        "AMMN", "GOTO", "BUKA",  # Tech
        "BSDE", "PWON", "CTRA", "SMRA",  # Property
        "JSMR", "WIKA", "PTPP", "WSKT",  # Construction
        "TOWR", "TPIA", "TBIG",  # Infrastructure
        "ERAA", "ESSA"  # Energy
    ],
    "IDX30": [
        # IDX30 - 30 Blue Chip Stocks (Most Trusted)
        "BBCA", "BBRI", "BMRI", "BBNI", "BRIS",  # Banking
        "TLKM",  # Telco
        "ASII", "UNTR",  # Automotive
        "UNVR", "ICBP", "INDF",  # Consumer Goods
        "KLBF",  # Pharma
        "HMSP", "GGRM",  # Tobacco
        "SMGR", "INTP",  # Cement
        "PTBA", "ADRO", "ITMG",  # Coal
        "ANTM", "INCO",  # Mining
        "PGAS",  # Oil & Gas
        "CPIN",  # Poultry
        "AMMN",  # Tech
        "BSDE", "PWON",  # Property
        "JSMR", "WIKA",  # Construction
        "TOWR", "ERAA"  # Infrastructure & Energy
    ]
}


def get_all_idx_stocks(stock_index: Optional[str] = None) -> List[str]:
    """
    Fetch Indonesian stock symbols based on index filter.

    Args:
        stock_index: Filter by stock index ("LQ45", "IDX30", or None for both)

    Returns:
        List of stock symbols
    """
    # If specific index requested, return that index
    if stock_index and stock_index.upper() in STOCK_INDICES:
        stocks = STOCK_INDICES[stock_index.upper()]
        logger.info(f"Using {stock_index.upper()} index with {len(stocks)} stocks")
        return stocks

    # Default: Return combination of LQ45 and IDX30 (best indices)
    # Use set to avoid duplicates, then convert to sorted list
    combined_stocks = set(STOCK_INDICES["LQ45"] + STOCK_INDICES["IDX30"])
    stock_list = sorted(list(combined_stocks))
    logger.info(f"Using combined LQ45+IDX30 indices with {len(stock_list)} unique stocks")
    return stock_list


def calculate_fundamental_health(info: dict, hist: pd.DataFrame) -> dict:
    """
    Comprehensive fundamental analysis with health scoring based on accounting principles.
    Returns detailed financial health assessment with scores and interpretations.
    """
    health_score = 0
    max_score = 0
    issues = []
    strengths = []

    # === LIQUIDITY ANALYSIS ===
    liquidity_score = 0
    liquidity_max = 20

    current_ratio = info.get("currentRatio")
    quick_ratio = info.get("quickRatio")

    if current_ratio:
        if current_ratio >= 2.0:
            liquidity_score += 10
            strengths.append(f"Excellent liquidity: Current ratio {current_ratio:.2f}")
        elif current_ratio >= 1.5:
            liquidity_score += 7
            strengths.append(f"Good liquidity: Current ratio {current_ratio:.2f}")
        elif current_ratio >= 1.0:
            liquidity_score += 4
        else:
            issues.append(f"Poor liquidity: Current ratio {current_ratio:.2f} < 1.0 (cannot cover short-term debts)")

    if quick_ratio:
        if quick_ratio >= 1.0:
            liquidity_score += 10
            strengths.append(f"Strong quick ratio: {quick_ratio:.2f}")
        elif quick_ratio >= 0.8:
            liquidity_score += 6
        else:
            issues.append(f"Weak quick ratio: {quick_ratio:.2f} < 1.0 (may struggle with immediate obligations)")

    # === PROFITABILITY ANALYSIS ===
    profitability_score = 0
    profitability_max = 25

    profit_margin = info.get("profitMargins")
    roe = info.get("returnOnEquity")
    roa = info.get("returnOnAssets")
    operating_margin = info.get("operatingMargins")

    if profit_margin:
        if profit_margin > 0.15:
            profitability_score += 8
            strengths.append(f"High profit margin: {profit_margin*100:.1f}%")
        elif profit_margin > 0.10:
            profitability_score += 5
        elif profit_margin > 0.05:
            profitability_score += 3
        elif profit_margin <= 0:
            issues.append(f"Negative profit margin: {profit_margin*100:.1f}% (company is losing money)")

    if roe:
        if roe > 0.20:
            profitability_score += 8
            strengths.append(f"Excellent ROE: {roe*100:.1f}%")
        elif roe > 0.15:
            profitability_score += 6
        elif roe > 0.10:
            profitability_score += 4
        elif roe <= 0:
            issues.append(f"Negative ROE: {roe*100:.1f}% (destroying shareholder value)")

    if roa:
        if roa > 0.10:
            profitability_score += 5
            strengths.append(f"Strong ROA: {roa*100:.1f}%")
        elif roa > 0.05:
            profitability_score += 3
        elif roa <= 0:
            issues.append(f"Negative ROA: {roa*100:.1f}% (inefficient asset use)")

    if operating_margin and operating_margin > 0.15:
        profitability_score += 4
        strengths.append(f"Healthy operating margin: {operating_margin*100:.1f}%")

    # === LEVERAGE/SOLVENCY ANALYSIS ===
    leverage_score = 0
    leverage_max = 20

    debt_to_equity = info.get("debtToEquity")
    total_debt = info.get("totalDebt")
    total_cash = info.get("totalCash")

    if debt_to_equity is not None:
        if debt_to_equity < 0.5:
            leverage_score += 15
            strengths.append(f"Conservative debt level: D/E {debt_to_equity:.2f}")
        elif debt_to_equity < 1.0:
            leverage_score += 10
        elif debt_to_equity < 2.0:
            leverage_score += 5
        else:
            issues.append(f"High debt risk: D/E {debt_to_equity:.2f} (heavily leveraged)")

    # Cash vs Debt
    if total_cash and total_debt:
        debt_coverage = total_cash / total_debt if total_debt > 0 else float('inf')
        if debt_coverage >= 1.0:
            leverage_score += 5
            strengths.append(f"Cash covers all debt: {debt_coverage:.2f}x")
        elif debt_coverage < 0.2:
            issues.append(f"Low cash relative to debt: {debt_coverage:.2f}x coverage")

    # === VALUATION ANALYSIS ===
    valuation_score = 0
    valuation_max = 20

    pe_ratio = info.get("trailingPE")
    pb_ratio = info.get("priceToBook")
    peg_ratio = info.get("pegRatio")

    if pe_ratio:
        if 10 <= pe_ratio <= 20:
            valuation_score += 8
            strengths.append(f"Reasonable P/E: {pe_ratio:.2f}")
        elif 5 <= pe_ratio < 10 or 20 < pe_ratio <= 30:
            valuation_score += 5
        elif pe_ratio < 5:
            issues.append(f"Very low P/E: {pe_ratio:.2f} (potential value trap or distress)")
        elif pe_ratio > 40:
            issues.append(f"High P/E: {pe_ratio:.2f} (potentially overvalued)")

    if pb_ratio:
        if 1.0 <= pb_ratio <= 3.0:
            valuation_score += 6
        elif pb_ratio < 1.0:
            valuation_score += 8
            strengths.append(f"Trading below book value: P/B {pb_ratio:.2f}")
        elif pb_ratio > 5.0:
            issues.append(f"High P/B: {pb_ratio:.2f} (expensive relative to assets)")

    if peg_ratio and 0 < peg_ratio <= 1.5:
        valuation_score += 6
        strengths.append(f"Good PEG ratio: {peg_ratio:.2f} (growth at reasonable price)")

    # === GROWTH ANALYSIS ===
    growth_score = 0
    growth_max = 15

    revenue_growth = info.get("revenueGrowth")
    earnings_growth = info.get("earningsGrowth")

    if revenue_growth:
        if revenue_growth > 0.15:
            growth_score += 8
            strengths.append(f"Strong revenue growth: {revenue_growth*100:.1f}%")
        elif revenue_growth > 0.05:
            growth_score += 5
        elif revenue_growth < -0.05:
            issues.append(f"Revenue declining: {revenue_growth*100:.1f}%")

    if earnings_growth:
        if earnings_growth > 0.15:
            growth_score += 7
            strengths.append(f"Strong earnings growth: {earnings_growth*100:.1f}%")
        elif earnings_growth > 0.05:
            growth_score += 4
        elif earnings_growth < 0:
            issues.append(f"Earnings declining: {earnings_growth*100:.1f}%")

    # Calculate total score
    health_score = liquidity_score + profitability_score + leverage_score + valuation_score + growth_score
    max_score = liquidity_max + profitability_max + leverage_max + valuation_max + growth_max

    health_percentage = (health_score / max_score * 100) if max_score > 0 else 0

    # Overall health rating
    if health_percentage >= 80:
        health_rating = "EXCELLENT"
        recommendation = "Strong fundamentals. Suitable for long-term investment."
    elif health_percentage >= 65:
        health_rating = "GOOD"
        recommendation = "Solid fundamentals. Good investment candidate with manageable risks."
    elif health_percentage >= 50:
        health_rating = "FAIR"
        recommendation = "Moderate fundamentals. Requires careful monitoring."
    elif health_percentage >= 35:
        health_rating = "POOR"
        recommendation = "Weak fundamentals. High risk investment."
    else:
        health_rating = "CRITICAL"
        recommendation = "Critical financial issues. Avoid or extreme caution required."

    # Calculate Graham Number (intrinsic value estimate)
    graham_number = None
    eps = info.get("trailingEps")
    book_value = info.get("bookValue")
    if eps and book_value and eps > 0 and book_value > 0:
        graham_number = (22.5 * eps * book_value) ** 0.5

    # Altman Z-Score approximation (simplified for public companies)
    z_score = None
    z_score_interpretation = "N/A"
    try:
        market_cap = info.get("marketCap", 0)
        total_assets = info.get("totalAssets", 0)
        total_liabilities = info.get("totalLiabilities", 0)

        if total_assets and total_liabilities and market_cap:
            # Simplified Z-Score for emerging markets
            working_capital = (info.get("totalCurrentAssets", 0) - info.get("totalCurrentLiabilities", 0))
            retained_earnings = info.get("retainedEarnings", 0)
            ebit = info.get("ebit", 0)

            if total_assets > 0:
                x1 = working_capital / total_assets
                x2 = retained_earnings / total_assets if retained_earnings else 0
                x3 = ebit / total_assets if ebit else 0
                x4 = market_cap / total_liabilities if total_liabilities > 0 else 0

                # Simplified Altman Z-Score
                z_score = 1.2 * x1 + 1.4 * x2 + 3.3 * x3 + 0.6 * x4

                if z_score > 2.99:
                    z_score_interpretation = "Safe Zone (Low bankruptcy risk)"
                elif z_score > 1.81:
                    z_score_interpretation = "Grey Zone (Moderate risk)"
                else:
                    z_score_interpretation = "Distress Zone (High bankruptcy risk)"
    except:
        pass

    return {
        "health_score": round(health_percentage, 2),
        "health_rating": health_rating,
        "recommendation": recommendation,
        "score_breakdown": {
            "liquidity": {
                "score": liquidity_score,
                "max_score": liquidity_max,
                "percentage": round(liquidity_score / liquidity_max * 100, 1) if liquidity_max > 0 else 0
            },
            "profitability": {
                "score": profitability_score,
                "max_score": profitability_max,
                "percentage": round(profitability_score / profitability_max * 100, 1) if profitability_max > 0 else 0
            },
            "leverage": {
                "score": leverage_score,
                "max_score": leverage_max,
                "percentage": round(leverage_score / leverage_max * 100, 1) if leverage_max > 0 else 0
            },
            "valuation": {
                "score": valuation_score,
                "max_score": valuation_max,
                "percentage": round(valuation_score / valuation_max * 100, 1) if valuation_max > 0 else 0
            },
            "growth": {
                "score": growth_score,
                "max_score": growth_max,
                "percentage": round(growth_score / growth_max * 100, 1) if growth_max > 0 else 0
            }
        },
        "strengths": strengths,
        "issues": issues,
        "advanced_metrics": {
            "graham_number": round(graham_number, 2) if graham_number else None,
            "altman_z_score": round(z_score, 2) if z_score else None,
            "z_score_interpretation": z_score_interpretation
        }
    }


def calculate_technical_score(hist: pd.DataFrame, period: str = "1mo") -> dict:
    """
    Calculate technical analysis score based on momentum, trend, and volume.
    Returns score 0-100 with detailed breakdown.
    """
    if hist.empty or len(hist) < 20:
        return {"score": 0, "rating": "INSUFFICIENT_DATA", "signals": {}}

    try:
        score = 0
        max_score = 100
        signals = {}

        # Calculate technical indicators
        from ta.momentum import RSIIndicator
        from ta.trend import MACD, SMAIndicator, EMAIndicator

        df = hist.copy()

        # RSI (20 points)
        rsi_indicator = RSIIndicator(close=df['Close'], window=14)
        df['RSI'] = rsi_indicator.rsi()
        latest_rsi = df['RSI'].iloc[-1]

        if 40 <= latest_rsi <= 60:
            score += 20  # Perfect neutral zone
            signals['rsi'] = "OPTIMAL"
        elif 30 <= latest_rsi < 40 or 60 < latest_rsi <= 70:
            score += 15  # Good zone
            signals['rsi'] = "GOOD"
        elif latest_rsi < 30:
            score += 10  # Oversold - potential bounce
            signals['rsi'] = "OVERSOLD"
        elif latest_rsi > 70:
            score += 5  # Overbought - risky
            signals['rsi'] = "OVERBOUGHT"

        # MACD (20 points)
        macd = MACD(close=df['Close'])
        df['MACD'] = macd.macd()
        df['MACD_signal'] = macd.macd_signal()

        latest_macd = df['MACD'].iloc[-1]
        latest_signal = df['MACD_signal'].iloc[-1]

        if latest_macd > latest_signal:
            # Check if it's a recent crossover (more points)
            if len(df) >= 5:
                prev_macd = df['MACD'].iloc[-5]
                prev_signal = df['MACD_signal'].iloc[-5]
                if prev_macd <= prev_signal:
                    score += 20  # Recent bullish crossover
                    signals['macd'] = "FRESH_BULLISH_CROSS"
                else:
                    score += 15  # Continuing bullish
                    signals['macd'] = "BULLISH"
            else:
                score += 15
                signals['macd'] = "BULLISH"
        else:
            signals['macd'] = "BEARISH"

        # Moving Average Trend (25 points)
        sma_20 = SMAIndicator(close=df['Close'], window=20)
        sma_50 = SMAIndicator(close=df['Close'], window=50) if len(df) >= 50 else None
        ema_20 = EMAIndicator(close=df['Close'], window=20)

        df['SMA_20'] = sma_20.sma_indicator()
        if sma_50:
            df['SMA_50'] = sma_50.sma_indicator()
        df['EMA_20'] = ema_20.ema_indicator()

        current_price = df['Close'].iloc[-1]

        # Price vs MAs
        ma_score = 0
        if current_price > df['SMA_20'].iloc[-1]:
            ma_score += 8
        if current_price > df['EMA_20'].iloc[-1]:
            ma_score += 7
        if sma_50 and current_price > df['SMA_50'].iloc[-1]:
            ma_score += 10
        elif not sma_50:
            ma_score += 5  # Partial credit if no SMA50

        score += ma_score

        if ma_score >= 20:
            signals['trend'] = "STRONG_UPTREND"
        elif ma_score >= 12:
            signals['trend'] = "UPTREND"
        elif ma_score >= 5:
            signals['trend'] = "NEUTRAL"
        else:
            signals['trend'] = "DOWNTREND"

        # Volume Analysis (20 points)
        avg_volume = df['Volume'].mean()
        recent_volume = df['Volume'].tail(5).mean()
        latest_volume = df['Volume'].iloc[-1]

        volume_ratio = recent_volume / avg_volume if avg_volume > 0 else 1
        latest_volume_ratio = latest_volume / avg_volume if avg_volume > 0 else 1

        if latest_volume_ratio > 2.0:
            score += 20  # Massive volume spike
            signals['volume'] = "BREAKOUT_VOLUME"
        elif latest_volume_ratio > 1.5:
            score += 15  # High volume
            signals['volume'] = "HIGH_VOLUME"
        elif volume_ratio > 1.2:
            score += 10  # Above average
            signals['volume'] = "ABOVE_AVERAGE"
        elif volume_ratio > 0.8:
            score += 5  # Normal
            signals['volume'] = "NORMAL"
        else:
            signals['volume'] = "LOW_VOLUME"

        # Momentum (15 points) - Price change analysis
        if len(df) >= 5:
            week_ago_price = df['Close'].iloc[-5]
            week_change = (current_price - week_ago_price) / week_ago_price

            if week_change > 0.10:
                score += 15  # Strong momentum
                signals['momentum'] = "VERY_STRONG"
            elif week_change > 0.05:
                score += 12  # Good momentum
                signals['momentum'] = "STRONG"
            elif week_change > 0:
                score += 8  # Positive
                signals['momentum'] = "POSITIVE"
            elif week_change > -0.05:
                score += 4  # Slightly negative
                signals['momentum'] = "NEUTRAL"
            else:
                signals['momentum'] = "NEGATIVE"

        # Rating
        if score >= 80:
            rating = "EXCELLENT"
        elif score >= 65:
            rating = "GOOD"
        elif score >= 50:
            rating = "FAIR"
        elif score >= 35:
            rating = "POOR"
        else:
            rating = "WEAK"

        return {
            "score": round(score, 2),
            "rating": rating,
            "signals": signals,
            "details": {
                "rsi": round(latest_rsi, 2),
                "macd_bullish": latest_macd > latest_signal,
                "price": round(current_price, 2),
                "volume_ratio": round(latest_volume_ratio, 2)
            }
        }
    except Exception as e:
        logger.error(f"Error calculating technical score: {e}")
        return {"score": 0, "rating": "ERROR", "signals": {}}


def screen_stocks(
    stock_list: List[str],
    min_fundamental_score: float = 50,
    min_technical_score: float = 50,
    min_combined_score: float = 60,
    timeframe: str = "1week",
    limit: int = 10
) -> List[dict]:
    """
    Screen stocks based on fundamental and technical criteria.
    Returns top N stocks ranked by combined score.

    Args:
        stock_list: List of stock symbols to screen
        min_fundamental_score: Minimum fundamental health score (0-100)
        min_technical_score: Minimum technical score (0-100)
        min_combined_score: Minimum combined score (0-100)
        timeframe: Trading timeframe (1week, 1month, 3month)
        limit: Maximum number of stocks to return
    """
    results = []

    # Determine technical analysis period based on timeframe
    period_map = {
        "1week": "1mo",
        "1month": "3mo",
        "3month": "6mo"
    }
    tech_period = period_map.get(timeframe, "1mo")

    logger.info(f"Screening {len(stock_list)} stocks with min F:{min_fundamental_score} T:{min_technical_score} C:{min_combined_score}")

    for symbol in stock_list:
        try:
            ticker = ensure_idx_ticker(symbol)
            stock = yf.Ticker(ticker)

            # Get data
            info = stock.info
            hist = stock.history(period=tech_period)

            if hist.empty or len(hist) < 20:
                continue

            # Get current price and basic info
            current_price = float(hist.iloc[-1]['Close'])
            volume = int(hist.iloc[-1]['Volume'])

            # Skip penny stocks and low liquidity
            if current_price < 50 or volume < 10000:
                continue

            # Calculate scores
            fundamental = calculate_fundamental_health(info, hist)
            technical = calculate_technical_score(hist, tech_period)

            fund_score = fundamental['health_score']
            tech_score = technical['score']

            # Combined score (weighted: 60% fundamental, 40% technical for value investing)
            # For shorter timeframes, increase technical weight
            if timeframe == "1week":
                combined_score = (fund_score * 0.4) + (tech_score * 0.6)
            elif timeframe == "1month":
                combined_score = (fund_score * 0.5) + (tech_score * 0.5)
            else:
                combined_score = (fund_score * 0.6) + (tech_score * 0.4)

            # Apply filters
            if fund_score < min_fundamental_score:
                continue
            if tech_score < min_technical_score:
                continue
            if combined_score < min_combined_score:
                continue

            # Build result
            result = {
                "symbol": ticker,
                "name": info.get("longName", symbol),
                "price": current_price,
                "sector": info.get("sector", "N/A"),
                "scores": {
                    "fundamental": round(fund_score, 2),
                    "technical": round(tech_score, 2),
                    "combined": round(combined_score, 2)
                },
                "fundamental_rating": fundamental['health_rating'],
                "technical_rating": technical['rating'],
                "technical_signals": technical['signals'],
                "key_metrics": {
                    "pe_ratio": info.get("trailingPE"),
                    "roe": info.get("returnOnEquity"),
                    "dividend_yield": info.get("dividendYield"),
                    "rsi": technical['details'].get('rsi'),
                    "volume_ratio": technical['details'].get('volume_ratio')
                },
                "strengths": fundamental['strengths'][:3],  # Top 3
                "issues": fundamental['issues'][:2] if fundamental['issues'] else []
            }

            results.append(result)

        except Exception as e:
            logger.debug(f"Error screening {symbol}: {e}")
            continue

    # Sort by combined score
    results.sort(key=lambda x: x['scores']['combined'], reverse=True)

    logger.info(f"Screening complete: {len(results)} stocks passed filters, returning top {limit}")

    return results[:limit]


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
            name="get_fundamental_analysis",
            description="Get comprehensive fundamental analysis with health scoring based on "
                       "accounting principles. Includes liquidity, profitability, leverage, "
                       "valuation, and growth analysis with detailed interpretations, "
                       "Graham Number, and Altman Z-Score for bankruptcy risk assessment.",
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
                       "Analyzes stocks from major Indonesian indices (LQ45, IDX30).",
            inputSchema={
                "type": "object",
                "properties": {
                    "stock_index": {
                        "type": "string",
                        "enum": ["LQ45", "IDX30", "BOTH"],
                        "description": "Stock index to analyze (default: BOTH)",
                        "default": "BOTH"
                    },
                    "limit": {
                        "type": "integer",
                        "description": "Number of stocks to return",
                        "default": 10
                    }
                },
                "required": []
            }
        ),
        Tool(
            name="get_top_recommendations",
            description="Comprehensive stock screening with combined fundamental and technical analysis. "
                       "Analyzes stocks from major Indonesian indices (LQ45, IDX30) and returns top "
                       "recommendations based on multi-factor scoring. Use this for finding the best "
                       "investment opportunities with customizable criteria and timeframes.",
            inputSchema={
                "type": "object",
                "properties": {
                    "stock_index": {
                        "type": "string",
                        "enum": ["LQ45", "IDX30", "BOTH"],
                        "description": "Stock index to analyze (LQ45=liquid stocks, IDX30=blue chips, BOTH=combined)",
                        "default": "BOTH"
                    },
                    "timeframe": {
                        "type": "string",
                        "enum": ["1week", "1month", "3month"],
                        "description": "Investment timeframe (affects technical weight)",
                        "default": "1week"
                    },
                    "min_fundamental_score": {
                        "type": "number",
                        "description": "Minimum fundamental health score (0-100)",
                        "default": 50
                    },
                    "min_technical_score": {
                        "type": "number",
                        "description": "Minimum technical score (0-100)",
                        "default": 50
                    },
                    "min_combined_score": {
                        "type": "number",
                        "description": "Minimum combined score (0-100)",
                        "default": 60
                    },
                    "limit": {
                        "type": "integer",
                        "description": "Number of top stocks to return",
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

        elif name == "get_fundamental_analysis":
            symbol = ensure_idx_ticker(arguments["symbol"])
            stock = yf.Ticker(symbol)
            info = stock.info
            hist = stock.history(period="1mo")

            if hist.empty:
                return [TextContent(type="text", text=f"No data available for {symbol}")]

            # Get current price
            current_price = float(hist.iloc[-1]['Close'])

            # Calculate comprehensive health analysis
            health_analysis = calculate_fundamental_health(info, hist)

            # Build comprehensive result
            result = {
                "symbol": symbol,
                "name": info.get("longName", "N/A"),
                "current_price": current_price,
                "sector": info.get("sector", "N/A"),
                "industry": info.get("industry", "N/A"),
                "analysis_date": datetime.now().strftime("%Y-%m-%d"),

                # Overall Health Assessment
                "health_assessment": {
                    "overall_score": health_analysis["health_score"],
                    "rating": health_analysis["health_rating"],
                    "recommendation": health_analysis["recommendation"]
                },

                # Detailed Score Breakdown
                "detailed_scores": health_analysis["score_breakdown"],

                # Key Financial Ratios with Context
                "financial_ratios": {
                    "liquidity": {
                        "current_ratio": info.get("currentRatio"),
                        "quick_ratio": info.get("quickRatio"),
                        "interpretation": "Measures ability to pay short-term obligations"
                    },
                    "profitability": {
                        "profit_margin": info.get("profitMargins"),
                        "operating_margin": info.get("operatingMargins"),
                        "ROE": info.get("returnOnEquity"),
                        "ROA": info.get("returnOnAssets"),
                        "interpretation": "Measures how efficiently company generates profits"
                    },
                    "leverage": {
                        "debt_to_equity": info.get("debtToEquity"),
                        "debt_coverage_ratio": (info.get("totalCash", 0) / info.get("totalDebt", 1)) if info.get("totalDebt") else None,
                        "interpretation": "Measures financial risk from debt"
                    },
                    "valuation": {
                        "PE_ratio": info.get("trailingPE"),
                        "PB_ratio": info.get("priceToBook"),
                        "PEG_ratio": info.get("pegRatio"),
                        "interpretation": "Measures if stock is fairly valued"
                    },
                    "efficiency": {
                        "asset_turnover": info.get("assetTurnover"),
                        "inventory_turnover": info.get("inventoryTurnover"),
                        "interpretation": "Measures how efficiently company uses assets"
                    }
                },

                # Strengths and Weaknesses
                "strengths": health_analysis["strengths"],
                "issues": health_analysis["issues"],

                # Advanced Valuation Metrics
                "advanced_metrics": {
                    "graham_number": health_analysis["advanced_metrics"]["graham_number"],
                    "graham_interpretation": f"Intrinsic value estimate: {health_analysis['advanced_metrics']['graham_number']:.2f} vs current {current_price:.2f}" if health_analysis["advanced_metrics"]["graham_number"] else "N/A",
                    "altman_z_score": health_analysis["advanced_metrics"]["altman_z_score"],
                    "z_score_interpretation": health_analysis["advanced_metrics"]["z_score_interpretation"],
                    "margin_of_safety": round(((health_analysis["advanced_metrics"]["graham_number"] - current_price) / health_analysis["advanced_metrics"]["graham_number"] * 100), 2) if health_analysis["advanced_metrics"]["graham_number"] and health_analysis["advanced_metrics"]["graham_number"] > 0 else None
                },

                # Investment Signals
                "investment_signals": {
                    "value_signal": "UNDERVALUED" if health_analysis["advanced_metrics"]["graham_number"] and current_price < health_analysis["advanced_metrics"]["graham_number"] else "OVERVALUED" if health_analysis["advanced_metrics"]["graham_number"] else "N/A",
                    "quality_signal": health_analysis["health_rating"],
                    "risk_signal": health_analysis["advanced_metrics"]["z_score_interpretation"]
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
            stock_index = arguments.get("stock_index", "BOTH")

            # Get stocks based on index filter
            if stock_index.upper() == "BOTH":
                idx_stocks = get_all_idx_stocks(None)
            else:
                idx_stocks = get_all_idx_stocks(stock_index)

            logger.info(f"Fetching market movers from {stock_index} index...")
            logger.info(f"Analyzing {len(idx_stocks)} stocks for market movers...")

            movers = []
            processed = 0
            errors = 0

            for symbol in idx_stocks:
                try:
                    ticker = ensure_idx_ticker(symbol)
                    stock = yf.Ticker(ticker)
                    hist = stock.history(period="5d")

                    if len(hist) >= 2:
                        latest = hist.iloc[-1]
                        prev = hist.iloc[-2]
                        change_pct = (latest['Close'] - prev['Close']) / prev['Close'] * 100

                        # Only include stocks with meaningful volume (>10,000 shares traded)
                        if latest['Volume'] > 10000:
                            movers.append({
                                "symbol": ticker,
                                "name": stock.info.get("longName", symbol),
                                "price": float(latest['Close']),
                                "change_percent": float(change_pct),
                                "volume": int(latest['Volume'])
                            })
                            processed += 1
                except Exception as e:
                    errors += 1
                    # Only log first 10 errors to avoid spam
                    if errors <= 10:
                        logger.debug(f"Error fetching {symbol}: {e}")
                    continue

            logger.info(f"Successfully processed {processed} stocks ({errors} errors)")

            # Sort by absolute change
            movers.sort(key=lambda x: abs(x["change_percent"]), reverse=True)

            gainers = [m for m in movers if m["change_percent"] > 0][:limit]
            losers = [m for m in movers if m["change_percent"] < 0][:limit]

            result = {
                "stock_index": stock_index,
                "top_gainers": gainers,
                "top_losers": losers,
                "total_stocks_analyzed": len(idx_stocks),
                "stocks_with_data": processed,
                "timestamp": datetime.now().isoformat()
            }

            return [TextContent(
                type="text",
                text=json.dumps(result, indent=2, default=str)
            )]

        elif name == "get_top_recommendations":
            stock_index = arguments.get("stock_index", "BOTH")
            timeframe = arguments.get("timeframe", "1week")
            min_fundamental = arguments.get("min_fundamental_score", 50)
            min_technical = arguments.get("min_technical_score", 50)
            min_combined = arguments.get("min_combined_score", 60)
            limit = arguments.get("limit", 10)

            logger.info(f"Starting comprehensive stock screening for {timeframe} timeframe...")

            # Get stocks based on index filter
            if stock_index.upper() == "BOTH":
                idx_stocks = get_all_idx_stocks(None)
            else:
                idx_stocks = get_all_idx_stocks(stock_index)

            logger.info(f"Screening {len(idx_stocks)} stocks from {stock_index} index...")

            # Screen stocks
            top_stocks = screen_stocks(
                stock_list=idx_stocks,
                min_fundamental_score=min_fundamental,
                min_technical_score=min_technical,
                min_combined_score=min_combined,
                timeframe=timeframe,
                limit=limit
            )

            result = {
                "screening_criteria": {
                    "stock_index": stock_index,
                    "timeframe": timeframe,
                    "min_fundamental_score": min_fundamental,
                    "min_technical_score": min_technical,
                    "min_combined_score": min_combined,
                    "weight_fundamental": 0.4 if timeframe == "1week" else 0.5 if timeframe == "1month" else 0.6,
                    "weight_technical": 0.6 if timeframe == "1week" else 0.5 if timeframe == "1month" else 0.4
                },
                "total_stocks_screened": len(idx_stocks),
                "stocks_passed_filters": len(top_stocks),
                "top_recommendations": top_stocks,
                "timestamp": datetime.now().isoformat(),
                "analysis_summary": {
                    "method": "Combined fundamental (health scoring) and technical (momentum/trend/volume) analysis",
                    "fundamental_factors": "Liquidity, Profitability, Leverage, Valuation, Growth",
                    "technical_factors": "RSI, MACD, Moving Averages, Volume, Momentum",
                    "index_info": f"Analyzed {stock_index} stocks (LQ45=liquid, IDX30=blue chips)"
                }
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
