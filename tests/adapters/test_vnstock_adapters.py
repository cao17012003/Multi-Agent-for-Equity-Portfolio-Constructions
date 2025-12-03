"""
Unit Tests for Vnstock Adapters
================================

Tests for VnstockQuoteAdapter and VnstockFinanceAdapter.
"""

import pytest
import pandas as pd
from datetime import datetime, timedelta
from unittest.mock import Mock, patch, MagicMock

from src.adapters import (
    VnstockQuoteAdapter,
    VnstockFinanceAdapter,
    AdapterStatus,
)


class TestVnstockQuoteAdapter:
    """Tests for VnstockQuoteAdapter"""

    def test_init_success(self):
        """Test successful initialization"""
        with patch("src.adapters.vnstock_quote_adapter.Quote"):
            adapter = VnstockQuoteAdapter(source="VCI")
            assert adapter.name == "vnstock_quote_VCI"
            assert adapter.source == "VCI"
            assert adapter.is_available()

    def test_init_failure_import_error(self):
        """Test initialization when vnstock not installed"""
        with patch(
            "src.adapters.vnstock_quote_adapter.Quote",
            side_effect=ImportError("vnstock not found"),
        ):
            adapter = VnstockQuoteAdapter()
            assert not adapter.is_available()
            assert adapter._status == AdapterStatus.UNAVAILABLE

    def test_get_price_history_success(self):
        """Test successful price fetch"""
        # Mock vnstock Quote
        mock_quote_class = MagicMock()
        mock_quote_instance = MagicMock()
        mock_quote_class.return_value = mock_quote_instance

        # Mock response data
        mock_df = pd.DataFrame(
            {
                "time": pd.date_range("2024-01-01", periods=5),
                "open": [100, 101, 102, 103, 104],
                "high": [105, 106, 107, 108, 109],
                "low": [95, 96, 97, 98, 99],
                "close": [102, 103, 104, 105, 106],
                "volume": [1000, 1100, 1200, 1300, 1400],
            }
        )
        mock_quote_instance.history.return_value = mock_df

        with patch("src.adapters.vnstock_quote_adapter.Quote", mock_quote_class):
            adapter = VnstockQuoteAdapter(source="VCI")
            result = adapter.get_price_history(
                ticker="FPT",
                start="2024-01-01",
                end="2024-01-05",
            )

            # Verify result
            assert result is not None
            assert len(result) == 5
            assert "Close" in result.columns
            assert "Volume" in result.columns
            assert "Adj Close" in result.columns

            # Verify metrics
            assert adapter._successful_requests == 1
            assert adapter._total_requests == 1
            assert adapter._consecutive_failures == 0

    def test_get_price_history_empty_data(self):
        """Test when API returns empty DataFrame"""
        mock_quote_class = MagicMock()
        mock_quote_instance = MagicMock()
        mock_quote_class.return_value = mock_quote_instance
        mock_quote_instance.history.return_value = pd.DataFrame()

        with patch("src.adapters.vnstock_quote_adapter.Quote", mock_quote_class):
            adapter = VnstockQuoteAdapter()
            result = adapter.get_price_history("FPT", "2024-01-01", "2024-01-05")

            assert result is None
            assert adapter._failed_requests == 1
            assert adapter._consecutive_failures == 1

    def test_get_price_history_exception(self):
        """Test error handling when API throws exception"""
        mock_quote_class = MagicMock()
        mock_quote_instance = MagicMock()
        mock_quote_class.return_value = mock_quote_instance
        mock_quote_instance.history.side_effect = Exception("Network error")

        with patch("src.adapters.vnstock_quote_adapter.Quote", mock_quote_class):
            adapter = VnstockQuoteAdapter()
            result = adapter.get_price_history("FPT", "2024-01-01", "2024-01-05")

            assert result is None
            assert adapter._last_error is not None
            assert "Network error" in adapter._last_error

    def test_circuit_breaker(self):
        """Test circuit breaker opens after consecutive failures"""
        mock_quote_class = MagicMock()
        mock_quote_instance = MagicMock()
        mock_quote_class.return_value = mock_quote_instance
        mock_quote_instance.history.side_effect = Exception("Persistent error")

        with patch("src.adapters.vnstock_quote_adapter.Quote", mock_quote_class):
            adapter = VnstockQuoteAdapter(circuit_breaker_threshold=3)

            # Trigger 3 failures
            for _ in range(3):
                adapter.get_price_history("FPT", "2024-01-01", "2024-01-05")

            # Circuit should be open
            assert adapter._status == AdapterStatus.CIRCUIT_OPEN
            assert not adapter.is_available()

    def test_get_health(self):
        """Test health metrics"""
        with patch("src.adapters.vnstock_quote_adapter.Quote"):
            adapter = VnstockQuoteAdapter()
            adapter._successful_requests = 8
            adapter._total_requests = 10
            adapter._latencies = [100, 150, 120]

            health = adapter.get_health()

            assert health["status"] == AdapterStatus.AVAILABLE.value
            assert health["success_rate"] == 80.0
            assert health["avg_latency_ms"] == pytest.approx(123.33, rel=0.01)
            assert health["consecutive_failures"] == 0

    def test_normalize_price_data(self):
        """Test data normalization"""
        with patch("src.adapters.vnstock_quote_adapter.Quote"):
            adapter = VnstockQuoteAdapter()

            # Input with non-standard column names
            input_df = pd.DataFrame(
                {
                    "time": pd.date_range("2024-01-01", periods=3),
                    "open": [100, 101, 102],
                    "high": [105, 106, 107],
                    "low": [95, 96, 97],
                    "close": [102, 103, 104],
                    "volume": [1000, 1100, 1200],
                }
            )

            result = adapter.normalize_price_data(input_df)

            # Check standard column names
            assert "Open" in result.columns
            assert "High" in result.columns
            assert "Low" in result.columns
            assert "Close" in result.columns
            assert "Volume" in result.columns
            assert "Adj Close" in result.columns

            # Check Adj Close equals Close
            assert (result["Adj Close"] == result["Close"]).all()


class TestVnstockFinanceAdapter:
    """Tests for VnstockFinanceAdapter"""

    def test_init_success(self):
        """Test successful initialization"""
        with patch("src.adapters.vnstock_finance_adapter.Finance"):
            adapter = VnstockFinanceAdapter(source="VCI")
            assert adapter.name == "vnstock_finance_VCI"
            assert adapter.source == "VCI"
            assert adapter.is_available()

    def test_get_balance_sheet_success(self):
        """Test successful balance sheet fetch"""
        mock_finance_class = MagicMock()
        mock_finance_instance = MagicMock()
        mock_finance_class.return_value = mock_finance_instance

        # Mock response
        mock_df = pd.DataFrame(
            {
                "Chỉ tiêu": ["Tổng tài sản", "Nợ phải trả"],
                "2023": [10000, 5000],
                "2024": [12000, 6000],
            }
        )
        mock_finance_instance.balance_sheet.return_value = mock_df

        with patch("src.adapters.vnstock_finance_adapter.Finance", mock_finance_class):
            adapter = VnstockFinanceAdapter()
            result = adapter.get_balance_sheet(ticker="FPT", period="annual")

            assert result is not None
            assert len(result) == 2
            assert adapter._successful_requests == 1

    def test_get_income_statement_success(self):
        """Test successful income statement fetch"""
        mock_finance_class = MagicMock()
        mock_finance_instance = MagicMock()
        mock_finance_class.return_value = mock_finance_instance

        mock_df = pd.DataFrame(
            {
                "Chỉ tiêu": ["Doanh thu", "Lợi nhuận"],
                "2023": [5000, 1000],
                "2024": [6000, 1200],
            }
        )
        mock_finance_instance.income_statement.return_value = mock_df

        with patch("src.adapters.vnstock_finance_adapter.Finance", mock_finance_class):
            adapter = VnstockFinanceAdapter()
            result = adapter.get_income_statement(ticker="FPT", period="annual")

            assert result is not None
            assert len(result) == 2

    def test_get_ratios_success(self):
        """Test successful ratios fetch"""
        mock_finance_class = MagicMock()
        mock_finance_instance = MagicMock()
        mock_finance_class.return_value = mock_finance_instance

        mock_df = pd.DataFrame(
            {
                "Chỉ tiêu": ["ROE (%)", "ROA (%)"],
                "2023": [15.5, 8.3],
                "2024": [16.2, 9.1],
            }
        )
        mock_finance_instance.ratio.return_value = mock_df

        with patch("src.adapters.vnstock_finance_adapter.Finance", mock_finance_class):
            adapter = VnstockFinanceAdapter()
            result = adapter.get_ratios(ticker="FPT", period="annual")

            assert result is not None
            assert len(result) == 2

    def test_period_mapping(self):
        """Test period format mapping (quarterly -> quarter)"""
        mock_finance_class = MagicMock()
        mock_finance_instance = MagicMock()
        mock_finance_class.return_value = mock_finance_instance
        mock_finance_instance.balance_sheet.return_value = pd.DataFrame({"A": [1]})

        with patch("src.adapters.vnstock_finance_adapter.Finance", mock_finance_class):
            adapter = VnstockFinanceAdapter()
            adapter.get_balance_sheet(ticker="FPT", period="quarterly")

            # Verify period was mapped correctly
            mock_finance_instance.balance_sheet.assert_called_with(
                period="quarter", lang="vi", dropna=False
            )

    def test_normalize_dataframe(self):
        """Test DataFrame normalization"""
        with patch("src.adapters.vnstock_finance_adapter.Finance"):
            adapter = VnstockFinanceAdapter()

            # Test with MultiIndex
            arrays = [["A", "A", "B", "B"], [1, 2, 1, 2]]
            index = pd.MultiIndex.from_arrays(arrays, names=["first", "second"])
            df = pd.DataFrame({"value": [100, 200, 300, 400]}, index=index)

            result = adapter._normalize_dataframe(df)

            # Should reset MultiIndex
            assert not isinstance(result.index, pd.MultiIndex)
            assert "first" in result.columns
            assert "second" in result.columns


class TestAdapterEdgeCases:
    """Edge cases and stress tests"""

    def test_adapter_unavailable_returns_none(self):
        """Test that unavailable adapter returns None"""
        adapter = VnstockQuoteAdapter()
        adapter._status = AdapterStatus.UNAVAILABLE

        result = adapter.get_price_history("FPT", "2024-01-01", "2024-12-31")
        assert result is None

    def test_latency_tracking_limited_to_100(self):
        """Test that latency list doesn't grow unbounded"""
        mock_quote_class = MagicMock()
        mock_quote_instance = MagicMock()
        mock_quote_class.return_value = mock_quote_instance
        mock_quote_instance.history.return_value = pd.DataFrame(
            {
                "time": ["2024-01-01"],
                "open": [100],
                "high": [105],
                "low": [95],
                "close": [102],
                "volume": [1000],
            }
        )

        with patch("src.adapters.vnstock_quote_adapter.Quote", mock_quote_class):
            adapter = VnstockQuoteAdapter()

            # Make 150 requests
            for _ in range(150):
                adapter.get_price_history("FPT", "2024-01-01", "2024-01-02")

            # Latency list should be capped at 100
            assert len(adapter._latencies) == 100
