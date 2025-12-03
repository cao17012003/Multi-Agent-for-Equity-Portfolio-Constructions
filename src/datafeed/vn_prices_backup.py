"""
VN Stock Price Data Feed
- Primary: vnstock Quote class (recommended approach, source='VCI')
- For US stocks: yfinance (free, no API key needed)
- Fallback: vnstock3, vnstock legacy, Alpha Vantage (if API key available)
- Historical + Intraday data

The implementation follows vnstock documentation:
- Uses Quote(symbol='TICKER', source='VCI') for VN stocks
- Calls quote.history(start, end, interval='1D', to_df=True)
- Returns DataFrame with columns: time, open, high, low, close, volume
"""

from __future__ import annotations

import logging
import re
from pathlib import Path

import pandas as pd

logger = logging.getLogger(__name__)

# Try yfinance for US stocks
try:
    import yfinance as yf

    YFINANCE_AVAILABLE = True
except Exception:
    yf = None
    YFINANCE_AVAILABLE = False

# Try vnstock Quote class (recommended approach from documentation)
# Note: Quote class may not be available in legacy vnstock
try:
    from vnstock import Quote

    VNSTOCK_QUOTE_AVAILABLE = True
    logger.info("✅ vnstock Quote class loaded successfully")
except ImportError as e:
    Quote = None
    VNSTOCK_QUOTE_AVAILABLE = False
    logger.debug(f"⚠️ vnstock Quote class not available: {e}")
except Exception as e:
    Quote = None
    VNSTOCK_QUOTE_AVAILABLE = False
    logger.warning(f"⚠️ vnstock Quote import error: {e}")

# Try vnstock3 (new generation), then fall back to vnstock legacy
try:
    from vnstock3 import Vnstock as Vnstock3

    VNSTOCK3_AVAILABLE = True
    logger.info("✅ vnstock3 module loaded successfully")
except ImportError as e:
    Vnstock3 = None
    VNSTOCK3_AVAILABLE = False
    logger.debug(f"⚠️ vnstock3 not available: {e} (requires Python >= 3.10)")
except Exception as e:
    Vnstock3 = None
    VNSTOCK3_AVAILABLE = False
    logger.warning(f"⚠️ vnstock3 import error: {e}")

try:
    from vnstock import Vnstock as VnstockLegacy

    VNSTOCK_LEGACY_AVAILABLE = True
    logger.info("✅ vnstock legacy Vnstock class loaded successfully")
except ImportError as e:
    VnstockLegacy = None
    VNSTOCK_LEGACY_AVAILABLE = False
    logger.debug(f"⚠️ vnstock legacy Vnstock class not available: {e}")
except Exception as e:
    VnstockLegacy = None
    VNSTOCK_LEGACY_AVAILABLE = False
    logger.warning(f"⚠️ vnstock legacy import error: {e}")

try:
    from .alpha_vantage import ALPHA_VANTAGE_API_KEY, fetch_vn_stock_from_alpha_vantage

    ALPHA_VANTAGE_AVAILABLE = True
except Exception:
    ALPHA_VANTAGE_AVAILABLE = False

PRICES_DIR = Path("./data/prices")
PRICES_DIR.mkdir(parents=True, exist_ok=True)


def _store_in_database(ticker: str, df: pd.DataFrame) -> bool:
    """Lưu dữ liệu vào PostgreSQL database (optional, nếu có kết nối)"""
    try:
        import psycopg2

        # Thử kết nối database (có thể không có trong môi trường không Docker)
        try:
            db_conn = psycopg2.connect(
                host="postgres",  # Docker service name
                port=5432,
                database="autogen_db",
                user="autogen_user",
                password="autogen_pass",
            )
        except:
            # Fallback to localhost
            try:
                db_conn = psycopg2.connect(
                    host="localhost",
                    port=5432,
                    database="autogen_db",
                    user="autogen_user",
                    password="autogen_pass",
                )
            except:
                # Không có database connection, skip
                logger.debug(
                    f"⚠️ Database not available, skipping database save for {ticker}"
                )
                return False

        cursor = db_conn.cursor()

        # Ensure table exists
        cursor.execute("""
            CREATE TABLE IF NOT EXISTS price_data (
                id SERIAL PRIMARY KEY,
                ticker VARCHAR(10) NOT NULL,
                date DATE NOT NULL,
                open_price DECIMAL(12,4),
                high_price DECIMAL(12,4),
                low_price DECIMAL(12,4),
                close_price DECIMAL(12,4),
                volume BIGINT,
                adj_close DECIMAL(12,4),
                created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
                UNIQUE(ticker, date)
            );
        """)

        # Insert data với ON CONFLICT UPDATE
        insert_sql = """
            INSERT INTO price_data (ticker, date, open_price, high_price, low_price, close_price, volume, adj_close)
            VALUES (%s, %s, %s, %s, %s, %s, %s, %s)
            ON CONFLICT (ticker, date) DO UPDATE SET
                open_price = EXCLUDED.open_price,
                high_price = EXCLUDED.high_price,
                low_price = EXCLUDED.low_price,
                close_price = EXCLUDED.close_price,
                volume = EXCLUDED.volume,
                adj_close = EXCLUDED.adj_close,
                created_at = CURRENT_TIMESTAMP
        """

        inserted_count = 0
        for index, row in df.iterrows():
            try:

                def _f(v):
                    return float(v) if v is not None and v == v else None

                def _i(v):
                    try:
                        return int(v)
                    except Exception:
                        return None

                cursor.execute(
                    insert_sql,
                    (
                        ticker,
                        index.strftime("%Y-%m-%d")
                        if hasattr(index, "strftime")
                        else str(index),
                        _f(row.get("Open")),
                        _f(row.get("High")),
                        _f(row.get("Low")),
                        _f(row.get("Close")),
                        _i(row.get("Volume")),
                        _f(row.get("Adj Close")),
                    ),
                )
                inserted_count += 1
            except Exception as e:
                logger.debug(f"Error inserting row for {ticker} on {index}: {e}")
                continue

        db_conn.commit()
        cursor.close()
        db_conn.close()

        if inserted_count > 0:
            logger.info(
                f"✅ Stored {inserted_count} price records in database for {ticker}"
            )
            return True
        return False

    except Exception as e:
        logger.debug(f"⚠️ Failed to store in database for {ticker}: {e}")
        return False


def _validate_and_save(
    df: pd.DataFrame,
    ticker: str,
    source: str,
    merge: bool = True,
    save_to_db: bool = True,
) -> pd.DataFrame:
    """Validate basic data quality and save parquet + sidecar metadata JSON + database.

    - Ensure required columns
    - Drop invalid rows (Close <= 0, Volume < 0)
    - Drop rows with NaN in core columns
    - Merge with existing data if merge=True (default), otherwise overwrite
    - Write parquet and a `{ticker}.meta.json` with basic provenance
    - Optionally save to PostgreSQL database (if save_to_db=True and connection available)
    """
    if df is None or df.empty:
        logger.warning(f"⚠️ Empty dataframe for {ticker} from {source}")
        return df

    required_cols = ["Open", "High", "Low", "Close", "Adj Close", "Volume"]
    for col in required_cols:
        if col not in df.columns:
            logger.warning(
                f"⚠️ Missing column {col} for {ticker}, using Close as fallback"
            )
            df[col] = df.get("Close", 0)

    # Basic filters
    before = len(df)
    df = df[(df["Close"] > 0)]
    if "Volume" in df.columns:
        df = df[(df["Volume"] >= 0)]
    df = df.dropna(subset=["Open", "High", "Low", "Close"])
    after = len(df)
    if after < before:
        logger.info(
            f"🧹 Filtered {before - after} invalid rows for {ticker} ({source})"
        )

    if df.empty:
        logger.warning(f"⚠️ All rows filtered out for {ticker} ({source})")
        return df

    # Prepare output dataframe
    df = df[["Open", "High", "Low", "Close", "Adj Close", "Volume"]]
    df.sort_index(inplace=True)

    # Merge with existing data if merge=True and file exists
    out_path = PRICES_DIR / f"{ticker}.parquet"
    if merge and out_path.exists():
        try:
            existing_df = pd.read_parquet(out_path)
            if not existing_df.empty:
                # Combine and remove duplicates (keep latest)
                combined_df = pd.concat([existing_df, df])
                # Remove duplicates by index (date), keeping the last occurrence (newest data)
                combined_df = combined_df[~combined_df.index.duplicated(keep="last")]
                combined_df.sort_index(inplace=True)
                df = combined_df
                logger.info(
                    f"🔄 Merged new data with existing data for {ticker}: {len(existing_df)} existing + {len(df) - len(existing_df)} new = {len(df)} total"
                )
        except Exception as e:
            logger.warning(
                f"⚠️ Failed to merge existing data for {ticker}: {e}, overwriting instead"
            )

    # Persist parquet
    df.to_parquet(out_path)
    logger.info(f"💾 Saved {len(df)} records to parquet for {ticker}")

    # Save to database (optional, nếu có kết nối)
    if save_to_db:
        _store_in_database(ticker, df)

    # Sidecar metadata
    try:
        import datetime
        import json

        meta = {
            "ticker": ticker,
            "source": source,
            "rows": int(len(df)),
            "start": str(df.index.min()),
            "end": str(df.index.max()),
            "saved_at": datetime.datetime.utcnow().isoformat() + "Z",
            "merged": merge,
        }
        (PRICES_DIR / f"{ticker}.meta.json").write_text(
            json.dumps(meta, ensure_ascii=False, indent=2)
        )
    except Exception as e:
        logger.debug(f"Meta write failed for {ticker}: {e}")

    return df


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
        # Common VN tickers are typically 3 letters: FPT, CMG, ELC, DGW, PET, etc.
        common_vn = [
            "FPT",
            "CMG",
            "ELC",
            "DGW",
            "PET",
            "CTR",
            "VGI",
            "VMS",
            "FOX",
            "VTP",
        ]
        if ticker.upper() not in common_vn:
            return True
    return False


def fetch_us_prices_yfinance(ticker: str, start: str, end: str) -> pd.DataFrame:
    """Fetch US stock prices using yfinance"""
    if not YFINANCE_AVAILABLE:
        return None

    try:
        logger.info(f"📊 Fetching {ticker} from yfinance...")
        stock = yf.Ticker(ticker)
        df = stock.history(start=start, end=end)

        if df is not None and not df.empty:
            # Rename columns to standard format
            df = df.rename(
                columns={
                    "Open": "Open",
                    "High": "High",
                    "Low": "Low",
                    "Close": "Close",
                    "Adj Close": "Adj Close",
                    "Volume": "Volume",
                }
            )

            # Ensure all required columns exist
            required_cols = ["Open", "High", "Low", "Close", "Volume"]
            for col in required_cols:
                if col not in df.columns:
                    logger.warning(f"⚠️ Missing column {col} for {ticker}, using Close")
                    df[col] = df.get("Close", 0)

            # Add Adj Close if missing
            if "Adj Close" not in df.columns:
                df["Adj Close"] = df["Close"]

            # Select only required columns
            df = df[["Open", "High", "Low", "Close", "Adj Close", "Volume"]]

            # Validate & Save
            df = _validate_and_save(df, ticker, source="yfinance")
            if df is not None and not df.empty:
                logger.info(
                    f"✅ Fetched {len(df)} data points from yfinance for {ticker}"
                )
                return df
            return None
        else:
            logger.warning(f"⚠️ yfinance returned empty data for {ticker}")
            return None
    except Exception as e:
        logger.warning(f"⚠️ yfinance failed for {ticker}: {e}")
        return None


def fetch_vn_prices(ticker: str, start: str, end: str) -> pd.DataFrame:
    """
    Fetch stock prices with fallback logic

    For US stocks: yfinance (free, no API key needed)
    For VN stocks: vnstock (for VN stocks like VNM, HPG, VCB)
    Fallback: Alpha Vantage (if API key available)
    """
    # Try yfinance first for US stocks
    if is_us_ticker(ticker) and YFINANCE_AVAILABLE:
        df = fetch_us_prices_yfinance(ticker, start, end)
        if df is not None and not df.empty:
            return df

    # Try vnstock Quote class first (recommended approach from documentation)
    if VNSTOCK_QUOTE_AVAILABLE:
        try:
            logger.info(f"📊 Fetching {ticker} from vnstock Quote (VCI source)...")
            # Khởi tạo Quote với source='VCI' (khuyến nghị từ tài liệu)
            quote = Quote(symbol=ticker, source="VCI")

            # Lấy dữ liệu lịch sử giá với interval='1D' (daily)
            df = quote.history(start=start, end=end, interval="1D", to_df=True)

            if df is not None and not df.empty:
                # Chuẩn hóa format OHLCV
                out = df.copy()

                # Xử lý cột time nếu có
                if "time" in df.columns:
                    out.index = pd.to_datetime(df["time"])
                    out = out.drop(columns=["time"], errors="ignore")
                elif df.index.name == "time":
                    out.index = pd.to_datetime(out.index)
                elif not isinstance(df.index, pd.DatetimeIndex):
                    # Nếu index không phải DatetimeIndex, thử convert
                    try:
                        out.index = pd.to_datetime(out.index)
                    except (ValueError, TypeError):
                        pass

                # Rename columns to standard format (vnstock trả về lowercase)
                column_mapping = {
                    "open": "Open",
                    "high": "High",
                    "low": "Low",
                    "close": "Close",
                    "volume": "Volume",
                    "Open": "Open",
                    "High": "High",
                    "Low": "Low",
                    "Close": "Close",
                    "Volume": "Volume",
                }

                out = out.rename(columns=column_mapping)

                # Ensure all required columns exist
                required_cols = ["Open", "High", "Low", "Close", "Volume"]
                for col in required_cols:
                    if col not in out.columns:
                        logger.warning(
                            f"⚠️ Missing column {col} for {ticker}, using Close"
                        )
                        out[col] = out.get("Close", 0)

                # Add Adj Close if missing (vnstock không có Adj Close, dùng Close)
                if "Adj Close" not in out.columns:
                    out["Adj Close"] = out["Close"]

                # Select only required columns
                out = out[["Open", "High", "Low", "Close", "Adj Close", "Volume"]]

                # Sort by date
                out.sort_index(inplace=True)

                # Validate & Save
                out = _validate_and_save(out, ticker, source="vnstock_quote_vci")
                if out is not None and not out.empty:
                    logger.info(
                        f"✅ Fetched {len(out)} data points from vnstock Quote (VCI) for {ticker}"
                    )
                    return out
                return None
            else:
                logger.warning(f"⚠️ vnstock Quote returned empty data for {ticker}")
        except Exception as e:
            logger.warning(f"⚠️ vnstock Quote failed for {ticker}: {e}")
            # Fall through to try other methods

    # Try vnstock3 (new generation) as fallback
    if VNSTOCK3_AVAILABLE:
        try:
            logger.info(f"📊 Fetching {ticker} from vnstock3...")
            api = Vnstock3()
            stock_api = api.stock(symbol=ticker)

            # Lấy dữ liệu lịch sử giá
            df = stock_api.quote.history(start=start, end=end, interval="1D")

            if df is not None and not df.empty:
                # Chuẩn hóa format OHLCV
                out = df.copy()
                if "time" in df.columns:
                    out.index = pd.to_datetime(df["time"])
                elif df.index.name == "time":
                    out.index = pd.to_datetime(out.index)

                # Rename columns to standard format
                column_mapping = {
                    "open": "Open",
                    "high": "High",
                    "low": "Low",
                    "close": "Close",
                    "volume": "Volume",
                    "Open": "Open",
                    "High": "High",
                    "Low": "Low",
                    "Close": "Close",
                    "Volume": "Volume",
                }

                out = out.rename(columns=column_mapping)

                # Ensure all required columns exist
                required_cols = ["Open", "High", "Low", "Close", "Volume"]
                for col in required_cols:
                    if col not in out.columns:
                        logger.warning(
                            f"⚠️ Missing column {col} for {ticker}, using Close"
                        )
                        out[col] = out.get("Close", 0)

                # Add Adj Close if missing
                if "Adj Close" not in out.columns:
                    out["Adj Close"] = out["Close"]

                # Select only required columns
                out = out[["Open", "High", "Low", "Close", "Adj Close", "Volume"]]

                # Sort by date
                out.sort_index(inplace=True)

                # Validate & Save
                out = _validate_and_save(out, ticker, source="vnstock3")
                if out is not None and not out.empty:
                    logger.info(
                        f"✅ Fetched {len(out)} data points from vnstock3 for {ticker}"
                    )
                    return out
                return None
            else:
                logger.warning(f"⚠️ vnstock3 returned empty data for {ticker}")
        except Exception as e:
            logger.warning(f"⚠️ vnstock3 failed for {ticker}: {e}")

    # Fallback to vnstock legacy
    if VNSTOCK_LEGACY_AVAILABLE:
        try:
            logger.info(f"📊 Trying vnstock (legacy) for {ticker}...")
            api = VnstockLegacy()
            stock_api = api.stock(symbol=ticker)
            df = stock_api.quote.history(start=start, end=end, interval="1D")
            if df is not None and not df.empty:
                out = df.copy()
                if "time" in df.columns:
                    out.index = pd.to_datetime(df["time"])
                elif df.index.name == "time":
                    out.index = pd.to_datetime(out.index)

                column_mapping = {
                    "open": "Open",
                    "high": "High",
                    "low": "Low",
                    "close": "Close",
                    "volume": "Volume",
                    "Open": "Open",
                    "High": "High",
                    "Low": "Low",
                    "Close": "Close",
                    "Volume": "Volume",
                }
                out = out.rename(columns=column_mapping)
                required_cols = ["Open", "High", "Low", "Close", "Volume"]
                for col in required_cols:
                    if col not in out.columns:
                        logger.warning(
                            f"⚠️ Missing column {col} for {ticker}, using Close"
                        )
                        out[col] = out.get("Close", 0)
                if "Adj Close" not in out.columns:
                    out["Adj Close"] = out["Close"]
                out = _validate_and_save(out, ticker, source="vnstock_legacy")
                if out is not None and not out.empty:
                    logger.info(
                        f"✅ Fetched {len(out)} data points from vnstock legacy for {ticker}"
                    )
                    return out
                return None
        except Exception as e:
            logger.warning(f"⚠️ vnstock legacy failed for {ticker}: {e}")

    # Fallback to Alpha Vantage (if available and API key exists)
    if ALPHA_VANTAGE_AVAILABLE and ALPHA_VANTAGE_API_KEY:
        try:
            logger.info(f"📊 Trying Alpha Vantage for {ticker}...")
            df = fetch_vn_stock_from_alpha_vantage(ticker, start, end)
            if df is not None and not df.empty:
                df = _validate_and_save(df, ticker, source="alpha_vantage")
                if df is not None and not df.empty:
                    return df
                return None
        except Exception as e:
            logger.warning(f"⚠️ Alpha Vantage failed for {ticker}: {e}")

    # Both failed
    error_msg = f"No price data available for {ticker} from any source"
    logger.error(f"❌ {error_msg}")
    raise ValueError(error_msg)
