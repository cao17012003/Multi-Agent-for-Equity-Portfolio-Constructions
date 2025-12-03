"""
Adapter Pattern Demonstration
==============================

This script demonstrates how to use the new adapter pattern for fetching
stock data with automatic fallback and resilience features.

Usage:
    python examples/adapter_demo.py
"""

import sys
from pathlib import Path

# Add project root to path
project_root = Path(__file__).parent.parent
sys.path.insert(0, str(project_root))

import logging
from datetime import datetime, timedelta
from src.adapters import AdapterFactory

# Configure logging
logging.basicConfig(
    level=logging.INFO,
    format='%(asctime)s - %(name)s - %(levelname)s - %(message)s'
)
logger = logging.getLogger(__name__)


def demo_price_fetch():
    """Demonstrate price data fetching with automatic fallback"""
    print("\n" + "=" * 60)
    print("DEMO 1: Fetch Price Data with Automatic Fallback")
    print("=" * 60)

    # Get price adapter chain
    price_chain = AdapterFactory.get_price_chain()

    # Calculate date range
    end_date = datetime.now()
    start_date = end_date - timedelta(days=30)

    # Format dates
    start_str = start_date.strftime("%Y-%m-%d")
    end_str = end_date.strftime("%Y-%m-%d")

    print(f"\nFetching price data for FPT from {start_str} to {end_str}")
    print("(Will try VCI source first, then TCBS if VCI fails)")

    # Fetch data
    df = price_chain.get_price_history(
        ticker="FPT",
        start=start_str,
        end=end_str,
        interval="1D"
    )

    if df is not None:
        print(f"\n✅ Success! Fetched {len(df)} rows")
        print("\nFirst 5 rows:")
        print(df[["Open", "High", "Low", "Close", "Volume"]].head())
        print("\nLast 5 rows:")
        print(df[["Open", "High", "Low", "Close", "Volume"]].tail())
    else:
        print("\n❌ Failed to fetch data from all sources")


def demo_fundamental_fetch():
    """Demonstrate fundamental data fetching"""
    print("\n" + "=" * 60)
    print("DEMO 2: Fetch Fundamental Data")
    print("=" * 60)

    # Get fundamental adapter chain
    fund_chain = AdapterFactory.get_fundamental_chain()

    ticker = "FPT"

    # Fetch balance sheet
    print(f"\n1. Fetching balance sheet for {ticker}...")
    balance_sheet = fund_chain.get_balance_sheet(
        ticker=ticker,
        period="annual",
        lang="vi"
    )
    if balance_sheet is not None:
        print(f"   ✅ Fetched {len(balance_sheet)} rows, {len(balance_sheet.columns)} columns")
        print(f"   Columns: {list(balance_sheet.columns[:5])}...")
    else:
        print("   ❌ Failed to fetch balance sheet")

    # Fetch income statement
    print(f"\n2. Fetching income statement for {ticker}...")
    income_stmt = fund_chain.get_income_statement(
        ticker=ticker,
        period="annual",
        lang="vi"
    )
    if income_stmt is not None:
        print(f"   ✅ Fetched {len(income_stmt)} rows, {len(income_stmt.columns)} columns")
    else:
        print("   ❌ Failed to fetch income statement")

    # Fetch ratios
    print(f"\n3. Fetching financial ratios for {ticker}...")
    ratios = fund_chain.get_ratios(
        ticker=ticker,
        period="annual"
    )
    if ratios is not None:
        print(f"   ✅ Fetched {len(ratios)} rows, {len(ratios.columns)} columns")
        if not ratios.empty:
            print(f"   Sample data:")
            print(ratios.head(3))
    else:
        print("   ❌ Failed to fetch ratios")


def demo_health_monitoring():
    """Demonstrate health monitoring"""
    print("\n" + "=" * 60)
    print("DEMO 3: Health Monitoring")
    print("=" * 60)

    # Get health report
    health = AdapterFactory.get_health_report()

    print("\n📊 Price Chain Health:")
    for adapter_name, metrics in health.get("price_chain", {}).items():
        print(f"\n  {adapter_name}:")
        print(f"    Status: {metrics['status']}")
        print(f"    Success Rate: {metrics['success_rate']:.1f}%")
        print(f"    Avg Latency: {metrics['avg_latency_ms']:.1f}ms")
        print(f"    Total Requests: {metrics['total_requests']}")
        print(f"    Consecutive Failures: {metrics['consecutive_failures']}")
        if metrics['last_error']:
            print(f"    Last Error: {metrics['last_error'][:50]}...")

    print("\n📊 Fundamental Chain Health:")
    for adapter_name, metrics in health.get("fundamental_chain", {}).items():
        print(f"\n  {adapter_name}:")
        print(f"    Status: {metrics['status']}")
        print(f"    Success Rate: {metrics['success_rate']:.1f}%")
        print(f"    Avg Latency: {metrics['avg_latency_ms']:.1f}ms")
        print(f"    Total Requests: {metrics['total_requests']}")
        print(f"    Consecutive Failures: {metrics['consecutive_failures']}")


def demo_error_handling():
    """Demonstrate graceful error handling"""
    print("\n" + "=" * 60)
    print("DEMO 4: Graceful Error Handling")
    print("=" * 60)

    price_chain = AdapterFactory.get_price_chain()

    # Try to fetch data for invalid ticker
    print("\nAttempting to fetch data for invalid ticker 'INVALID_TICKER'...")
    df = price_chain.get_price_history(
        ticker="INVALID_TICKER",
        start="2024-01-01",
        end="2024-01-31"
    )

    if df is None:
        print("✅ Gracefully handled invalid ticker (returned None instead of crashing)")
        print("   Your application can continue running normally")
    else:
        print(f"Got data: {len(df)} rows")


def demo_multiple_tickers():
    """Demonstrate fetching data for multiple tickers"""
    print("\n" + "=" * 60)
    print("DEMO 5: Batch Fetch Multiple Tickers")
    print("=" * 60)

    price_chain = AdapterFactory.get_price_chain()

    tickers = ["FPT", "VNM", "VIC", "VHM", "HPG"]
    end_date = datetime.now()
    start_date = end_date - timedelta(days=7)
    start_str = start_date.strftime("%Y-%m-%d")
    end_str = end_date.strftime("%Y-%m-%d")

    print(f"\nFetching last 7 days of data for: {', '.join(tickers)}")

    results = {}
    for ticker in tickers:
        print(f"\n  Fetching {ticker}...", end=" ")
        df = price_chain.get_price_history(
            ticker=ticker,
            start=start_str,
            end=end_str
        )
        if df is not None:
            results[ticker] = df
            print(f"✅ {len(df)} rows")
        else:
            print("❌ Failed")

    print(f"\n✅ Successfully fetched data for {len(results)}/{len(tickers)} tickers")


def main():
    """Run all demonstrations"""
    print("\n" + "=" * 60)
    print("Stock Data Adapter Pattern - Demonstration")
    print("=" * 60)
    print("\nThis demo shows the new adapter pattern for fetching stock data.")
    print("Features:")
    print("  ✓ Automatic retry with exponential backoff")
    print("  ✓ Fallback to alternative data sources")
    print("  ✓ Circuit breaker to prevent hammering failing services")
    print("  ✓ Health monitoring and metrics")
    print("  ✓ Graceful error handling")

    try:
        # Run demonstrations
        demo_price_fetch()
        demo_fundamental_fetch()
        demo_health_monitoring()
        demo_error_handling()
        demo_multiple_tickers()

        print("\n" + "=" * 60)
        print("Demonstration Complete!")
        print("=" * 60)
        print("\nKey Takeaways:")
        print("  1. Adapters automatically retry on failure")
        print("  2. Fallback to alternative sources is transparent")
        print("  3. Health metrics help identify issues")
        print("  4. Errors are handled gracefully (return None, don't crash)")
        print("  5. Same interface for all data sources")
        print("\nFor more info, see: src/adapters/README.md")

    except KeyboardInterrupt:
        print("\n\n⚠️ Demonstration interrupted by user")
    except Exception as e:
        logger.exception("Error during demonstration")
        print(f"\n❌ Error: {e}")


if __name__ == "__main__":
    main()
