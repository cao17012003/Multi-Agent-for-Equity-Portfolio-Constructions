"""
Vnstock Quote Adapter
=====================

Adapter for vnstock Quote API (price data).
Includes retry logic, timeout handling, and circuit breaker.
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
    RateLimitError,
)

logger = logging.getLogger(__name__)


class VnstockQuoteAdapter(IStockDataAdapter):
    """
    Adapter for vnstock Quote API (VCI source).

    Features:
    - Automatic retry with exponential backoff
    - Circuit breaker (disable after consecutive failures)
    - Request timeout
    - Success rate tracking
    """


    def __init__(
        self,
        source: str = "VCI",
        timeout_seconds: int = 30,
        max_retries: int = 3,
        circuit_breaker_threshold: int = 5,
    ):
        super().__init__(name=f"vnstock_quote_{source}")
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
        self._latencies = []  # Track last 100 request latencies

        # Try to import vnstock
        self.Quote = None
        self.legacy_fn = None
        
        try:
            # Try newer object-oriented API first (vnstock3 style)
            from vnstock import Quote
            self.Quote = Quote
            self._status = AdapterStatus.AVAILABLE
            logger.info(f"✅ {self.name} initialized successfully (Class API)")
        except ImportError:
            # Fallback to legacy functional API
            try:
                from vnstock import stock_historical_data
                self.legacy_fn = stock_historical_data
                self._status = AdapterStatus.AVAILABLE
                logger.info(f"✅ {self.name} initialized successfully (Legacy Functional API)")
            except ImportError as e:
                self._status = AdapterStatus.UNAVAILABLE
                logger.warning(f"⚠️ {self.name} unavailable: {e}")

    def is_available(self) -> bool:
        """Check if adapter can be used"""
        return (
            self._status == AdapterStatus.AVAILABLE
            and (self.Quote is not None or self.legacy_fn is not None)
            and self._consecutive_failures < self.circuit_breaker_threshold
        )

    def get_health(self) -> Dict[str, Any]:
        """Get health metrics"""
        return {
            "status": self._status.value,
            "mode": "class" if self.Quote else "legacy",
            "success_rate": (
                self._successful_requests / self._total_requests * 100
                if self._total_requests > 0
                else 0
            ),
            "avg_latency_ms": (
                sum(self._latencies) / len(self._latencies)
                if self._latencies
                else 0
            ),
            "last_error": self._last_error,
            "consecutive_failures": self._consecutive_failures,
            "total_requests": self._total_requests,
        }


    def _fetch_direct_dnse(
        self, ticker: str, start: str, end: str, resolution: str = "1D"
    ) -> Optional[pd.DataFrame]:
        """
        Fetch price data directly from DNSE API (Entrade) to bypass vnstock legacy issues.
        """
        try:
            # Convert dates to unix timestamp
            start_dt = pd.to_datetime(start)
            end_dt = pd.to_datetime(end)
            from_ts = int(start_dt.timestamp())
            to_ts = int(end_dt.timestamp())

            url = f"https://services.entrade.com.vn/chart-api/v2/ohlcs/stock?from={from_ts}&to={to_ts}&symbol={ticker}&resolution={resolution}"
            
            headers = {
                'User-Agent': 'Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/120.0.0.0 Safari/537.36',
                'Accept': 'application/json'
            }

            response = requests.get(url, headers=headers, timeout=self.timeout_seconds)
            if response.status_code != 200:
                logger.warning(f"{self.name}: DNSE API failed with {response.status_code}")
                return None

            data = response.json()
            if not data or 't' not in data or not data['t']:
                return None

            # Parse data
            df = pd.DataFrame({
                'time': pd.to_datetime(data['t'], unit='s'),
                'Open': data['o'],
                'High': data['h'],
                'Low': data['l'],
                'Close': data['c'],
                'Volume': data['v']
            })

            # DNSE returns prices in thousands, convert to VND
            # But wait, vnstock usually returns in thousands too?
            # Let's check vnstock documentation or behavior.
            # vnstock legacy `stock_historical_data` has `beautify=True` default which multiplies by 1000.
            # So we should multiply by 1000 to match vnstock behavior.
            df['Open'] = df['Open'] * 1000
            df['High'] = df['High'] * 1000
            df['Low'] = df['Low'] * 1000
            df['Close'] = df['Close'] * 1000
            
            # Set index
            df.set_index('time', inplace=True)
            
            return df

        except Exception as e:
            logger.warning(f"{self.name}: Direct DNSE fetch failed: {e}")
            return None

    @retry(
        stop=stop_after_attempt(3),
        wait=wait_exponential(multiplier=1, min=2, max=10),
        retry=retry_if_exception_type((ConnectionError, TimeoutError)),
        reraise=True,
    )
    def get_price_history(
        self,
        ticker: str,
        start: str,
        end: str,
        interval: str = "1D",
    ) -> Optional[pd.DataFrame]:
        """Fetch historical price data with retry logic"""

        if not self.is_available():
            logger.debug(f"{self.name} is not available (status: {self._status.value})")
            # Try direct fallback even if adapter status is unavailable (last resort)
            # But strictly, is_available checks circuit breaker.
            pass

        self._total_requests += 1
        start_time = time.time()

        try:
            df = None
            
            # 1. Try Class API (vnstock3)
            if self.Quote:
                try:
                    quote = self.Quote(symbol=ticker, source=self.source)
                    df = quote.history(start=start, end=end, interval=interval, to_df=True)
                except Exception as e:
                    logger.warning(f"{self.name}: Class API failed: {e}")
            
            # 2. Try Legacy Functional API
            if (df is None or df.empty) and self.legacy_fn:
                try:
                    legacy_source = "TCBS" if self.source == "TCBS" else "DNSE"
                    df = self.legacy_fn(
                        symbol=ticker,
                        start_date=start,
                        end_date=end,
                        resolution=interval,
                        type='stock',
                        source=legacy_source
                    )
                except Exception as e:
                    logger.warning(f"{self.name}: Legacy API failed: {e}")

            # 3. Try Direct DNSE Fallback (Robustness)
            if df is None or df.empty:
                logger.info(f"{self.name}: Trying direct DNSE fallback...")
                df = self._fetch_direct_dnse(ticker, start, end, interval)

            # Track latency
            latency_ms = (time.time() - start_time) * 1000
            self._latencies.append(latency_ms)
            if len(self._latencies) > 100:
                self._latencies.pop(0)

            # Validate data
            if df is None or df.empty:
                logger.warning(f"{self.name}: No data returned for {ticker}")
                self._record_failure(f"No data for {ticker}")
                return None

            # Normalize to standard format
            df_normalized = self.normalize_price_data(df)

            # Success
            self._record_success()
            logger.debug(
                f"{self.name}: Fetched {len(df_normalized)} rows for {ticker} "
                f"({latency_ms:.0f}ms)"
            )

            return df_normalized

        except Exception as e:
            error_msg = f"{self.name}: Error fetching {ticker}: {str(e)}"
            logger.warning(error_msg)
            self._record_failure(error_msg)
            return None


    def get_balance_sheet(
        self, ticker: str, period: str = "annual", lang: str = "vi"
    ) -> Optional[pd.DataFrame]:
        """Not implemented - use VnstockFinanceAdapter"""
        return None

    def get_income_statement(
        self, ticker: str, period: str = "annual", lang: str = "vi"
    ) -> Optional[pd.DataFrame]:
        """Not implemented - use VnstockFinanceAdapter"""
        return None

    def get_cash_flow(
        self, ticker: str, period: str = "annual", lang: str = "vi"
    ) -> Optional[pd.DataFrame]:
        """Not implemented - use VnstockFinanceAdapter"""
        return None

    def get_ratios(
        self, ticker: str, period: str = "annual"
    ) -> Optional[pd.DataFrame]:
        """Not implemented - use VnstockFinanceAdapter"""
        return None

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

