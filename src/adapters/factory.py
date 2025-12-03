"""
Adapter Factory
===============

Factory pattern for creating and managing stock data adapters with automatic fallback.

Features:
- Chain of Responsibility pattern for multiple data sources
- Automatic failover to backup sources
- Health monitoring and circuit breaker management
"""

import logging
from typing import List, Optional, Dict, Any
import pandas as pd

from .base import IStockDataAdapter, AdapterStatus
from .vnstock_quote_adapter import VnstockQuoteAdapter
from .vnstock_finance_adapter import VnstockFinanceAdapter

logger = logging.getLogger(__name__)


class AdapterChain:
    """
    Chain of Responsibility for multiple adapters.

    Tries each adapter in sequence until one succeeds.
    """

    def __init__(self, adapters: List[IStockDataAdapter]):
        self.adapters = adapters
        self._call_counts: Dict[str, int] = {}

    def execute(self, method_name: str, **kwargs) -> Optional[pd.DataFrame]:
        """
        Execute a method on the first available adapter.

        Args:
            method_name: Name of method to call (e.g., "get_price_history")
            **kwargs: Arguments to pass to the method

        Returns:
            DataFrame from first successful adapter, or None if all fail
        """
        last_error = None

        for adapter in self.adapters:
            if not adapter.is_available():
                logger.debug(f"⏭️ Skipping {adapter.name} (unavailable)")
                continue

            try:
                # Track usage
                self._call_counts[adapter.name] = (
                    self._call_counts.get(adapter.name, 0) + 1
                )

                # Call method
                method = getattr(adapter, method_name)
                result = method(**kwargs)

                if result is not None and not result.empty:
                    logger.info(
                        f"✅ {adapter.name}.{method_name} succeeded "
                        f"({len(result)} rows)"
                    )
                    return result
                else:
                    logger.debug(
                        f"⚠️ {adapter.name}.{method_name} returned no data"
                    )

            except Exception as e:
                last_error = str(e)
                logger.warning(
                    f"❌ {adapter.name}.{method_name} failed: {e}"
                )
                continue

        # All adapters failed
        logger.error(
            f"🔴 All adapters failed for {method_name}. Last error: {last_error}"
        )
        return None

    def get_health(self) -> Dict[str, Any]:
        """Get health status of all adapters in chain"""
        return {
            adapter.name: {
                **adapter.get_health(),
                "call_count": self._call_counts.get(adapter.name, 0),
            }
            for adapter in self.adapters
        }


class PriceAdapterChain(AdapterChain):
    """
    Pre-configured chain for price data.

    Default order:
    1. VnstockQuoteAdapter (VCI)
    2. VnstockQuoteAdapter (TCBS) - fallback
    """

    def __init__(self):
        adapters = [
            VnstockQuoteAdapter(source="VCI"),
            VnstockQuoteAdapter(source="TCBS"),
        ]
        super().__init__(adapters)

    def get_price_history(
        self, ticker: str, start: str, end: str, interval: str = "1D"
    ) -> Optional[pd.DataFrame]:
        """Fetch price history with automatic fallback"""
        return self.execute(
            "get_price_history",
            ticker=ticker,
            start=start,
            end=end,
            interval=interval,
        )


class FundamentalAdapterChain(AdapterChain):
    """
    Pre-configured chain for fundamental data.

    Default order:
    1. VnstockFinanceAdapter (VCI)
    2. VnstockFinanceAdapter (TCBS) - fallback
    """

    def __init__(self):
        adapters = [
            VnstockFinanceAdapter(source="VCI"),
            VnstockFinanceAdapter(source="TCBS"),
        ]
        super().__init__(adapters)

    def get_balance_sheet(
        self, ticker: str, period: str = "annual", lang: str = "vi"
    ) -> Optional[pd.DataFrame]:
        """Fetch balance sheet with automatic fallback"""
        return self.execute(
            "get_balance_sheet",
            ticker=ticker,
            period=period,
            lang=lang,
        )

    def get_income_statement(
        self, ticker: str, period: str = "annual", lang: str = "vi"
    ) -> Optional[pd.DataFrame]:
        """Fetch income statement with automatic fallback"""
        return self.execute(
            "get_income_statement",
            ticker=ticker,
            period=period,
            lang=lang,
        )

    def get_cash_flow(
        self, ticker: str, period: str = "annual", lang: str = "vi"
    ) -> Optional[pd.DataFrame]:
        """Fetch cash flow with automatic fallback"""
        return self.execute(
            "get_cash_flow",
            ticker=ticker,
            period=period,
            lang=lang,
        )

    def get_ratios(
        self, ticker: str, period: str = "annual"
    ) -> Optional[pd.DataFrame]:
        """Fetch ratios with automatic fallback"""
        return self.execute(
            "get_ratios",
            ticker=ticker,
            period=period,
        )


class AdapterFactory:
    """
    Factory for creating adapter chains.

    Singleton pattern - ensures only one instance of each chain exists.
    """

    _price_chain: Optional[PriceAdapterChain] = None
    _fundamental_chain: Optional[FundamentalAdapterChain] = None

    @classmethod
    def get_price_chain(cls) -> PriceAdapterChain:
        """Get or create price adapter chain"""
        if cls._price_chain is None:
            cls._price_chain = PriceAdapterChain()
            logger.info("🔗 Created PriceAdapterChain")
        return cls._price_chain

    @classmethod
    def get_fundamental_chain(cls) -> FundamentalAdapterChain:
        """Get or create fundamental adapter chain"""
        if cls._fundamental_chain is None:
            cls._fundamental_chain = FundamentalAdapterChain()
            logger.info("🔗 Created FundamentalAdapterChain")
        return cls._fundamental_chain

    @classmethod
    def reset(cls):
        """Reset all chains (useful for testing)"""
        cls._price_chain = None
        cls._fundamental_chain = None
        logger.info("🔄 Reset AdapterFactory")

    @classmethod
    def get_health_report(cls) -> Dict[str, Any]:
        """Get comprehensive health report for all chains"""
        report = {}

        if cls._price_chain is not None:
            report["price_chain"] = cls._price_chain.get_health()

        if cls._fundamental_chain is not None:
            report["fundamental_chain"] = cls._fundamental_chain.get_health()

        return report
