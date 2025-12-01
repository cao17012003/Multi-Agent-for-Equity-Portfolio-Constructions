"""
Alpha Vantage Data Feed Integration
- Historical data
- Intraday data (5-15 phút)
- No WebSocket needed
"""
import os
import pandas as pd
from pathlib import Path
from typing import Optional
import logging
import time

logging.basicConfig(level=logging.INFO)
logger = logging.getLogger(__name__)

try:
    import requests
except ImportError:
    requests = None
    logger.warning("⚠️ requests library not available")

# Alpha Vantage API key
ALPHA_VANTAGE_API_KEY = os.getenv("ALPHA_VANTAGE_API_KEY")
ALPHA_VANTAGE_BASE_URL = "https://www.alphavantage.co/query"

def fetch_vn_stock_from_alpha_vantage(ticker: str, start_date: str, end_date: str) -> pd.DataFrame:
    """
    Fetch VN stock data from Alpha Vantage
    
    Note: Alpha Vantage chủ yếu hỗ trợ US stocks. 
    Đối với VN stocks, sẽ cần dùng vnstock như fallback hoặc tìm API khác.
    """
    if not ALPHA_VANTAGE_API_KEY:
        logger.warning("⚠️ ALPHA_VANTAGE_API_KEY not found, will use vnstock fallback")
        return None
    
    if not requests:
        logger.warning("⚠️ requests library not found")
        return None
    
    try:
        # Alpha Vantage TIME_SERIES_DAILY endpoint
        params = {
            "function": "TIME_SERIES_DAILY",
            "symbol": ticker,
            "apikey": ALPHA_VANTAGE_API_KEY,
            "outputsize": "full",
            "datatype": "json"
        }
        
        response = requests.get(ALPHA_VANTAGE_BASE_URL, params=params, timeout=30)
        
        if response.status_code != 200:
            logger.error(f"❌ Alpha Vantage API error: {response.status_code}")
            return None
        
        data = response.json()
        
        # Check for errors
        if "Error Message" in data:
            logger.error(f"❌ Alpha Vantage error: {data['Error Message']}")
            return None
        
        if "Note" in data:
            logger.warning(f"⚠️ Alpha Vantage: {data['Note']}")
            return None
        
        if "Time Series (Daily)" not in data:
            logger.warning(f"⚠️ Alpha Vantage: No time series data for {ticker}")
            return None
        
        # Parse time series data
        time_series = data["Time Series (Daily)"]
        
        # Convert to DataFrame
        df_data = []
        for date_str, values in time_series.items():
            df_data.append({
                "Date": pd.to_datetime(date_str),
                "Open": float(values["1. open"]),
                "High": float(values["2. high"]),
                "Low": float(values["3. low"]),
                "Close": float(values["4. close"]),
                "Adj Close": float(values["4. close"]),  # Alpha Vantage doesn't provide adjusted close
                "Volume": int(values["5. volume"])
            })
        
        df = pd.DataFrame(df_data)
        df.set_index("Date", inplace=True)
        df.sort_index(inplace=True)
        
        # Filter by date range
        start = pd.to_datetime(start_date)
        end = pd.to_datetime(end_date)
        df = df[(df.index >= start) & (df.index <= end)]
        
        # Rename columns to match expected format
        df.columns = ["Open", "High", "Low", "Close", "Adj Close", "Volume"]
        
        # Rate limiting: Alpha Vantage free tier allows 5 calls/minute
        time.sleep(12)  # Wait 12 seconds between calls to avoid rate limit
        
        logger.info(f"✅ Fetched {len(df)} data points from Alpha Vantage for {ticker}")
        return df
        
    except Exception as e:
        logger.error(f"❌ Alpha Vantage fetch error for {ticker}: {e}")
        return None

