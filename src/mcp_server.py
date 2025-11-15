#!/usr/bin/env python3
"""
Indonesian Stock Analysis MCP Server - IMPROVED VERSION

Provides tools for analyzing Indonesian stocks (IDX) through Model Context Protocol.
Features comprehensive market segmentation (3 layers) and commodity classification.

NEW FEATURES:
- First Layer: Trading Board Classification (Main/Development/Acceleration)
- Second Layer: Market Cap Tiers (Mega/Large/Mid/Small/Micro)
- Third Layer: Detailed Sector Classification (GICS-like structure)
- Commodity Exposure Classification (Coal, Nickel, Palm Oil, Oil & Gas, etc.)
- Enhanced filtering and screening by segments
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

# --- Bandarmology / volume-flow & risk
from ta.volume import (
    OnBalanceVolumeIndicator,
    AccDistIndexIndicator,
    MFIIndicator,
    VolumePriceTrendIndicator
)
from ta.volatility import AverageTrueRange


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
app = Server("idx-stock-analysis-v2")


def ensure_idx_ticker(symbol: str) -> str:
    """Ensure ticker has .JK suffix for Indonesian stocks"""
    symbol = symbol.upper().strip()
    if not symbol.endswith(".JK"):
        symbol = f"{symbol}.JK"
    return symbol

# ============================================================================
# BANDARMOLOGY (Smart-Money) LOGIC
# ============================================================================
def _slope(series: pd.Series, lookback: int = 10) -> float:
    """Simple slope (last - first) / abs(first) over a window; robust to const."""
    if len(series) < lookback:
        return 0.0
    a, b = float(series.iloc[-lookback]), float(series.iloc[-1])
    denom = abs(a) if abs(a) > 1e-9 else 1.0
    return (b - a) / denom

def calculate_bandarmology(hist: pd.DataFrame) -> dict:
    """
    Bandarmology-style proxy using public Yahoo Finance OHLCV:
    - OBV / ADL / VPT trend (smart-money flow)
    - Volume spike vs 20d average
    - Money Flow Index regime/trend
    - Price compression & absorption bars
    - Breakout readiness + risk (ATR)
    Returns a 0-100 score, detected phase (Wyckoff-like), and actionable levels.
    """
    if hist.empty or len(hist) < 40:
        return {"score": 0, "phase": "INSUFFICIENT_DATA", "signals": {}, "levels": {}, "setup": {"type": "WAIT", "guidance": "Insufficient data for analysis"}, "risk": {"atr": 0, "atr_pct": 0, "suggested_stop_atr": 1.5, "suggested_tp_atr": 3.0}}

    df = hist.copy()

    # Validate data quality
    if df["Volume"].sum() == 0 or df["Close"].isna().all():
        return {"score": 0, "phase": "INVALID_DATA", "signals": {}, "levels": {}, "setup": {"type": "WAIT", "guidance": "Invalid or missing price/volume data"}, "risk": {"atr": 0, "atr_pct": 0, "suggested_stop_atr": 1.5, "suggested_tp_atr": 3.0}}

    # Indicators with error handling
    try:
        obv = OnBalanceVolumeIndicator(close=df["Close"], volume=df["Volume"]).on_balance_volume()
        adl = AccDistIndexIndicator(high=df["High"], low=df["Low"], close=df["Close"], volume=df["Volume"]).acc_dist_index()
        vpt = VolumePriceTrendIndicator(close=df["Close"], volume=df["Volume"]).volume_price_trend()
        mfi = MFIIndicator(high=df["High"], low=df["Low"], close=df["Close"], volume=df["Volume"], window=14).money_flow_index()
        atr14 = AverageTrueRange(high=df["High"], low=df["Low"], close=df["Close"], window=14).average_true_range()
    except Exception as e:
        logger.error(f"Error calculating bandarmology indicators: {e}")
        return {"score": 0, "phase": "CALCULATION_ERROR", "signals": {}, "levels": {}, "setup": {"type": "WAIT", "guidance": f"Error calculating indicators: {str(e)}"}, "risk": {"atr": 0, "atr_pct": 0, "suggested_stop_atr": 1.5, "suggested_tp_atr": 3.0}}

    # Moving averages for trend context
    ema20 = EMAIndicator(close=df["Close"], window=20).ema_indicator()
    sma50 = SMAIndicator(close=df["Close"], window=50).sma_indicator() if len(df) >= 50 else None

    # Volume stats with safeguards against division by zero
    vol_avg20 = df["Volume"].rolling(20).mean()
    # Add epsilon to avoid division by zero
    vol_avg20_safe = vol_avg20.replace(0, 1e-6)
    vol_ratio = df["Volume"] / vol_avg20_safe
    latest_vol_ratio = float(vol_ratio.iloc[-1]) if not pd.isna(vol_ratio.iloc[-1]) and vol_avg20.iloc[-1] > 0 else 1.0
    recent_vol_ratio = float(vol_ratio.tail(5).mean()) if not pd.isna(vol_ratio.tail(5).mean()) and vol_avg20.iloc[-1] > 0 else 1.0

    # OBV/ADL/VPT slopes (last 10 sessions)
    obv_slope = _slope(obv, 10)
    adl_slope = _slope(adl, 10)
    vpt_slope = _slope(vpt, 10)

    # MFI regime & trend
    latest_mfi = float(mfi.iloc[-1]) if not pd.isna(mfi.iloc[-1]) else 50.0
    mfi_slope = _slope(mfi.bfill().fillna(50), 10)

    # Price/volatility context with robust handling
    close = float(df["Close"].iloc[-1])
    high_20 = float(df["High"].rolling(20).max().iloc[-1])
    low_20  = float(df["Low"].rolling(20).min().iloc[-1])
    ema20_now = float(ema20.iloc[-1]) if not pd.isna(ema20.iloc[-1]) else close
    sma50_now = float(sma50.iloc[-1]) if sma50 is not None and not pd.isna(sma50.iloc[-1]) else None

    # ATR calculation with fallback
    if not pd.isna(atr14.iloc[-1]) and atr14.iloc[-1] > 0:
        atr_now = float(atr14.iloc[-1])
    else:
        # Fallback: use recent range average
        recent_range = (df["High"] - df["Low"]).tail(14)
        atr_now = float(recent_range.mean()) if recent_range.mean() > 0 else close * 0.02  # 2% of price as last resort

    # Compression (range << ATR) & absorption (small body with big volume)
    rng = df["High"] - df["Low"]
    body = (df["Close"] - df["Open"]).abs()
    # Prevent division by zero in body ratio calculation
    rng_safe = rng.replace(0, 1e-6)
    body_ratio = (body / rng_safe).fillna(0)

    # Absorption: small body relative to range + high volume
    latest_body_ratio = float(body_ratio.iloc[-1]) if not pd.isna(body_ratio.iloc[-1]) else 0.5
    is_absorption = (latest_body_ratio <= 0.3) and (latest_vol_ratio >= 1.5)

    # ATR as percentage of price
    atr_pct = atr_now / close if close > 0 else 0.0
    last_range = float(rng.iloc[-1]) if not pd.isna(rng.iloc[-1]) else 0.0

    # Compression: narrow range compared to ATR
    is_compression = (last_range <= 0.6 * atr_now) if atr_now > 0 else False

    # Breakout readiness
    is_breakout_now = (close > high_20) and (latest_vol_ratio >= 1.5)
    is_above_ema20 = close > ema20_now
    is_above_sma50 = (sma50_now is None) or (close > sma50_now)

    # Score components (weights sum to 100)
    score = 0
    signals = {}

    # 1) Flow (35): OBV/ADL/VPT slopes
    flow_sub = 0
    for s in (obv_slope, adl_slope, vpt_slope):
        if s > 0:
            flow_sub += 12
        elif s > -0.02:
            flow_sub += 6
        # else 0
    flow_sub = min(flow_sub, 35)
    score += flow_sub
    signals["flow"] = {
        "obv_slope": round(obv_slope, 4),
        "adl_slope": round(adl_slope, 4),
        "vpt_slope": round(vpt_slope, 4)
    }

    # 2) Volume pressure (20): spikes & persistence
    vol_sub = 0
    if latest_vol_ratio >= 2.0:
        vol_sub += 12
    elif latest_vol_ratio >= 1.5:
        vol_sub += 8
    elif recent_vol_ratio >= 1.2:
        vol_sub += 5
    score += min(vol_sub, 20)
    signals["volume"] = {
        "latest_vol_ratio": round(latest_vol_ratio, 2),
        "recent_vol_ratio": round(recent_vol_ratio, 2)
    }

    # 3) MFI regime/trend (15)
    mfi_sub = 0
    if 40 <= latest_mfi <= 65 and mfi_slope > 0:
        mfi_sub = 15
        mfi_state = "ACCUMULATING"
    elif latest_mfi < 35 and mfi_slope > 0:
        mfi_sub = 10
        mfi_state = "RELOADING_FROM_OVERSOLD"
    elif latest_mfi > 70 and mfi_slope < 0:
        mfi_sub = 3
        mfi_state = "DISTRIBUTION_RISK"
    else:
        mfi_sub = 7
        mfi_state = "NEUTRAL"
    score += mfi_sub
    signals["mfi"] = {"value": round(latest_mfi, 2), "trend": round(mfi_slope, 4), "state": mfi_state}

    # 4) Structure (20): trend & compression/absorption/breakout
    struct_sub = 0
    if is_above_ema20:
        struct_sub += 7
    if is_above_sma50:
        struct_sub += 5
    if is_compression:
        struct_sub += 4
    if is_absorption:
        struct_sub += 4
    score += min(struct_sub, 20)
    signals["structure"] = {
        "above_ema20": is_above_ema20,
        "above_sma50": is_above_sma50,
        "compression": is_compression,
        "absorption": is_absorption
    }

    # 5) Trigger (10): immediate breakout readiness
    trig_sub = 10 if is_breakout_now else 0
    score += trig_sub
    signals["trigger"] = {"breakout_now": is_breakout_now}

    score = int(round(min(score, 100), 0))

    # Phase detection (Wyckoff-ish)
    if is_breakout_now and flow_sub >= 24 and latest_vol_ratio >= 1.5:
        phase = "MARKUP"
    elif (flow_sub >= 20) and (40 <= latest_mfi <= 65) and (is_above_ema20 or is_compression or is_absorption):
        phase = "ACCUMULATION"
    elif (latest_mfi > 70 and mfi_slope < 0) or (flow_sub <= 12 and not is_above_ema20):
        phase = "DISTRIBUTION"
    else:
        phase = "MARKDOWN"

    # Actionable levels & risk (ATR-based)
    breakout_level = high_20
    support_level = ema20_now
    stop_buffer = 1.5 * atr_now
    takeprofit_buffer = 3.0 * atr_now  # 2R target if SL = 1.5 ATR → TP ≈ 3 ATR

    # Best-practice entry suggestions
    if phase == "ACCUMULATION":
        setup = "BUY_STOP_BREAKOUT"
        entry_note = "Place buy-stop slightly above 20-day high when volume>1.5x avg; confirmation if OBV keeps rising."
    elif phase == "MARKUP":
        setup = "BUY_PULLBACK_TO_EMA20"
        entry_note = "Enter on shallow pullback to EMA20 with shrinking volume; avoid if OBV/ADL roll over."
    elif phase == "DISTRIBUTION":
        setup = "AVOID_OR_TAKE_PROFIT"
        entry_note = "Weak flow / distribution risk; avoid new longs or trail stops tighter."
    else:
        setup = "WAIT"
        entry_note = "Wait for compression + volume thrust and OBV turn."

    return {
        "score": score,
        "phase": phase,
        "signals": signals,
        "setup": {
            "type": setup,
            "guidance": entry_note
        },
        "risk": {
            "atr": round(atr_now, 4),
            "atr_pct": round(atr_pct * 100, 2),
            "suggested_stop_atr": 1.5,
            "suggested_tp_atr": 3.0
        },
        "levels": {
            "breakout": round(breakout_level, 4),
            "support_ema20": round(support_level, 4),
            "recent_low_20": round(low_20, 4),
            "price": round(close, 4)
        }
    }

# ============================================================================
# MARKET SEGMENTATION STRUCTURE
# ============================================================================

# FIRST LAYER: Trading Board Classification (Papan Perdagangan)
BOARD_CLASSIFICATION = {
    "MAIN_BOARD": {
        "description": "Main Board - Established companies with market cap >500B IDR",
        "stocks": [
            "BBCA", "BBRI", "BMRI", "BBNI", "BRIS", "BNGA", "BDMN", "NISP",  # Banking
            "TLKM", "EXCL", "ISAT", "FREN",  # Telco
            "ASII", "UNTR", "AUTO", "IMAS",  # Automotive
            "UNVR", "ICBP", "INDF", "MYOR", "GOOD", "ROTI", "SKBM",  # Consumer Goods
            "KLBF", "KAEF", "SIDO", "PYFA", "TSPC",  # Pharma
            "HMSP", "GGRM", "WIIM", "RMBA",  # Tobacco
            "SMGR", "INTP", "WSBP", "SMBR",  # Cement
            "PTBA", "ADRO", "ITMG", "HRUM", "GEMS", "BSSR", "DOID", "BUMI", "KKGI",  # Coal
            "ANTM", "INCO", "TINS", "MDKA", "CITA", "DKFT",  # Metal Mining
            "PGAS", "MEDC", "ELSA", "AKRA",  # Oil & Gas
            "CPIN", "JPFA", "MAIN", "SIPD",  # Poultry
            "AALI", "LSIP", "SIMP", "SGRO", "TBLA", "ANJT",  # Plantation/Palm Oil
            "AMMN", "GOTO", "BUKA", "EMTK", "MAPI",  # Tech & E-commerce
            "BSDE", "PWON", "CTRA", "SMRA", "APLN", "ASRI", "DUTI", "LPKR",  # Property
            "JSMR", "WIKA", "PTPP", "WSKT", "ADHI", "WEGE", "SSIA",  # Construction
            "TOWR", "TPIA", "TBIG",  # Infrastructure/Tower
            "ERAA", "ESSA", "RAJA", "SRTG",  # Energy/Retail
            "SCMA", "SRIL", "TKIM", "ARNA",  # Transportation
            "GJTL", "BMTR"  # Others
        ]
    },
    "DEVELOPMENT_BOARD": {
        "description": "Development Board - Growing companies with market cap 100B-500B IDR",
        "stocks": [
            "AKSI", "BABP", "BACA", "BINA", "BIPP", "BOSS", "BTEK",
            "CAMP", "CASA", "CBDK", "CBPE", "CLEO", "DIGI", "DUCK",
            "EDGE", "FIRE", "FOOD", "HADE", "HOKI", "INCF", "KINO",
            "KIOS", "KOPI", "MABA", "MASA", "MBAP", "MDIA",
            "MLBI", "MTDL", "MTRA", "NASI", "NIRO", "PANI", "PCAR",
            "PETS", "PGLI", "PNSE", "POSA", "RALS", "RICY", "ROCK",
            "SAFE", "SATU", "SHOE", "SILO", "SINI", "TAXI",
            "TECH", "TFCO", "TGRA", "TIRA", "TRIO", "WINE", "YELO"
        ]
    },
    "ACCELERATION_BOARD": {
        "description": "Acceleration Board - Emerging companies with market cap <100B IDR",
        "stocks": [
            "ACES", "AGRO", "AIMS", "ALFA", "ALTO", "APEX", "ARTA",
            "BATA", "BELI", "BIKE", "BOBA", "BOGA", "BREW",
            "BUAH", "BUDI", "CLAY", "COAL", "COCO", "DINE", "EAST",
            "FISH", "FLOW", "FOAM", "GOLD", "GROW", "HEAL", "HERO",
            "JAYA", "LEAF", "LIFE", "LITE", "LIVE", "MART",
            "MILK", "MINE", "MOVE", "NETT", "NEXT", "OILS", "PARK",
            "PLAY", "PURE", "RICE", "RIDE", "RISE", "SAVE", "SEED",
            "SHIP", "SHOP", "SIGN", "SILK", "SOFT", "STAR", "STAY",
            "TALE", "TANI", "TOYS", "TREE", "VIEW", "WAVE",
            "WELL", "WOOD", "WRAP", "ZINC"
        ]
    }
}

# SECOND LAYER: Market Capitalization Tiers
MARKET_CAP_TIERS = {
    "MEGA_CAP": {
        "range": (100_000_000_000_000, float('inf')),  # >100T IDR
        "description": "Mega Cap - Market leaders with >100 Trillion IDR",
        "stocks": ["BBCA", "BBRI", "BMRI", "TLKM", "ASII"]
    },
    "LARGE_CAP": {
        "range": (10_000_000_000_000, 100_000_000_000_000),  # 10T-100T IDR
        "description": "Large Cap - Major corporations 10T-100T IDR",
        "stocks": [
            "BBNI", "BRIS", "UNVR", "HMSP", "GGRM", "INDF", "ICBP",
            "ADRO", "PTBA", "INCO", "ANTM", "ITMG", "KLBF", "PGAS",
            "SMGR", "INTP", "CPIN", "GOTO", "EXCL", "UNTR", "AMMN"
        ]
    },
    "MID_CAP": {
        "range": (1_000_000_000_000, 10_000_000_000_000),  # 1T-10T IDR
        "description": "Mid Cap - Established mid-size companies 1T-10T IDR",
        "stocks": [
            "BSDE", "PWON", "CTRA", "SMRA", "JSMR", "WIKA", "PTPP",
            "WSKT", "MYOR", "SIDO", "KAEF", "TOWR", "TPIA", "ERAA",
            "MEDC", "JPFA", "AALI", "LSIP", "HRUM", "BUKA", "ISAT",
            "TBIG", "WSBP", "GEMS", "TINS", "MDKA", "MAIN", "SRIL"
        ]
    },
    "SMALL_CAP": {
        "range": (100_000_000_000, 1_000_000_000_000),  # 100B-1T IDR
        "description": "Small Cap - Small companies 100B-1T IDR",
        "stocks": [
            "AUTO", "WIIM", "ROTI", "GOOD", "SKBM", "PYFA", "TSPC",
            "SMBR", "BSSR", "DOID", "KKGI", "CITA", "DKFT", "ELSA",
            "AKRA", "SIPD", "SIMP", "SGRO", "TBLA", "ANJT", "EMTK",
            "MAPI", "APLN", "ASRI", "DUTI", "LPKR", "ADHI", "WEGE",
            "SSIA", "ESSA", "RAJA", "SRTG", "SCMA", "TKIM", "ARNA",
            "GJTL", "BMTR", "BNGA", "NISP", "BDMN", "FREN", "IMAS",
            "RMBA", "BUMI"
        ]
    },
    "MICRO_CAP": {
        "range": (0, 100_000_000_000),  # <100B IDR
        "description": "Micro Cap - Very small companies <100B IDR",
        "stocks": []  # Dynamically determined
    }
}

# THIRD LAYER: Detailed Sector Classification (GICS-like structure)
SECTOR_CLASSIFICATION = {
    "FINANCIALS": {
        "description": "Financial Services",
        "sub_sectors": {
            "BANKS": {
                "description": "Commercial Banks",
                "stocks": ["BBCA", "BBRI", "BMRI", "BBNI", "BRIS", "BNGA", "NISP", "BDMN", "MAYA", "ARTO", "BBYB", "MCOR"]
            },
            "INSURANCE": {
                "description": "Insurance Companies",
                "stocks": ["LIFE", "ABDA", "AMAG", "ASBI", "ASDM", "ASJT", "ASMI", "LPGI", "MREI", "PNIN", "PNLF"]
            },
            "SECURITIES": {
                "description": "Securities & Investment",
                "stocks": ["APIC", "ARTA", "BTPS", "HADE", "KREN", "PANS", "TRIM", "YULE"]
            },
            "FINTECH": {
                "description": "Financial Technology",
                "stocks": ["BRIS", "GOTO", "BUKA", "AMMN", "ARTO", "BBYB"]
            }
        }
    },
    "ENERGY": {
        "description": "Energy Sector",
        "sub_sectors": {
            "OIL_GAS": {
                "description": "Oil & Gas Exploration/Production",
                "stocks": ["PGAS", "MEDC", "ELSA", "AKRA", "ENRG", "RUIS", "APEX", "BIPI", "ESSA", "GTBO", "HERO"]
            },
            "COAL_MINING": {
                "description": "Coal Mining & Production",
                "stocks": ["PTBA", "ADRO", "ITMG", "HRUM", "GEMS", "BSSR", "DOID", "BUMI", "KKGI", "MYOH", "PKPK", "SMMT", "TOBA"]
            },
            "RENEWABLE": {
                "description": "Renewable Energy",
                "stocks": ["RAJA", "PGEO", "SURE", "ENRG", "MDKA"]
            }
        }
    },
    "MATERIALS": {
        "description": "Basic Materials & Commodities",
        "sub_sectors": {
            "METAL_MINING": {
                "description": "Metal & Mineral Mining",
                "stocks": ["ANTM", "INCO", "TINS", "MDKA", "CITA", "DKFT", "BYAN", "PSAB", "ZINC"]
            },
            "CEMENT": {
                "description": "Cement & Building Materials",
                "stocks": ["SMGR", "INTP", "WSBP", "SMBR", "WTON"]
            },
            "STEEL": {
                "description": "Steel Production",
                "stocks": ["ISSP", "BTON", "JPRS", "JKSW", "TBMS"]
            },
            "CHEMICALS": {
                "description": "Chemical Products",
                "stocks": ["BRPT", "DPNS", "EKAD", "INCI", "SRSN", "TPIA", "UNIC"]
            },
            "PAPER": {
                "description": "Paper & Packaging",
                "stocks": ["TKIM", "INKP", "SPMA", "FASW", "KDSI", "KBRI"]
            }
        }
    },
    "INDUSTRIALS": {
        "description": "Industrial Sector",
        "sub_sectors": {
            "CONSTRUCTION": {
                "description": "Construction & Engineering",
                "stocks": ["JSMR", "WIKA", "PTPP", "WSKT", "ADHI", "WEGE", "SSIA", "ACST", "NRCA", "TOTL"]
            },
            "INFRASTRUCTURE": {
                "description": "Infrastructure & Utilities",
                "stocks": ["TOWR", "TPIA", "TBIG", "ISAT", "EXCL", "TLKM"]
            },
            "TRANSPORTATION": {
                "description": "Transportation & Logistics",
                "stocks": ["SCMA", "SRIL", "TKIM", "ARNA", "BMTR", "GJTL", "BIRD", "CANI", "CMPP", "KARW", "LRNA", "MBSS", "PSKT", "SAFE", "SMDR", "TMAS", "WEHA"]
            },
            "AUTOMOTIVE": {
                "description": "Automotive & Components",
                "stocks": ["ASII", "UNTR", "AUTO", "IMAS", "BOLT", "GDYR", "GJTL", "INTA", "LPIN", "MASA", "NIPS", "PRAS", "SMSM"]
            }
        }
    },
    "CONSUMER_DISCRETIONARY": {
        "description": "Consumer Discretionary",
        "sub_sectors": {
            "RETAIL": {
                "description": "Retail & E-commerce",
                "stocks": ["ERAA", "ESSA", "RAJA", "SRTG", "LPPF", "MAPI", "RALS", "ACES", "AMRT", "CENT", "CSAP", "HERO", "KOIN", "MPPA", "RANC", "SONA", "TELE", "TOPS"]
            },
            "MEDIA": {
                "description": "Media & Entertainment",
                "stocks": ["EMTK", "SCMA", "VIVA", "MDIA", "BMTR", "KBLI", "MNCN", "SCTV"]
            },
            "HOSPITALITY": {
                "description": "Hotels & Restaurants",
                "stocks": ["PZZA", "MAPI", "FAST", "KOPI", "PANI", "PTSP", "CBDK", "DFAM", "DUCK", "HOME", "ICBP", "JSPT", "PJAA", "SHID"]
            }
        }
    },
    "CONSUMER_STAPLES": {
        "description": "Consumer Staples",
        "sub_sectors": {
            "FOOD_BEVERAGE": {
                "description": "Food & Beverage Production",
                "stocks": ["UNVR", "ICBP", "INDF", "MYOR", "GOOD", "ROTI", "SKBM", "ALTO", "BUDI", "CAMP", "CEKA", "DLTA", "FOOD", "HOKI", "MLBI", "PSDN", "SKLT", "STTP", "ULTJ"]
            },
            "TOBACCO": {
                "description": "Tobacco Products",
                "stocks": ["HMSP", "GGRM", "WIIM", "RMBA"]
            },
            "PERSONAL_CARE": {
                "description": "Personal & Household Products",
                "stocks": ["UNVR", "KINO", "MBTO", "MRAT", "TCID", "ADES", "CLEO"]
            }
        }
    },
    "HEALTHCARE": {
        "description": "Healthcare",
        "sub_sectors": {
            "PHARMA": {
                "description": "Pharmaceuticals",
                "stocks": ["KLBF", "KAEF", "SIDO", "PYFA", "TSPC", "DVLA", "INAF", "MERK", "PEHA", "SCPI", "SOHO"]
            },
            "HEALTHCARE_FACILITIES": {
                "description": "Healthcare Facilities & Services",
                "stocks": ["HEAL", "MIKA", "SAME", "SRAJ", "PRDA", "PRIM"]
            }
        }
    },
    "TECHNOLOGY": {
        "description": "Technology",
        "sub_sectors": {
            "INTERNET": {
                "description": "Internet & Digital Services",
                "stocks": ["GOTO", "BUKA", "AMMN", "EMTK", "BOGA", "DMMX", "EDGE", "FORU", "WIFI"]
            },
            "TELECOM": {
                "description": "Telecommunications",
                "stocks": ["TLKM", "EXCL", "ISAT", "FREN", "BTEL", "INVS", "LINK"]
            },
            "SOFTWARE": {
                "description": "Software & IT Services",
                "stocks": ["TECH", "DNET", "CASH", "VISI"]
            }
        }
    },
    "PROPERTY": {
        "description": "Real Estate",
        "sub_sectors": {
            "PROPERTY_DEVELOPMENT": {
                "description": "Property Developers",
                "stocks": ["BSDE", "PWON", "CTRA", "SMRA", "APLN", "ASRI", "DUTI", "LPKR", "BEST", "BIKA", "COWL", "DART", "DILD", "ELTY", "EMDE", "GAMA", "GMTD", "GPRA", "JRPT", "KIJA", "MDLN", "MKPI", "MTLA", "PLIN", "PUDP", "RBMS", "RDTX"]
            }
        }
    },
    "AGRICULTURE": {
        "description": "Agriculture",
        "sub_sectors": {
            "PLANTATION": {
                "description": "Plantation (Palm Oil, Rubber)",
                "stocks": ["AALI", "LSIP", "SIMP", "SGRO", "TBLA", "ANJT", "BWPT", "DSNG", "GZCO", "JAWA", "MAGP", "PALM", "PSGO", "SMAR", "SSMS", "TAPG", "TUFI", "UNSP"]
            },
            "POULTRY": {
                "description": "Poultry & Livestock",
                "stocks": ["CPIN", "JPFA", "MAIN", "SIPD", "CPRO", "WMPP"]
            },
            "FISHERY": {
                "description": "Fishery & Aquaculture",
                "stocks": ["FISH", "DSFI", "PANI"]
            }
        }
    }
}

# COMMODITY EXPOSURE CLASSIFICATION
COMMODITY_CLASSIFICATION = {
    "COAL": {
        "description": "Coal Mining & Trading - Thermal & Metallurgical Coal",
        "price_reference": "Newcastle Coal Index, ICE Coal Futures",
        "stocks": {
            "PURE_PLAY": ["PTBA", "ADRO", "ITMG", "HRUM", "GEMS", "BSSR", "DOID", "BUMI", "KKGI", "MYOH", "PKPK", "SMMT", "TOBA", "GTBO"],
            "DIVERSIFIED": ["UNTR"]  # Trading/mining mix
        },
        "sensitivity": "HIGH",  # Price correlation to commodity
        "export_oriented": True
    },
    "NICKEL": {
        "description": "Nickel Mining & Smelting - Battery/Stainless Steel Grade",
        "price_reference": "LME Nickel, CME Nickel",
        "stocks": {
            "PURE_PLAY": ["INCO", "ANTM", "MDKA"],
            "INTEGRATED": ["CITA", "DKFT", "PSAB"]  # Mining to smelting
        },
        "sensitivity": "HIGH",
        "export_oriented": True
    },
    "TIN": {
        "description": "Tin Mining & Smelting",
        "price_reference": "LME Tin",
        "stocks": {
            "PURE_PLAY": ["TINS"],
            "DIVERSIFIED": ["ANTM"]
        },
        "sensitivity": "HIGH",
        "export_oriented": True
    },
    "COPPER": {
        "description": "Copper Mining",
        "price_reference": "LME Copper",
        "stocks": {
            "PURE_PLAY": ["MDKA"],
            "DIVERSIFIED": ["ANTM"]
        },
        "sensitivity": "HIGH",
        "export_oriented": True
    },
    "GOLD": {
        "description": "Gold Mining",
        "price_reference": "COMEX Gold, London Gold Fix",
        "stocks": {
            "PURE_PLAY": ["ANTM"],
            "EXPLORATION": ["ZINC", "GOLD"]
        },
        "sensitivity": "HIGH",
        "export_oriented": True
    },
    "PALM_OIL": {
        "description": "Crude Palm Oil (CPO) Production",
        "price_reference": "MDEX CPO Futures, BMDEX CPO",
        "stocks": {
            "PURE_PLAY": ["AALI", "LSIP", "SIMP", "SGRO", "TBLA", "ANJT", "BWPT", "DSNG", "GZCO", "JAWA", "MAGP", "PALM", "PSGO", "SMAR", "SSMS", "TAPG", "TUFI", "UNSP"],
            "INTEGRATED": ["SIMP", "SMAR"]  # Plantation + refinery
        },
        "sensitivity": "VERY_HIGH",
        "export_oriented": True
    },
    "OIL_GAS": {
        "description": "Crude Oil & Natural Gas",
        "price_reference": "Brent Crude, WTI, Henry Hub Gas",
        "stocks": {
            "UPSTREAM": ["MEDC", "ELSA", "AKRA", "ENRG", "RUIS"],
            "MIDSTREAM": ["PGAS"],  # Gas distribution
            "INTEGRATED": ["APEX", "BIPI"]
        },
        "sensitivity": "HIGH",
        "export_oriented": True
    },
    "RUBBER": {
        "description": "Natural Rubber",
        "price_reference": "SICOM Rubber, TOCOM Rubber",
        "stocks": {
            "PURE_PLAY": ["TBLA", "ANJT"],
            "MIXED": ["AALI", "LSIP"]  # Palm oil + rubber
        },
        "sensitivity": "MEDIUM",
        "export_oriented": True
    },
    "COCOA": {
        "description": "Cocoa Production",
        "price_reference": "ICE Cocoa",
        "stocks": {
            "PURE_PLAY": ["COCO"],
            "DIVERSIFIED": []
        },
        "sensitivity": "MEDIUM",
        "export_oriented": True
    },
    "SUGAR": {
        "description": "Sugar Production",
        "price_reference": "ICE Sugar No. 11",
        "stocks": {
            "PURE_PLAY": [],
            "DIVERSIFIED": ["GULA", "SMBR"]
        },
        "sensitivity": "MEDIUM",
        "export_oriented": False
    }
}

# Stock index definitions (keep existing for backward compatibility)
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


# ============================================================================
# HELPER FUNCTIONS FOR SEGMENTATION
# ============================================================================

def get_stocks_by_board(board: str) -> List[str]:
    """Get stocks from specific trading board"""
    board_upper = board.upper()
    if board_upper in BOARD_CLASSIFICATION:
        return BOARD_CLASSIFICATION[board_upper]["stocks"]
    return []


def get_stocks_by_market_cap(tier: str) -> List[str]:
    """Get stocks from specific market cap tier"""
    tier_upper = tier.upper()
    if tier_upper in MARKET_CAP_TIERS:
        return MARKET_CAP_TIERS[tier_upper]["stocks"]
    return []


def get_stocks_by_sector(sector: str, sub_sector: Optional[str] = None) -> List[str]:
    """Get stocks from specific sector or sub-sector"""
    sector_upper = sector.upper()
    
    if sector_upper not in SECTOR_CLASSIFICATION:
        return []
    
    sector_data = SECTOR_CLASSIFICATION[sector_upper]
    
    if sub_sector:
        sub_sector_upper = sub_sector.upper()
        if "sub_sectors" in sector_data and sub_sector_upper in sector_data["sub_sectors"]:
            return sector_data["sub_sectors"][sub_sector_upper]["stocks"]
        return []
    
    # Return all stocks from all sub-sectors if no sub-sector specified
    all_stocks = []
    if "sub_sectors" in sector_data:
        for sub in sector_data["sub_sectors"].values():
            all_stocks.extend(sub["stocks"])
    return list(set(all_stocks))


def get_stocks_by_commodity(commodity: str, exposure_type: Optional[str] = None) -> List[str]:
    """
    Get stocks with exposure to specific commodity
    
    Args:
        commodity: Commodity name (e.g., 'COAL', 'NICKEL', 'PALM_OIL')
        exposure_type: Type of exposure (e.g., 'PURE_PLAY', 'INTEGRATED', 'DIVERSIFIED')
                      If None, returns all stocks regardless of exposure type
    """
    commodity_upper = commodity.upper()
    
    if commodity_upper not in COMMODITY_CLASSIFICATION:
        return []
    
    commodity_data = COMMODITY_CLASSIFICATION[commodity_upper]
    stocks = commodity_data["stocks"]
    
    if exposure_type:
        exposure_upper = exposure_type.upper()
        if exposure_upper in stocks:
            return stocks[exposure_upper]
        return []
    
    # Return all stocks from all exposure types
    all_stocks = []
    for stock_list in stocks.values():
        all_stocks.extend(stock_list)
    return list(set(all_stocks))


def classify_stock_market_cap(market_cap: float) -> str:
    """Classify stock into market cap tier based on value"""
    for tier, data in MARKET_CAP_TIERS.items():
        min_cap, max_cap = data["range"]
        if min_cap <= market_cap < max_cap:
            return tier
    return "MICRO_CAP"


def get_stock_classifications(symbol: str) -> Dict[str, Any]:
    """
    Get all classifications for a stock (board, sector, commodity exposure, etc.)
    
    Returns dictionary with all applicable classifications
    """
    classifications = {
        "symbol": symbol,
        "board": None,
        "market_cap_tier": None,
        "sectors": [],
        "sub_sectors": [],
        "commodity_exposure": [],
        "indices": []
    }
    
    # Check board classification
    for board, data in BOARD_CLASSIFICATION.items():
        if symbol in data["stocks"]:
            classifications["board"] = board
            break
    
    # Check market cap tier
    for tier, data in MARKET_CAP_TIERS.items():
        if symbol in data["stocks"]:
            classifications["market_cap_tier"] = tier
            break
    
    # Check sector/sub-sector
    for sector, sector_data in SECTOR_CLASSIFICATION.items():
        if "sub_sectors" in sector_data:
            for sub_sector, sub_data in sector_data["sub_sectors"].items():
                if symbol in sub_data["stocks"]:
                    classifications["sectors"].append(sector)
                    classifications["sub_sectors"].append({
                        "sector": sector,
                        "sub_sector": sub_sector,
                        "description": sub_data["description"]
                    })
    
    # Remove duplicates from sectors
    classifications["sectors"] = list(set(classifications["sectors"]))
    
    # Check commodity exposure
    for commodity, comm_data in COMMODITY_CLASSIFICATION.items():
        stocks = comm_data["stocks"]
        for exposure_type, stock_list in stocks.items():
            if symbol in stock_list:
                classifications["commodity_exposure"].append({
                    "commodity": commodity,
                    "exposure_type": exposure_type,
                    "description": comm_data["description"],
                    "sensitivity": comm_data.get("sensitivity", "N/A"),
                    "price_reference": comm_data.get("price_reference", "N/A")
                })
    
    # Check indices
    for index, stocks in STOCK_INDICES.items():
        if symbol in stocks:
            classifications["indices"].append(index)
    
    return classifications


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


# ============================================================================
# ANALYSIS FUNCTIONS (Keep all existing analysis functions)
# ============================================================================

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


# ============================================================================
# MCP TOOLS DEFINITION
# ============================================================================

@app.list_tools()
async def list_tools() -> list[Tool]:
    """List available MCP tools for stock analysis"""
    return [
        # Original tools (kept for backward compatibility)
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
            name="get_bandarmology",
            description="Bandarmology-style analysis using Yahoo OHLCV: OBV/ADL/VPT flow, MFI, volume spikes, compression/absorption, breakout readiness. Returns score (0-100), phase, signals, and trading levels.",
            inputSchema={
                "type": "object",
                "properties": {
                    "symbol": {"type": "string", "description": "IDX ticker without .JK (e.g., ADRO, BBCA)"},
                    "period": {"type": "string", "description": "History period: 3mo, 6mo, 1y", "default": "6mo"}
                },
                "required": ["symbol"]
            }
        ),
        Tool(
            name="get_best_trading_setups",
            description="Scan a basket (LQ45/IDX30/BOTH) for best Bandarmology trading scenarios (ACCUMULATION/MARKUP). Filters by minimum bandarmology score and returns top setups with entry/SL/TP hints.",
            inputSchema={
                "type": "object",
                "properties": {
                    "stock_index": {"type": "string", "enum": ["LQ45", "IDX30", "BOTH"], "default": "BOTH"},
                    "period": {"type": "string", "default": "6mo"},
                    "min_bandarmology_score": {"type": "number", "default": 60},
                    "limit": {"type": "integer", "default": 10}
                },
                "required": []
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
        ),
        
        # NEW SEGMENTATION TOOLS
        Tool(
            name="get_stock_classification",
            description="Get comprehensive classification for a stock including board listing, "
                       "market cap tier, sector/sub-sector, commodity exposure, and indices. "
                       "Shows all applicable market segments for the stock.",
            inputSchema={
                "type": "object",
                "properties": {
                    "symbol": {
                        "type": "string",
                        "description": "Stock ticker symbol (e.g., BBCA, ADRO, CPIN)"
                    }
                },
                "required": ["symbol"]
            }
        ),
        Tool(
            name="filter_by_board",
            description="Filter stocks by trading board classification. "
                       "MAIN_BOARD = established companies (>500B IDR), "
                       "DEVELOPMENT_BOARD = growing companies (100-500B IDR), "
                       "ACCELERATION_BOARD = emerging companies (<100B IDR)",
            inputSchema={
                "type": "object",
                "properties": {
                    "board": {
                        "type": "string",
                        "enum": ["MAIN_BOARD", "DEVELOPMENT_BOARD", "ACCELERATION_BOARD"],
                        "description": "Trading board classification"
                    }
                },
                "required": ["board"]
            }
        ),
        Tool(
            name="filter_by_market_cap",
            description="Filter stocks by market capitalization tier. "
                       "MEGA_CAP = >100T IDR, LARGE_CAP = 10-100T IDR, "
                       "MID_CAP = 1-10T IDR, SMALL_CAP = 100B-1T IDR, "
                       "MICRO_CAP = <100B IDR",
            inputSchema={
                "type": "object",
                "properties": {
                    "tier": {
                        "type": "string",
                        "enum": ["MEGA_CAP", "LARGE_CAP", "MID_CAP", "SMALL_CAP", "MICRO_CAP"],
                        "description": "Market cap tier"
                    }
                },
                "required": ["tier"]
            }
        ),
        Tool(
            name="filter_by_sector",
            description="Filter stocks by sector and optionally by sub-sector. "
                       "Sectors: FINANCIALS, ENERGY, MATERIALS, INDUSTRIALS, CONSUMER_DISCRETIONARY, "
                       "CONSUMER_STAPLES, HEALTHCARE, TECHNOLOGY, PROPERTY, AGRICULTURE. "
                       "Each sector has multiple sub-sectors (e.g., ENERGY has OIL_GAS, COAL_MINING, RENEWABLE).",
            inputSchema={
                "type": "object",
                "properties": {
                    "sector": {
                        "type": "string",
                        "enum": ["FINANCIALS", "ENERGY", "MATERIALS", "INDUSTRIALS", 
                                "CONSUMER_DISCRETIONARY", "CONSUMER_STAPLES", "HEALTHCARE", 
                                "TECHNOLOGY", "PROPERTY", "AGRICULTURE"],
                        "description": "Main sector"
                    },
                    "sub_sector": {
                        "type": "string",
                        "description": "Optional sub-sector (e.g., BANKS, COAL_MINING, PHARMA)"
                    }
                },
                "required": ["sector"]
            }
        ),
        Tool(
            name="filter_by_commodity",
            description="Filter stocks by commodity exposure. Returns stocks with exposure to "
                       "specific commodities like coal, nickel, palm oil, etc. "
                       "Exposure types: PURE_PLAY, INTEGRATED, DIVERSIFIED, UPSTREAM, MIDSTREAM. "
                       "Commodities: COAL, NICKEL, TIN, COPPER, GOLD, PALM_OIL, OIL_GAS, RUBBER, COCOA, SUGAR",
            inputSchema={
                "type": "object",
                "properties": {
                    "commodity": {
                        "type": "string",
                        "enum": ["COAL", "NICKEL", "TIN", "COPPER", "GOLD", "PALM_OIL", 
                                "OIL_GAS", "RUBBER", "COCOA", "SUGAR"],
                        "description": "Commodity type"
                    },
                    "exposure_type": {
                        "type": "string",
                        "enum": ["PURE_PLAY", "INTEGRATED", "DIVERSIFIED", "UPSTREAM", "MIDSTREAM", "ALL"],
                        "description": "Type of commodity exposure (optional - defaults to ALL)",
                        "default": "ALL"
                    }
                },
                "required": ["commodity"]
            }
        ),
        Tool(
            name="get_commodity_overview",
            description="Get overview of all commodity classifications with price references, "
                       "sensitivity levels, and lists of exposed stocks. Useful for understanding "
                       "commodity plays in Indonesian market.",
            inputSchema={
                "type": "object",
                "properties": {},
                "required": []
            }
        ),
        Tool(
            name="screen_by_segments",
            description="Advanced stock screening using market segmentation filters combined with "
                       "fundamental and technical analysis. Filter by board, market cap, sector, "
                       "commodity exposure, and quality scores simultaneously.",
            inputSchema={
                "type": "object",
                "properties": {
                    "board": {
                        "type": "string",
                        "enum": ["MAIN_BOARD", "DEVELOPMENT_BOARD", "ACCELERATION_BOARD", "ALL"],
                        "description": "Trading board filter (default: ALL)",
                        "default": "ALL"
                    },
                    "market_cap_tier": {
                        "type": "string",
                        "enum": ["MEGA_CAP", "LARGE_CAP", "MID_CAP", "SMALL_CAP", "MICRO_CAP", "ALL"],
                        "description": "Market cap tier filter (default: ALL)",
                        "default": "ALL"
                    },
                    "sector": {
                        "type": "string",
                        "description": "Sector filter (optional)"
                    },
                    "commodity": {
                        "type": "string",
                        "description": "Commodity exposure filter (optional)"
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
                    "timeframe": {
                        "type": "string",
                        "enum": ["1week", "1month", "3month"],
                        "description": "Investment timeframe",
                        "default": "1week"
                    },
                    "limit": {
                        "type": "integer",
                        "description": "Maximum number of results",
                        "default": 10
                    }
                },
                "required": []
            }
        )
    ]


# ============================================================================
# MCP TOOL HANDLERS
# ============================================================================

@app.call_tool()
async def call_tool(name: str, arguments: Any) -> list[TextContent]:
    """Handle tool calls"""

    try:
        # Original tools (implementation unchanged)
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
        elif name == "get_bandarmology":
            symbol = ensure_idx_ticker(arguments["symbol"])
            period = arguments.get("period", "6mo")

            stock = yf.Ticker(symbol)
            hist = stock.history(period=period)

            if hist.empty or len(hist) < 40:
                return [TextContent(type="text", text=f"Insufficient data for {symbol}")]

            band = calculate_bandarmology(hist)

            # augment with light context
            info = stock.info
            band_result = {
                "symbol": symbol,
                "name": info.get("longName", "N/A"),
                "date": datetime.now().strftime("%Y-%m-%d"),
                "bandarmology": band
            }
            return [TextContent(type="text", text=json.dumps(band_result, indent=2))]

        elif name == "get_best_trading_setups":
            stock_index = arguments.get("stock_index", "BOTH")
            period = arguments.get("period", "6mo")
            min_b = float(arguments.get("min_bandarmology_score", 60))
            limit = int(arguments.get("limit", 10))

            if stock_index.upper() == "BOTH":
                basket = get_all_idx_stocks(None)
            else:
                basket = get_all_idx_stocks(stock_index)

            candidates = []
            for sym in basket:
                try:
                    ticker = ensure_idx_ticker(sym)
                    st = yf.Ticker(ticker)
                    hist = st.history(period=period)
                    if hist.empty or len(hist) < 40:
                        continue

                    band = calculate_bandarmology(hist)
                    phase = band["phase"]
                    score = band["score"]

                    # Focus only on actionable long setups
                    if phase in ("ACCUMULATION", "MARKUP") and score >= min_b:
                        # Optional: quick sanity via RSI & trend
                        rsi = RSIIndicator(close=hist["Close"], window=14).rsi().iloc[-1]
                        ema20 = EMAIndicator(close=hist["Close"], window=20).ema_indicator().iloc[-1]
                        ok_trend = hist["Close"].iloc[-1] > ema20
                        if ok_trend and (30 < rsi < 70):
                            candidates.append({
                                "symbol": ticker,
                                "name": st.info.get("longName", sym),
                                "bandarmology_score": score,
                                "phase": phase,
                                "setup": band["setup"]["type"],
                                "guidance": band["setup"]["guidance"],
                                "levels": band["levels"],
                                "risk": band["risk"]
                            })
                except Exception:
                    continue

            # Rank by score desc, then by ATR% (lower is preferable risk)
            candidates.sort(key=lambda x: (-x["bandarmology_score"], x["risk"]["atr_pct"]))
            return [TextContent(
                type="text",
                text=json.dumps({
                    "stock_index": stock_index,
                    "min_bandarmology_score": min_b,
                    "found": len(candidates),
                    "top_setups": candidates[:limit],
                    "timestamp": datetime.now().isoformat()
                }, indent=2)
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

        # NEW SEGMENTATION TOOL HANDLERS
        elif name == "get_stock_classification":
            symbol = arguments["symbol"].upper()
            classifications = get_stock_classifications(symbol)
            
            return [TextContent(
                type="text",
                text=json.dumps(classifications, indent=2)
            )]

        elif name == "filter_by_board":
            board = arguments["board"]
            stocks = get_stocks_by_board(board)
            
            result = {
                "board": board,
                "description": BOARD_CLASSIFICATION[board.upper()]["description"],
                "total_stocks": len(stocks),
                "stocks": stocks
            }
            
            return [TextContent(
                type="text",
                text=json.dumps(result, indent=2)
            )]

        elif name == "filter_by_market_cap":
            tier = arguments["tier"]
            stocks = get_stocks_by_market_cap(tier)
            tier_data = MARKET_CAP_TIERS[tier.upper()]
            
            result = {
                "market_cap_tier": tier,
                "description": tier_data["description"],
                "range_idr": {
                    "min": tier_data["range"][0],
                    "max": tier_data["range"][1] if tier_data["range"][1] != float('inf') else "unlimited"
                },
                "total_stocks": len(stocks),
                "stocks": stocks
            }
            
            return [TextContent(
                type="text",
                text=json.dumps(result, indent=2)
            )]

        elif name == "filter_by_sector":
            sector = arguments["sector"]
            sub_sector = arguments.get("sub_sector")
            stocks = get_stocks_by_sector(sector, sub_sector)
            
            sector_data = SECTOR_CLASSIFICATION[sector.upper()]
            
            result = {
                "sector": sector,
                "sub_sector": sub_sector if sub_sector else "ALL",
                "description": sector_data["description"],
                "total_stocks": len(stocks),
                "stocks": stocks
            }
            
            if not sub_sector and "sub_sectors" in sector_data:
                result["available_sub_sectors"] = list(sector_data["sub_sectors"].keys())
            
            return [TextContent(
                type="text",
                text=json.dumps(result, indent=2)
            )]

        elif name == "filter_by_commodity":
            commodity = arguments["commodity"]
            exposure_type = arguments.get("exposure_type", "ALL")
            
            if exposure_type.upper() == "ALL":
                stocks = get_stocks_by_commodity(commodity, None)
            else:
                stocks = get_stocks_by_commodity(commodity, exposure_type)
            
            commodity_data = COMMODITY_CLASSIFICATION[commodity.upper()]
            
            result = {
                "commodity": commodity,
                "exposure_type": exposure_type,
                "description": commodity_data["description"],
                "price_reference": commodity_data["price_reference"],
                "sensitivity": commodity_data.get("sensitivity", "N/A"),
                "export_oriented": commodity_data.get("export_oriented", False),
                "total_stocks": len(stocks),
                "stocks": stocks
            }
            
            if exposure_type.upper() == "ALL":
                result["stocks_by_exposure"] = commodity_data["stocks"]
            
            return [TextContent(
                type="text",
                text=json.dumps(result, indent=2)
            )]

        elif name == "get_commodity_overview":
            overview = {}
            
            for commodity, data in COMMODITY_CLASSIFICATION.items():
                all_stocks = []
                for stock_list in data["stocks"].values():
                    all_stocks.extend(stock_list)
                
                overview[commodity] = {
                    "description": data["description"],
                    "price_reference": data["price_reference"],
                    "sensitivity": data.get("sensitivity", "N/A"),
                    "export_oriented": data.get("export_oriented", False),
                    "exposure_types": list(data["stocks"].keys()),
                    "total_exposed_stocks": len(set(all_stocks)),
                    "stocks_by_type": data["stocks"]
                }
            
            result = {
                "total_commodities": len(overview),
                "commodities": overview,
                "summary": {
                    "most_stocks": max(overview.items(), key=lambda x: x[1]["total_exposed_stocks"])[0],
                    "high_sensitivity_commodities": [k for k, v in overview.items() if v["sensitivity"] == "VERY_HIGH"],
                    "export_oriented_commodities": [k for k, v in overview.items() if v["export_oriented"]]
                }
            }
            
            return [TextContent(
                type="text",
                text=json.dumps(result, indent=2)
            )]

        elif name == "screen_by_segments":
            board = arguments.get("board", "ALL")
            market_cap_tier = arguments.get("market_cap_tier", "ALL")
            sector = arguments.get("sector")
            commodity = arguments.get("commodity")
            min_fundamental = arguments.get("min_fundamental_score", 50)
            min_technical = arguments.get("min_technical_score", 50)
            timeframe = arguments.get("timeframe", "1week")
            limit = arguments.get("limit", 10)
            
            # Start with all stocks from segmentation filters
            filtered_stocks = set()
            
            # Apply board filter
            if board.upper() != "ALL":
                filtered_stocks = set(get_stocks_by_board(board))
            
            # Apply market cap filter
            if market_cap_tier.upper() != "ALL":
                cap_stocks = set(get_stocks_by_market_cap(market_cap_tier))
                if filtered_stocks:
                    filtered_stocks = filtered_stocks.intersection(cap_stocks)
                else:
                    filtered_stocks = cap_stocks
            
            # Apply sector filter
            if sector:
                sector_stocks = set(get_stocks_by_sector(sector))
                if filtered_stocks:
                    filtered_stocks = filtered_stocks.intersection(sector_stocks)
                else:
                    filtered_stocks = sector_stocks
            
            # Apply commodity filter
            if commodity:
                commodity_stocks = set(get_stocks_by_commodity(commodity, None))
                if filtered_stocks:
                    filtered_stocks = filtered_stocks.intersection(commodity_stocks)
                else:
                    filtered_stocks = commodity_stocks
            
            # If no filters applied, use LQ45+IDX30
            if not filtered_stocks:
                filtered_stocks = set(get_all_idx_stocks(None))
            
            stock_list = list(filtered_stocks)
            
            logger.info(f"Screening {len(stock_list)} stocks from segmentation filters...")
            
            # Run screening with fundamental and technical analysis
            top_stocks = screen_stocks(
                stock_list=stock_list,
                min_fundamental_score=min_fundamental,
                min_technical_score=min_technical,
                min_combined_score=60,
                timeframe=timeframe,
                limit=limit
            )
            
            result = {
                "screening_filters": {
                    "board": board,
                    "market_cap_tier": market_cap_tier,
                    "sector": sector if sector else "ALL",
                    "commodity": commodity if commodity else "ALL",
                    "min_fundamental_score": min_fundamental,
                    "min_technical_score": min_technical,
                    "timeframe": timeframe
                },
                "stocks_in_segment": len(stock_list),
                "stocks_passed_quality_filters": len(top_stocks),
                "top_recommendations": top_stocks,
                "timestamp": datetime.now().isoformat()
            }
            
            return [TextContent(
                type="text",
                text=json.dumps(result, indent=2)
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
        logger.info("Indonesian Stock Analysis MCP Server V2 (with Market Segmentation) starting...")
        await app.run(
            read_stream,
            write_stream,
            app.create_initialization_options()
        )


if __name__ == "__main__":
    import asyncio
    asyncio.run(main())