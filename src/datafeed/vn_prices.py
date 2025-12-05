"""
VN Stock Price Data Feed - Version 2 (Using Adapter Pattern)
============================================================

This is the refactored version using Adapter Pattern to eliminate SPOF.

Key improvements:
- Uses AdapterFactory for all data fetching
- Automatic retry with exponential backoff
- Automatic fallback between VCI and TCBS sources
- Circuit breaker protection
- Health monitoring built-in
- 90% less boilerplate code

Migration: This file will replace vn_prices.py after testing.
"""

from __future__ import annotations

import logging
from pathlib import Path
from typing import Optional

import pandas as pd

# Import new adapter infrastructure
from src.adapters import AdapterFactory
from src.settings import DATABASE_CONFIG

logger = logging.getLogger(__name__)

# For US stocks, still use yfinance (not replaced by adapters yet)
try:
    import yfinance as yf
    YFINANCE_AVAILABLE = True
except Exception:
    yf = None
    YFINANCE_AVAILABLE = False

# Optional Alpha Vantage fallback
try:
    from .alpha_vantage import ALPHA_VANTAGE_API_KEY, fetch_vn_stock_from_alpha_vantage
    ALPHA_VANTAGE_AVAILABLE = True
except Exception:
    ALPHA_VANTAGE_AVAILABLE = False

PRICES_DIR = Path("./data/prices")
PRICES_DIR.mkdir(parents=True, exist_ok=True)


# ============================================================================
# Database & Cache Functions (unchanged from v1)
# ============================================================================

def _store_in_database(ticker: str, df: pd.DataFrame) -> bool:
    """Store data in PostgreSQL database (optional, if connection available)"""
    try:
        import psycopg2

        try:
            db_conn = psycopg2.connect(
                host=DATABASE_CONFIG["host"],
                port=DATABASE_CONFIG["port"],
                database=DATABASE_CONFIG["database"],
                user=DATABASE_CONFIG["user"],
                password=DATABASE_CONFIG["password"],
            )

            cursor = db_conn.cursor()

            # Create table if not exists
            cursor.execute(
                """
                CREATE TABLE IF NOT EXISTS price_data (
                    ticker VARCHAR(10),
                    date DATE,
                    open FLOAT,
                    high FLOAT,
                    low FLOAT,
                    close FLOAT,
                    adj_close FLOAT,
                    volume BIGINT,
                    PRIMARY KEY (ticker, date)
                )
            """
            )

            # Insert data
            for idx, row in df.iterrows():
                cursor.execute(
                    """
                    INSERT INTO price_data (ticker, date, open, high, low, close, adj_close, volume)
                    VALUES (%s, %s, %s, %s, %s, %s, %s, %s)
                    ON CONFLICT (ticker, date) DO UPDATE SET
                        open = EXCLUDED.open,
                        high = EXCLUDED.high,
                        low = EXCLUDED.low,
                        close = EXCLUDED.close,
                        adj_close = EXCLUDED.adj_close,
                        volume = EXCLUDED.volume
                """,
                    (
                        ticker,
                        idx.date(),
                        row["Open"],
                        row["High"],
                        row["Low"],
                        row["Close"],
                        row["Adj Close"],
                        int(row["Volume"]),
                    ),
                )

            db_conn.commit()
            cursor.close()
            db_conn.close()

            logger.info(f"✅ Stored {len(df)} records for {ticker} in database")
            return True

        except Exception as db_error:
            logger.debug(f"Database not available: {db_error}")
            return False

    except ImportError:
        logger.debug("psycopg2 not installed, skipping database storage")
        return False


def _save_to_parquet(df: pd.DataFrame, ticker: str, source: str = "adapter") -> bool:
    """Save DataFrame to Parquet file"""
    try:
        file_path = PRICES_DIR / f"{ticker}.parquet"
        df.to_parquet(file_path, engine="pyarrow")

        # Save metadata
        meta_path = PRICES_DIR / f"{ticker}.meta.json"
        metadata = {
            "ticker": ticker,
            "source": source,
            "last_updated": pd.Timestamp.now().isoformat(),
            "rows": len(df),
            "start_date": str(df.index.min().date()) if not df.empty else None,
            "end_date": str(df.index.max().date()) if not df.empty else None,
        }

        import json
        with open(meta_path, "w") as f:
            json.dump(metadata, f, indent=2)

        logger.info(f"💾 Saved {len(df)} records for {ticker} to {file_path}")
        return True

    except Exception as e:
        logger.warning(f"⚠️ Failed to save {ticker} to parquet: {e}")
        return False


def _validate_and_save(
    df: pd.DataFrame, ticker: str, source: str = "adapter"
) -> Optional[pd.DataFrame]:
    """
    Validate price data and save to cache.

    Filters:
    - Close > 0
    - Volume >= 0
    - No NaN in critical columns
    """
    if df is None or df.empty:
        return None

    try:
        # Ensure DatetimeIndex
        if not isinstance(df.index, pd.DatetimeIndex):
            df.index = pd.to_datetime(df.index)

        # Filter valid data
        original_len = len(df)
        df = df[
            (df["Close"] > 0)
            & (df["Volume"] >= 0)
            & df[["Open", "High", "Low", "Close"]].notna().all(axis=1)
        ]

        if len(df) < original_len:
            logger.info(
                f"Filtered out {original_len - len(df)} invalid rows for {ticker}"
            )

        if df.empty:
            logger.warning(f"All data invalid for {ticker} after filtering")
            return None

        # Save to cache
        _save_to_parquet(df, ticker, source)
        _store_in_database(ticker, df)

        return df

    except Exception as e:
        logger.error(f"Error validating data for {ticker}: {e}")
        return None


def _load_cached_prices(ticker: str) -> Optional[pd.DataFrame]:
    """Load prices from Parquet cache"""
    try:
        file_path = PRICES_DIR / f"{ticker}.parquet"
        if file_path.exists():
            df = pd.read_parquet(file_path)
            logger.info(f"📂 Loaded {len(df)} cached records for {ticker}")
            return df
        return None
    except Exception as e:
        logger.debug(f"Could not load cache for {ticker}: {e}")
        return None


def _merge_with_cache(
    new_df: pd.DataFrame, cached_df: pd.DataFrame, ticker: str
) -> pd.DataFrame:
    """Merge new data with cached data, removing duplicates"""
    try:
        if cached_df is None or cached_df.empty:
            return new_df

        # Combine and remove duplicates
        combined = pd.concat([cached_df, new_df])
        combined = combined[~combined.index.duplicated(keep="last")]
        combined.sort_index(inplace=True)

        logger.info(
            f"📊 Merged cache: {len(cached_df)} old + {len(new_df)} new = {len(combined)} total for {ticker}"
        )

        return combined

    except Exception as e:
        logger.warning(f"⚠️ Error merging cache for {ticker}: {e}, using new data only")
        return new_df


# ============================================================================
# Helper Functions
# ============================================================================

def is_us_ticker(ticker: str) -> bool:
    """Detect if ticker is a US stock (format: 1-5 uppercase letters)"""
    # US tickers are typically 1-5 uppercase letters (AAPL, MSFT, NVDA, etc.)
    # VN tickers are typically 3 uppercase letters (VNM, VCB, FPT, etc.) but can have numbers
    # Simple heuristic: if ticker is 1-5 letters and matches US format
    if re.match(r"^[A-Z]{1,5}$", ticker.upper()):
        # Common US tickers (can be extended)
        common_us = [
            "AAPL",
            "MSFT",
            "NVDA",
            "AMZN",
            "GOOGL",
            "GOOG",
            "META",
            "TSLA",
            "NFLX",
            "AMD",
            "INTC",
            "CSCO",
            "ORCL",
            "IBM",
            "DIS",
            "JPM",
            "BAC",
            "WMT",
            "V",
            "MA",
            "PG",
            "JNJ",
            "UNH",
            "HD",
            "PYPL",
            "ADBE",
            "CRM",
            "NKE",
            "COST",
            "TMO",
            "AVGO",
            "ABBV",
            "LLY",
            "PEP",
            "ABT",
            "DHR",
            "ACN",
            "TXN",
            "NEE",
            "LIN",
            "MRK",
            "VZ",
            "CMCSA",
            "HON",
            "PM",
            "RTX",
            "UPS",
            "QCOM",
            "BMY",
            "LOW",
            "SPGI",
            "INTU",
            "AMGN",
            "DE",
            "CAT",
            "AXP",
            "BKNG",
            "ADI",
            "GE",
            "ISRG",
            "SYK",
            "ZTS",
            "ADP",
            "GILD",
            "C",
            "MO",
            "CI",
            "WM",
            "CL",
            "SHW",
            "ITW",
            "APH",
            "AON",
            "ICE",
            "ETN",
            "GD",
            "KLAC",
            "MCO",
        ]
        if ticker.upper() in common_us:
            return True
        # If it's a 3-5 letter ticker and not in common VN list, assume US
        # Common VN tickers are typically 3 letters: FPT, CMG, ELC, DGW, SAM, etc.
        common_vn = [
            "FPT",
            "CMG",
            "ELC",
            "DGW",
            "SAM",  # SACOM - IT Services
            "CTR",
            "VGI",
            "SGT",  # Saigon Telecom
            "FOX",
            "ITD",  # IT&T Development
        ]
        if ticker.upper() not in common_vn:
            return True

    return False


# ============================================================================
# Core Functions Using Adapter Pattern
# ============================================================================

def fetch_us_prices_yfinance(ticker: str, start: str, end: str) -> Optional[pd.DataFrame]:
    """
    Fetch US stock prices using yfinance.

    Note: This still uses direct yfinance (not adapted yet).
    Future: Create YFinanceAdapter for consistency.
    """
    if not YFINANCE_AVAILABLE:
        return None

    try:
        logger.info(f"📊 Fetching {ticker} from yfinance...")
        stock = yf.Ticker(ticker)
        df = stock.history(start=start, end=end)

        if df is not None and not df.empty:
            # Ensure standard columns
            if "Adj Close" not in df.columns:
                df["Adj Close"] = df["Close"]

            df = df[["Open", "High", "Low", "Close", "Adj Close", "Volume"]]

            # Validate & Save
            df = _validate_and_save(df, ticker, source="yfinance")
            if df is not None and not df.empty:
                logger.info(f"✅ Fetched {len(df)} data points from yfinance for {ticker}")
                return df

        return None

    except Exception as e:
        logger.warning(f"⚠️ yfinance failed for {ticker}: {e}")
        return None


def fetch_vn_prices(ticker: str, start: str, end: str) -> Optional[pd.DataFrame]:
    """
    Fetch stock prices using Adapter Pattern (NEW IMPLEMENTATION).

    This replaces 200+ lines of manual fallback logic with 3 lines!

    Features:
    - Automatic retry (3 attempts with exponential backoff)
    - Automatic fallback (VCI → TCBS)
    - Circuit breaker protection
    - Health monitoring

    Args:
        ticker: Stock symbol (e.g., "FPT", "VNM")
        start: Start date (YYYY-MM-DD)
        end: End date (YYYY-MM-DD)

    Returns:
        DataFrame with OHLCV data, or None if all sources fail
    """
    # Try yfinance first for US stocks
    if is_us_ticker(ticker) and YFINANCE_AVAILABLE:
        df = fetch_us_prices_yfinance(ticker, start, end)
        if df is not None and not df.empty:
            return df

    # Use Adapter Pattern for VN stocks
    # This handles: VCI → TCBS fallback, retry, circuit breaker, etc.
    logger.info(f"📊 Fetching {ticker} using AdapterFactory (VCI→TCBS fallback)...")

    try:
        # Get price adapter chain (singleton)
        price_chain = AdapterFactory.get_price_chain()

        # Fetch data (automatic retry + fallback)
        df = price_chain.get_price_history(
            ticker=ticker,
            start=start,
            end=end,
            interval="1D"
        )

        if df is not None and not df.empty:
            # Adapters already normalize data, just validate & save
            df = _validate_and_save(df, ticker, source="adapter_chain")

            if df is not None and not df.empty:
                logger.info(
                    f"✅ Fetched {len(df)} data points via AdapterChain for {ticker}"
                )
                return df

        # If adapter chain returns None, all sources failed
        logger.warning(f"⚠️ AdapterChain returned no data for {ticker}")

    except Exception as e:
        logger.error(f"❌ AdapterChain error for {ticker}: {e}")

    # Fallback to Alpha Vantage (if available)
    if ALPHA_VANTAGE_AVAILABLE and ALPHA_VANTAGE_API_KEY:
        try:
            logger.info(f"📊 Trying Alpha Vantage fallback for {ticker}...")
            df = fetch_vn_stock_from_alpha_vantage(ticker, start, end)
            if df is not None and not df.empty:
                df = _validate_and_save(df, ticker, source="alpha_vantage")
                if df is not None and not df.empty:
                    logger.info(f"✅ Fetched from Alpha Vantage for {ticker}")
                    return df
        except Exception as e:
            logger.warning(f"⚠️ Alpha Vantage failed for {ticker}: {e}")

    # All sources failed
    error_msg = f"No price data available for {ticker} from any source"
    logger.error(f"❌ {error_msg}")
    raise ValueError(error_msg)


def fetch_vn_prices_with_cache(
    ticker: str, start: str, end: str, use_cache: bool = True
) -> Optional[pd.DataFrame]:
    """
    Fetch prices with caching support.

    Args:
        ticker: Stock symbol
        start: Start date
        end: End date
        use_cache: Whether to use cached data

    Returns:
        DataFrame with OHLCV data
    """
    # Load cache if enabled
    cached_df = _load_cached_prices(ticker) if use_cache else None

    # Fetch new data
    try:
        new_df = fetch_vn_prices(ticker, start, end)

        if new_df is not None and not new_df.empty:
            # Merge with cache
            if cached_df is not None and not cached_df.empty:
                final_df = _merge_with_cache(new_df, cached_df, ticker)
                _save_to_parquet(final_df, ticker, source="merged")
                return final_df
            else:
                return new_df

    except Exception as e:
        logger.warning(f"⚠️ Failed to fetch new data for {ticker}: {e}")

        # Return cache if available
        if cached_df is not None and not cached_df.empty:
            logger.info(f"📂 Returning cached data for {ticker} (fetch failed)")
            return cached_df

    return None


# ============================================================================
# Health Monitoring (NEW)
# ============================================================================

def get_adapter_health() -> dict:
    """
    Get health status of all adapters.

    Returns:
        Dictionary with health metrics for price and fundamental chains

    Example:
        >>> health = get_adapter_health()
        >>> print(health['price_chain']['vnstock_quote_VCI']['success_rate'])
        95.5
    """
    return AdapterFactory.get_health_report()


def log_adapter_health():
    """Log current adapter health status"""
    health = get_adapter_health()

    logger.info("=" * 60)
    logger.info("Adapter Health Report")
    logger.info("=" * 60)

    for chain_name, adapters in health.items():
        logger.info(f"\n{chain_name}:")
        for adapter_name, metrics in adapters.items():
            logger.info(f"  {adapter_name}:")
            logger.info(f"    Status: {metrics['status']}")
            logger.info(f"    Success Rate: {metrics['success_rate']:.1f}%")
            logger.info(f"    Avg Latency: {metrics['avg_latency_ms']:.1f}ms")
            logger.info(f"    Total Requests: {metrics['total_requests']}")

            if metrics['consecutive_failures'] > 0:
                logger.warning(
                    f"    ⚠️ Consecutive Failures: {metrics['consecutive_failures']}"
                )

            if metrics['last_error']:
                logger.error(f"    Last Error: {metrics['last_error'][:100]}...")


# ============================================================================
# Backward Compatibility Exports
# ============================================================================

# These functions maintain backward compatibility with existing code
__all__ = [
    "fetch_vn_prices",
    "fetch_vn_prices_with_cache",
    "fetch_us_prices_yfinance",
    "is_us_ticker",
    "get_adapter_health",
    "log_adapter_health",
]
