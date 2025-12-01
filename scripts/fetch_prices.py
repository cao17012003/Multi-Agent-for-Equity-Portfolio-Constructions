#!/usr/bin/env python3
"""
Script để tải dữ liệu giá chứng khoán
"""

import sys
import argparse
from datetime import datetime, timedelta
from pathlib import Path

# Thêm src vào path
sys.path.append(str(Path(__file__).parent.parent / "src"))

from datafeed.vn_prices import fetch_vn_prices
from settings import WATCHLIST

def fetch_single_ticker(ticker: str, days: int = 365):
    """Tải dữ liệu cho một mã chứng khoán"""
    end_date = datetime.now().strftime("%Y-%m-%d")
    start_date = (datetime.now() - timedelta(days=days)).strftime("%Y-%m-%d")
    
    print(f"📊 Tải dữ liệu {ticker} từ {start_date} đến {end_date}")
    
    try:
        df = fetch_vn_prices(ticker, start_date, end_date)
        print(f"✅ Thành công: {len(df)} ngày dữ liệu")
        print(f"   Giá cuối: {df['Close'].iloc[-1]:,.0f} VND")
        print(f"   Khối lượng cuối: {df['Volume'].iloc[-1]:,}")
        return True
    except Exception as e:
        print(f"❌ Lỗi: {e}")
        return False

def fetch_multiple_tickers(tickers: list, days: int = 365):
    """Tải dữ liệu cho nhiều mã chứng khoán"""
    print(f"🚀 Bắt đầu tải dữ liệu cho {len(tickers)} mã chứng khoán")
    print("=" * 60)
    
    success_count = 0
    failed_tickers = []
    
    for i, ticker in enumerate(tickers, 1):
        print(f"\n[{i}/{len(tickers)}] ", end="")
        
        if fetch_single_ticker(ticker, days):
            success_count += 1
        else:
            failed_tickers.append(ticker)
    
    # Tóm tắt kết quả
    print("\n" + "=" * 60)
    print("📋 TÓM TẮT KẾT QUẢ:")
    print(f"✅ Thành công: {success_count}/{len(tickers)}")
    print(f"❌ Thất bại: {len(failed_tickers)}")
    
    if failed_tickers:
        print(f"📝 Mã thất bại: {', '.join(failed_tickers)}")

def fetch_watchlist(days: int = 365):
    """Tải dữ liệu cho toàn bộ watchlist"""
    print(f"📊 Tải dữ liệu cho {len(WATCHLIST)} mã trong watchlist")
    fetch_multiple_tickers(WATCHLIST, days)

def main():
    """Hàm main"""
    parser = argparse.ArgumentParser(description="Tải dữ liệu giá chứng khoán Việt Nam")
    parser.add_argument("--ticker", type=str, help="Mã chứng khoán cần tải")
    parser.add_argument("--tickers", type=str, help="Danh sách mã chứng khoán (comma-separated)")
    parser.add_argument("--watchlist", action="store_true", help="Tải toàn bộ watchlist")
    parser.add_argument("--days", type=int, default=365, help="Số ngày dữ liệu cần tải")
    
    args = parser.parse_args()
    
    if args.ticker:
        # Tải một mã
        fetch_single_ticker(args.ticker, args.days)
    
    elif args.tickers:
        # Tải nhiều mã
        tickers = [t.strip() for t in args.tickers.split(",")]
        fetch_multiple_tickers(tickers, args.days)
    
    elif args.watchlist:
        # Tải watchlist
        fetch_watchlist(args.days)
    
    else:
        print("❌ Cần chỉ định --ticker, --tickers, hoặc --watchlist")
        print("\n📖 CÁCH SỬ DỤNG:")
        print("  python scripts/fetch_prices.py --ticker VNM")
        print("  python scripts/fetch_prices.py --tickers VNM,VCB,FPT")
        print("  python scripts/fetch_prices.py --watchlist")
        print("  python scripts/fetch_prices.py --watchlist --days 730")

if __name__ == "__main__":
    main()
