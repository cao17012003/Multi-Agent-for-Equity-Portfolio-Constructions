"""
Stock Data Adapters
===================

This module implements the Adapter Pattern to abstract away dependencies on specific
data providers (vnstock, yfinance, SSI, etc.) and provide:

1. **Resilience**: Automatic retry, timeout, circuit breaker patterns
2. **Fallback**: Multiple data sources with automatic failover
3. **Testability**: Easy mocking and testing without real API calls
4. **Monitoring**: Metrics and logging for each provider

Architecture:
- IStockDataAdapter: Base abstract interface
- Concrete adapters: VnstockQuoteAdapter, VnstockFinanceAdapter, YFinanceAdapter
- AdapterFactory: Creates and manages adapters with fallback logic
"""

from .base import (
    IStockDataAdapter,
    AdapterStatus,
    AdapterError,
    DataUnavailableError,
    APITimeoutError,
    RateLimitError,
)
from .vnstock_quote_adapter import VnstockQuoteAdapter
from .vnstock_finance_adapter import VnstockFinanceAdapter
from .factory import AdapterFactory, PriceAdapterChain, FundamentalAdapterChain

__all__ = [
    # Base classes
    "IStockDataAdapter",
    "AdapterStatus",
    "AdapterError",
    "DataUnavailableError",
    "APITimeoutError",
    "RateLimitError",

    # Concrete adapters
    "VnstockQuoteAdapter",
    "VnstockFinanceAdapter",

    # Factory
    "AdapterFactory",
    "PriceAdapterChain",
    "FundamentalAdapterChain",
]
