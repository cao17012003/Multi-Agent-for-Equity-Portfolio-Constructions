"""
Unit Tests for Adapter Factory
===============================

Tests for AdapterFactory and adapter chains.
"""

import pytest
import pandas as pd
from unittest.mock import Mock, patch, MagicMock

from src.adapters import (
    AdapterFactory,
    PriceAdapterChain,
    FundamentalAdapterChain,
    VnstockQuoteAdapter,
    VnstockFinanceAdapter,
)


class TestPriceAdapterChain:
    """Tests for PriceAdapterChain"""

    def test_chain_fallback(self):
        """Test that chain falls back to next adapter on failure"""
        # Create mock adapters
        adapter1 = Mock(spec=VnstockQuoteAdapter)
        adapter1.name = "adapter1"
        adapter1.is_available.return_value = True
        adapter1.get_price_history.return_value = None  # Fails

        adapter2 = Mock(spec=VnstockQuoteAdapter)
        adapter2.name = "adapter2"
        adapter2.is_available.return_value = True
        adapter2.get_price_history.return_value = pd.DataFrame(
            {
                "Open": [100],
                "Close": [102],
                "Volume": [1000],
            }
        )  # Succeeds

        # Create chain with mocked adapters
        with patch.object(PriceAdapterChain, "__init__", lambda self: None):
            chain = PriceAdapterChain()
            chain.adapters = [adapter1, adapter2]
            chain._call_counts = {}

            result = chain.execute(
                "get_price_history",
                ticker="FPT",
                start="2024-01-01",
                end="2024-12-31",
            )

            # Should succeed with adapter2
            assert result is not None
            assert len(result) == 1
            assert adapter1.get_price_history.called
            assert adapter2.get_price_history.called

    def test_chain_skips_unavailable_adapters(self):
        """Test that chain skips unavailable adapters"""
        adapter1 = Mock()
        adapter1.name = "adapter1"
        adapter1.is_available.return_value = False  # Unavailable

        adapter2 = Mock()
        adapter2.name = "adapter2"
        adapter2.is_available.return_value = True
        adapter2.get_price_history.return_value = pd.DataFrame({"Close": [100]})

        with patch.object(PriceAdapterChain, "__init__", lambda self: None):
            chain = PriceAdapterChain()
            chain.adapters = [adapter1, adapter2]
            chain._call_counts = {}

            result = chain.execute("get_price_history", ticker="FPT")

            # Should skip adapter1, use adapter2
            assert result is not None
            assert not adapter1.get_price_history.called
            assert adapter2.get_price_history.called

    def test_chain_all_fail_returns_none(self):
        """Test that chain returns None if all adapters fail"""
        adapter1 = Mock()
        adapter1.name = "adapter1"
        adapter1.is_available.return_value = True
        adapter1.get_price_history.return_value = None

        adapter2 = Mock()
        adapter2.name = "adapter2"
        adapter2.is_available.return_value = True
        adapter2.get_price_history.side_effect = Exception("API error")

        with patch.object(PriceAdapterChain, "__init__", lambda self: None):
            chain = PriceAdapterChain()
            chain.adapters = [adapter1, adapter2]
            chain._call_counts = {}

            result = chain.execute("get_price_history", ticker="FPT")

            assert result is None

    def test_chain_tracks_call_counts(self):
        """Test that chain tracks which adapters are being used"""
        adapter1 = Mock()
        adapter1.name = "adapter1"
        adapter1.is_available.return_value = True
        adapter1.get_price_history.return_value = pd.DataFrame({"Close": [100]})

        with patch.object(PriceAdapterChain, "__init__", lambda self: None):
            chain = PriceAdapterChain()
            chain.adapters = [adapter1]
            chain._call_counts = {}

            # Make 3 calls
            for _ in range(3):
                chain.execute("get_price_history", ticker="FPT")

            assert chain._call_counts["adapter1"] == 3

    def test_get_health(self):
        """Test health report includes all adapters"""
        adapter1 = Mock()
        adapter1.name = "adapter1"
        adapter1.get_health.return_value = {
            "status": "available",
            "success_rate": 95.0,
        }

        adapter2 = Mock()
        adapter2.name = "adapter2"
        adapter2.get_health.return_value = {
            "status": "circuit_open",
            "success_rate": 20.0,
        }

        with patch.object(PriceAdapterChain, "__init__", lambda self: None):
            chain = PriceAdapterChain()
            chain.adapters = [adapter1, adapter2]
            chain._call_counts = {"adapter1": 10, "adapter2": 5}

            health = chain.get_health()

            assert "adapter1" in health
            assert "adapter2" in health
            assert health["adapter1"]["call_count"] == 10
            assert health["adapter2"]["call_count"] == 5


class TestFundamentalAdapterChain:
    """Tests for FundamentalAdapterChain"""

    def test_get_balance_sheet_fallback(self):
        """Test balance sheet fetch with fallback"""
        adapter1 = Mock(spec=VnstockFinanceAdapter)
        adapter1.name = "adapter1"
        adapter1.is_available.return_value = True
        adapter1.get_balance_sheet.return_value = None  # Fails

        adapter2 = Mock(spec=VnstockFinanceAdapter)
        adapter2.name = "adapter2"
        adapter2.is_available.return_value = True
        adapter2.get_balance_sheet.return_value = pd.DataFrame(
            {"Assets": [10000]}
        )  # Succeeds

        with patch.object(FundamentalAdapterChain, "__init__", lambda self: None):
            chain = FundamentalAdapterChain()
            chain.adapters = [adapter1, adapter2]
            chain._call_counts = {}

            result = chain.execute(
                "get_balance_sheet",
                ticker="FPT",
                period="annual",
            )

            assert result is not None
            assert adapter2.get_balance_sheet.called

    def test_get_ratios(self):
        """Test ratios fetch"""
        adapter = Mock()
        adapter.name = "adapter1"
        adapter.is_available.return_value = True
        adapter.get_ratios.return_value = pd.DataFrame({"ROE": [15.5]})

        with patch.object(FundamentalAdapterChain, "__init__", lambda self: None):
            chain = FundamentalAdapterChain()
            chain.adapters = [adapter]
            chain._call_counts = {}

            result = chain.execute(
                "get_ratios",
                ticker="FPT",
                period="annual",
            )

            assert result is not None
            assert "ROE" in result.columns


class TestAdapterFactory:
    """Tests for AdapterFactory"""

    def test_get_price_chain_singleton(self):
        """Test that price chain is singleton"""
        AdapterFactory.reset()

        chain1 = AdapterFactory.get_price_chain()
        chain2 = AdapterFactory.get_price_chain()

        assert chain1 is chain2

    def test_get_fundamental_chain_singleton(self):
        """Test that fundamental chain is singleton"""
        AdapterFactory.reset()

        chain1 = AdapterFactory.get_fundamental_chain()
        chain2 = AdapterFactory.get_fundamental_chain()

        assert chain1 is chain2

    def test_reset(self):
        """Test factory reset"""
        AdapterFactory.reset()

        # Create chains
        chain1 = AdapterFactory.get_price_chain()
        fund1 = AdapterFactory.get_fundamental_chain()

        # Reset
        AdapterFactory.reset()

        # New chains should be different objects
        chain2 = AdapterFactory.get_price_chain()
        fund2 = AdapterFactory.get_fundamental_chain()

        assert chain1 is not chain2
        assert fund1 is not fund2

    def test_get_health_report(self):
        """Test comprehensive health report"""
        AdapterFactory.reset()

        # Create chains
        AdapterFactory.get_price_chain()
        AdapterFactory.get_fundamental_chain()

        report = AdapterFactory.get_health_report()

        assert "price_chain" in report
        assert "fundamental_chain" in report


class TestIntegration:
    """Integration tests with real (mocked) adapters"""

    @pytest.fixture
    def mock_vnstock_quote(self):
        """Mock vnstock Quote class"""
        with patch("src.adapters.vnstock_quote_adapter.Quote") as mock:
            mock_instance = MagicMock()
            mock.return_value = mock_instance
            mock_instance.history.return_value = pd.DataFrame(
                {
                    "time": pd.date_range("2024-01-01", periods=5),
                    "open": [100, 101, 102, 103, 104],
                    "high": [105, 106, 107, 108, 109],
                    "low": [95, 96, 97, 98, 99],
                    "close": [102, 103, 104, 105, 106],
                    "volume": [1000, 1100, 1200, 1300, 1400],
                }
            )
            yield mock

    def test_end_to_end_price_fetch(self, mock_vnstock_quote):
        """Test end-to-end price fetch through factory"""
        AdapterFactory.reset()

        chain = AdapterFactory.get_price_chain()
        result = chain.get_price_history(
            ticker="FPT",
            start="2024-01-01",
            end="2024-01-05",
        )

        assert result is not None
        assert len(result) == 5
        assert "Close" in result.columns

    def test_chain_health_after_operations(self, mock_vnstock_quote):
        """Test health metrics after operations"""
        AdapterFactory.reset()

        chain = AdapterFactory.get_price_chain()

        # Make some requests
        for _ in range(5):
            chain.get_price_history("FPT", "2024-01-01", "2024-01-05")

        health = chain.get_health()

        # Should have health metrics for both VCI and TCBS adapters
        assert len(health) == 2
        assert any("VCI" in name for name in health.keys())
