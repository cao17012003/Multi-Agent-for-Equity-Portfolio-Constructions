"""
Vnstock Finance Adapter
========================

Adapter for vnstock Finance API (fundamental data).
Handles balance sheet, income statement, cash flow, and ratios.
"""

import logging
import time
from typing import Optional, Dict, Any
import pandas as pd
import requests
from tenacity import (
    retry,
    stop_after_attempt,
    wait_exponential,
    retry_if_exception_type,
)

from .base import (
    IStockDataAdapter,
    AdapterStatus,
    DataUnavailableError,
    APITimeoutError,
)

logger = logging.getLogger(__name__)


class VnstockFinanceAdapter(IStockDataAdapter):
    """
    Adapter for vnstock Finance API.

    Supports both vnstock and vnstock3 with automatic fallback.
    """


    def __init__(
        self,
        source: str = "VCI",
        timeout_seconds: int = 30,
        max_retries: int = 3,
        circuit_breaker_threshold: int = 5,
        prefer_vnstock3: bool = True,
    ):
        super().__init__(name=f"vnstock_finance_{source}")
        self.source = source
        self.timeout_seconds = timeout_seconds
        self.max_retries = max_retries
        self.circuit_breaker_threshold = circuit_breaker_threshold

        # Metrics
        self._total_requests = 0
        self._successful_requests = 0
        self._failed_requests = 0
        self._consecutive_failures = 0
        self._last_error: Optional[str] = None
        self._latencies = []

        # Try to import Finance class (vnstock3 or vnstock)
        self.Finance = None
        self.legacy_fns = {}
        
        if prefer_vnstock3:
            try:
                from vnstock3 import Finance
                self.Finance = Finance
                self._vnstock_version = "vnstock3"
                logger.info(f"✅ {self.name} using vnstock3")
            except ImportError:
                logger.debug("vnstock3 not available, trying vnstock")

        if self.Finance is None:
            try:
                from vnstock import Finance
                self.Finance = Finance
                self._vnstock_version = "vnstock"
                logger.info(f"✅ {self.name} using vnstock")
            except ImportError:
                # Fallback to legacy functional API
                try:
                    from vnstock import financial_report, financial_ratio
                    self.legacy_fns = {
                        "financial_report": financial_report,
                        "financial_ratio": financial_ratio
                    }
                    self._vnstock_version = "legacy"
                    logger.info(f"✅ {self.name} using vnstock legacy (functional API)")
                except ImportError as e:
                    self._vnstock_version = None
                    logger.warning(f"⚠️ {self.name} unavailable: {e}")

        self._status = (
            AdapterStatus.AVAILABLE
            if (self.Finance is not None or self.legacy_fns)
            else AdapterStatus.UNAVAILABLE
        )

    def is_available(self) -> bool:
        """Check if adapter can be used"""
        return (
            self._status == AdapterStatus.AVAILABLE
            and (self.Finance is not None or self.legacy_fns)
            and self._consecutive_failures < self.circuit_breaker_threshold
        )

    def get_health(self) -> Dict[str, Any]:
        """Get health metrics"""
        return {
            "status": self._status.value,
            "vnstock_version": self._vnstock_version,
            "success_rate": (
                self._successful_requests / self._total_requests * 100
                if self._total_requests > 0
                else 0
            ),
            "avg_latency_ms": (
                sum(self._latencies) / len(self._latencies) if self._latencies else 0
            ),
            "last_error": self._last_error,
            "consecutive_failures": self._consecutive_failures,
            "total_requests": self._total_requests,
        }

    def get_price_history(
        self, ticker: str, start: str, end: str, interval: str = "1D"
    ) -> Optional[pd.DataFrame]:
        """Not implemented - use VnstockQuoteAdapter"""
        return None

    @retry(
        stop=stop_after_attempt(3),
        wait=wait_exponential(multiplier=1, min=2, max=10),
        retry=retry_if_exception_type((ConnectionError, TimeoutError)),
        reraise=True,
    )
    def get_balance_sheet(
        self, ticker: str, period: str = "annual", lang: str = "vi"
    ) -> Optional[pd.DataFrame]:
        """Fetch balance sheet data"""
        return self._fetch_financial_data(
            ticker=ticker,
            data_type="balance_sheet",
            period=period,
            lang=lang,
        )

    @retry(
        stop=stop_after_attempt(3),
        wait=wait_exponential(multiplier=1, min=2, max=10),
        retry=retry_if_exception_type((ConnectionError, TimeoutError)),
        reraise=True,
    )
    def get_income_statement(
        self, ticker: str, period: str = "annual", lang: str = "vi"
    ) -> Optional[pd.DataFrame]:
        """Fetch income statement data"""
        return self._fetch_financial_data(
            ticker=ticker,
            data_type="income_statement",
            period=period,
            lang=lang,
        )

    @retry(
        stop=stop_after_attempt(3),
        wait=wait_exponential(multiplier=1, min=2, max=10),
        retry=retry_if_exception_type((ConnectionError, TimeoutError)),
        reraise=True,
    )
    def get_cash_flow(
        self, ticker: str, period: str = "annual", lang: str = "vi"
    ) -> Optional[pd.DataFrame]:
        """Fetch cash flow data"""
        return self._fetch_financial_data(
            ticker=ticker,
            data_type="cash_flow",
            period=period,
            lang=lang,
        )

    @retry(
        stop=stop_after_attempt(3),
        wait=wait_exponential(multiplier=1, min=2, max=10),
        retry=retry_if_exception_type((ConnectionError, TimeoutError)),
        reraise=True,
    )
    def get_ratios(
        self, ticker: str, period: str = "annual"
    ) -> Optional[pd.DataFrame]:
        """Fetch financial ratios"""
        return self._fetch_financial_data(
            ticker=ticker,
            data_type="ratio",
            period=period,
            lang="vi",  # Ratios typically in Vietnamese
        )


    def _fetch_direct_tcbs(
        self, ticker: str, data_type: str
    ) -> Optional[pd.DataFrame]:
        """
        Fetch financial data directly from TCBS API to bypass vnstock legacy issues.
        """
        try:
            # Map data_type to TCBS endpoint suffix
            endpoint_map = {
                "balance_sheet": "balancesheet",
                "income_statement": "incomestatement",
                "cash_flow": "cashflow",
                "ratio": "financialratio"
            }
            suffix = endpoint_map.get(data_type)
            if not suffix:
                return None

            url = f"https://apipubaws.tcbs.com.vn/tcanalysis/v1/finance/{ticker}/{suffix}"
            
            headers = {
                'User-Agent': 'Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/120.0.0.0 Safari/537.36',
                'Accept': 'application/json'
            }

            response = requests.get(url, headers=headers, timeout=self.timeout_seconds)
            if response.status_code != 200:
                logger.warning(f"{self.name}: TCBS API failed with {response.status_code}")
                return None

            data = response.json()
            if not data or not isinstance(data, list):
                return None

            df = pd.DataFrame(data)
            
            # Column Mapping for MetricsCalculator compatibility
            column_map = {
                # Cash Flow
                "fromSale": "operatingCashFlow",
                "investCost": "capitalExpenditure",
                
                # Ratios
                "priceToEarning": "P/E",
                "priceToBook": "P/B",
                "debtOnEquity": "debtToEquity",
                "grossProfitMargin": "grossMargin",
                "operatingProfitMargin": "operatingMargin",
                "postTaxMargin": "netMargin",
                
                # General
                "ticker": "ticker",
                "quarter": "quarter",
                "year": "year"
            }
            
            df.rename(columns=column_map, inplace=True)
            return df

        except Exception as e:
            logger.warning(f"{self.name}: Direct TCBS fetch failed: {e}")
            return None

    def _fetch_financial_data(
        self,
        ticker: str,
        data_type: str,
        period: str,
        lang: str,
    ) -> Optional[pd.DataFrame]:
        """
        Generic method to fetch financial data.

        Args:
            ticker: Stock symbol
            data_type: One of: balance_sheet, income_statement, cash_flow, ratio
            period: annual or quarterly
            lang: vi or en
        """
        if not self.is_available():
            logger.debug(f"{self.name} is not available (status: {self._status.value})")
            # Try direct fallback even if adapter status is unavailable
            pass

        self._total_requests += 1
        start_time = time.time()

        try:
            df = None
            
            # 1. Try Class API (vnstock3)
            if self.Finance:
                try:
                    finance = self.Finance(symbol=ticker, source=self.source)
                    vn_period = "quarter" if period == "quarterly" else "year"
                    
                    if data_type == "balance_sheet":
                        df = finance.balance_sheet(period=vn_period, lang=lang, dropna=False)
                    elif data_type == "income_statement":
                        df = finance.income_statement(period=vn_period, lang=lang, dropna=False)
                    elif data_type == "cash_flow":
                        df = finance.cash_flow(period=vn_period, lang=lang, dropna=False)
                    elif data_type == "ratio":
                        df = finance.ratio(period=vn_period, get_all=True)
                except Exception as e:
                    logger.warning(f"{self.name}: Class API failed: {e}")
            
            # 2. Try Legacy Functional API
            if (df is None or df.empty) and self.legacy_fns:
                try:
                    legacy_period = "Quarterly" if period == "quarterly" else "Yearly"
                    if data_type == "ratio":
                        legacy_range = "quarterly" if period == "quarterly" else "yearly"
                        df = self.legacy_fns["financial_ratio"](symbol=ticker, report_range=legacy_range, is_all=True)
                    else:
                        report_map = {"balance_sheet": "BalanceSheet", "income_statement": "IncomeStatement", "cash_flow": "CashFlow"}
                        legacy_type = report_map.get(data_type)
                        if legacy_type:
                            df = self.legacy_fns["financial_report"](symbol=ticker, report_type=legacy_type, frequency=legacy_period, periods=30, latest_year=None)
                except Exception as e:
                    logger.warning(f"{self.name}: Legacy API failed: {e}")

            # 3. Try Direct TCBS Fallback
            if df is None or df.empty:
                logger.info(f"{self.name}: Trying direct TCBS fallback...")
                df = self._fetch_direct_tcbs(ticker, data_type)

            # Track latency
            latency_ms = (time.time() - start_time) * 1000
            self._latencies.append(latency_ms)
            if len(self._latencies) > 100:
                self._latencies.pop(0)

            # Validate data
            if df is None or df.empty:
                logger.warning(f"{self.name}: No {data_type} data for {ticker}")
                self._record_failure(f"No {data_type} data for {ticker}")
                return None

            # Normalize DataFrame
            df_normalized = self._normalize_dataframe(df)

            # Success
            self._record_success()
            logger.debug(
                f"{self.name}: Fetched {data_type} for {ticker} "
                f"({len(df_normalized)} rows, {latency_ms:.0f}ms)"
            )

            return df_normalized

        except Exception as e:
            error_msg = f"{self.name}: Error fetching {data_type} for {ticker}: {str(e)}"
            logger.warning(error_msg)
            self._record_failure(error_msg)
            return None


    def _normalize_dataframe(self, df: pd.DataFrame) -> pd.DataFrame:
        """
        Normalize DataFrame from vnstock.

        Ensures consistent format:
        - Strip whitespace from column names
        - Reset MultiIndex if present
        """
        if df is None:
            return df

        df = df.copy()

        # Normalize column names
        df.columns = [str(col).strip() for col in df.columns]

        # Handle MultiIndex
        if isinstance(df.index, pd.MultiIndex):
            df = df.reset_index()

        return df

    def _record_success(self):
        """Record successful request"""
        self._successful_requests += 1
        self._consecutive_failures = 0
        self._last_error = None

    def _record_failure(self, error_msg: str):
        """Record failed request"""
        self._failed_requests += 1
        self._consecutive_failures += 1
        self._last_error = error_msg

        # Circuit breaker logic
        if self._consecutive_failures >= self.circuit_breaker_threshold:
            self._status = AdapterStatus.CIRCUIT_OPEN
            logger.error(
                f"🔴 {self.name}: Circuit breaker opened after "
                f"{self._consecutive_failures} consecutive failures"
            )

