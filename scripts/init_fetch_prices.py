#!/usr/bin/env python3
"""
Script khởi tạo: Fetch dữ liệu price cho tất cả tickers trong WATCHLIST
Chạy khi Docker container khởi động để đảm bảo có dữ liệu ban đầu
"""

import logging
import sys
from datetime import datetime, timedelta
from pathlib import Path

# Thêm src vào path
sys.path.append(str(Path(__file__).parent.parent / "src"))

from datafeed.vn_prices import fetch_vn_prices
from settings import WATCHLIST

# Configure logging
logging.basicConfig(
    level=logging.INFO, format="%(asctime)s - %(levelname)s - %(message)s"
)
logger = logging.getLogger(__name__)


def init_fetch_prices(days: int = 365):
    """
    Fetch dữ liệu price cho tất cả tickers trong WATCHLIST

    Args:
        days: Số ngày dữ liệu cần fetch (mặc định 365 ngày = 1 năm)
    """
    logger.info("=" * 60)
    logger.info("🚀 INIT: Fetching price data for all watchlist tickers")
    logger.info("=" * 60)
    logger.info(f"📊 Watchlist: {len(WATCHLIST)} tickers")
    logger.info(f"📅 Fetching {days} days of historical data")
    logger.info("")

    end_date = datetime.now().strftime("%Y-%m-%d")
    start_date = (datetime.now() - timedelta(days=days)).strftime("%Y-%m-%d")

    success_count = 0
    failed_count = 0

    for i, ticker in enumerate(WATCHLIST, 1):
        try:
            logger.info(f"[{i}/{len(WATCHLIST)}] 📊 Fetching {ticker}...")
            logger.info(f"   Period: {start_date} to {end_date}")

            df = fetch_vn_prices(ticker, start_date, end_date)

            if df is not None and not df.empty:
                logger.info(
                    f"   ✅ Success: {len(df)} days "
                    f"({df.index[0].strftime('%Y-%m-%d')} to {df.index[-1].strftime('%Y-%m-%d')})"
                )
                success_count += 1
            else:
                logger.warning(f"   ⚠️ No data returned for {ticker}")
                failed_count += 1

        except Exception as e:
            logger.error(f"   ❌ Error fetching {ticker}: {e}")
            failed_count += 1

        logger.info("")  # Empty line for readability

    # Summary
    logger.info("=" * 60)
    logger.info("📊 INIT SUMMARY")
    logger.info("=" * 60)
    logger.info(f"✅ Success: {success_count}/{len(WATCHLIST)} tickers")
    logger.info(f"❌ Failed: {failed_count}/{len(WATCHLIST)} tickers")
    logger.info("=" * 60)

    return success_count, failed_count


if __name__ == "__main__":
    import os

    # Có thể override số ngày bằng environment variable
    days = int(os.getenv("INIT_FETCH_DAYS", "365"))

    try:
        success, failed = init_fetch_prices(days=days)

        # Exit code: 0 nếu tất cả thành công, 1 nếu có lỗi
        # Nhưng không fail nếu chỉ một vài ticker lỗi (có thể do API tạm thời)
        if failed == len(WATCHLIST):
            logger.error("❌ All tickers failed! Exiting with error code.")
            sys.exit(1)
        else:
            logger.info("✅ Init fetch completed (some failures are acceptable)")
            sys.exit(0)

    except KeyboardInterrupt:
        logger.warning("⚠️ Interrupted by user")
        sys.exit(130)
    except Exception as e:
        logger.error(f"❌ Fatal error: {e}")
        import traceback

        traceback.print_exc()
        sys.exit(1)
