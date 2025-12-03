"""
Base Adapter Interface
======================

Defines the abstract interface that all stock data adapters must implement.
"""

from abc import ABC, abstractmethod
from typing import Optional, Dict, Any
from enum import Enum
import pandas as pd


class AdapterStatus(Enum):
    """Status of an adapter"""
    AVAILABLE = "available"
    UNAVAILABLE = "unavailable"
    CIRCUIT_OPEN = "circuit_open"  # Too many failures, temporarily disabled
    RATE_LIMITED = "rate_limited"


class AdapterError(Exception):
    """Base exception for all adapter errors"""
    pass


class DataUnavailableError(AdapterError):
    """Data is not available from this source"""
    pass


class APITimeoutError(AdapterError):
    """API request timed out"""
    pass


class RateLimitError(AdapterError):
    """API rate limit exceeded"""
    pass


class IStockDataAdapter(ABC):
    """
    Base interface for stock data providers.

    All concrete adapters must implement this interface to ensure consistent
    behavior across different data sources.

    Design Principles:
    - Return None instead of raising exceptions for missing data
    - Log errors but handle them gracefully
    - Normalize data to standard format
    - Include metadata about source and quality
    """

    def __init__(self, name: str):
        self.name = name
        self._status = AdapterStatus.UNAVAILABLE

    @abstractmethod
    def get_price_history(
        self,
        ticker: str,
        start: str,
        end: str,
        interval: str = "1D"
    ) -> Optional[pd.DataFrame]:
        """
        Fetch historical price data.

        Args:
            ticker: Stock ticker symbol (e.g., "FPT", "AAPL")
            start: Start date (YYYY-MM-DD)
            end: End date (YYYY-MM-DD)
            interval: Data interval (1D, 1W, 1M)

        Returns:
            DataFrame with columns: Open, High, Low, Close, Adj Close, Volume
            Index: DatetimeIndex
            Returns None if data unavailable

        Example:
            ```python
            df = adapter.get_price_history("FPT", "2024-01-01", "2024-12-31")
            if df is not None:
                print(df[["Close", "Volume"]].head())
            ```
        """
        pass

    @abstractmethod
    def get_balance_sheet(
        self,
        ticker: str,
        period: str = "annual",
        lang: str = "vi"
    ) -> Optional[pd.DataFrame]:
        """
        Fetch balance sheet data.

        Args:
            ticker: Stock ticker symbol
            period: "annual" or "quarterly"
            lang: Language for column names ("vi" or "en")

        Returns:
            DataFrame with financial data (assets, liabilities, equity)
            Returns None if data unavailable
        """
        pass

    @abstractmethod
    def get_income_statement(
        self,
        ticker: str,
        period: str = "annual",
        lang: str = "vi"
    ) -> Optional[pd.DataFrame]:
        """
        Fetch income statement data.

        Args:
            ticker: Stock ticker symbol
            period: "annual" or "quarterly"
            lang: Language for column names ("vi" or "en")

        Returns:
            DataFrame with revenue, profit metrics
            Returns None if data unavailable
        """
        pass

    @abstractmethod
    def get_cash_flow(
        self,
        ticker: str,
        period: str = "annual",
        lang: str = "vi"
    ) -> Optional[pd.DataFrame]:
        """
        Fetch cash flow statement data.

        Args:
            ticker: Stock ticker symbol
            period: "annual" or "quarterly"
            lang: Language for column names ("vi" or "en")

        Returns:
            DataFrame with operating/investing/financing cash flows
            Returns None if data unavailable
        """
        pass

    @abstractmethod
    def get_ratios(
        self,
        ticker: str,
        period: str = "annual"
    ) -> Optional[pd.DataFrame]:
        """
        Fetch financial ratios.

        Args:
            ticker: Stock ticker symbol
            period: "annual" or "quarterly"

        Returns:
            DataFrame with ROE, ROA, P/E, debt ratios, etc.
            Returns None if data unavailable
        """
        pass

    @abstractmethod
    def is_available(self) -> bool:
        """
        Check if adapter is currently available.

        Returns:
            True if adapter can be used, False otherwise
        """
        pass

    @abstractmethod
    def get_health(self) -> Dict[str, Any]:
        """
        Get health metrics for monitoring.

        Returns:
            Dictionary with:
            - status: AdapterStatus enum value
            - success_rate: % of successful requests
            - avg_latency_ms: Average response time
            - last_error: Last error message (if any)
            - consecutive_failures: Number of consecutive failures
        """
        pass

    def normalize_price_data(self, df: pd.DataFrame) -> pd.DataFrame:
        """
        Normalize price data to standard format.

        Ensures consistent column names and data types across all adapters.
        """
        if df is None or df.empty:
            return df

        # Standard column mapping
        column_map = {
            "time": None,  # Should be index
            "open": "Open",
            "high": "High",
            "low": "Low",
            "close": "Close",
            "volume": "Volume",
            "adj close": "Adj Close",
        }

        # Apply case-insensitive mapping
        df_normalized = df.copy()
        cols_lower = {col.lower(): col for col in df_normalized.columns}

        for old_name, new_name in column_map.items():
            if old_name in cols_lower:
                if new_name:  # Rename
                    df_normalized.rename(
                        columns={cols_lower[old_name]: new_name}, inplace=True
                    )

        # Ensure Adj Close exists
        if "Adj Close" not in df_normalized.columns and "Close" in df_normalized.columns:
            df_normalized["Adj Close"] = df_normalized["Close"]

        # Ensure DatetimeIndex
        if "time" in [col.lower() for col in df_normalized.columns]:
            time_col = [col for col in df_normalized.columns if col.lower() == "time"][0]
            df_normalized[time_col] = pd.to_datetime(df_normalized[time_col])
            df_normalized.set_index(time_col, inplace=True)

        # Ensure numeric types
        numeric_cols = ["Open", "High", "Low", "Close", "Adj Close", "Volume"]
        for col in numeric_cols:
            if col in df_normalized.columns:
                df_normalized[col] = pd.to_numeric(df_normalized[col], errors="coerce")

        return df_normalized

    def __repr__(self) -> str:
        return f"<{self.__class__.__name__}(name='{self.name}', status={self._status.value})>"
