#!/usr/bin/env python3
"""
Script test fetch dữ liệu giá FPT cho 1 năm
"""

import sys
from datetime import datetime, timedelta
from pathlib import Path

# Thêm src vào path
sys.path.append(str(Path(__file__).parent.parent / "src"))

from datafeed.vn_prices import fetch_vn_prices


def test_fetch_1year():
    """Test fetch dữ liệu 1 năm"""
    ticker = "FPT"
    days = 365

    end_date = datetime.now().strftime("%Y-%m-%d")
    start_date = (datetime.now() - timedelta(days=days)).strftime("%Y-%m-%d")

    print("=" * 60)
    print(f"📊 TEST FETCH DỮ LIỆU {ticker} CHO 1 NĂM")
    print("=" * 60)
    print(f"Ticker: {ticker}")
    print(f"Start date: {start_date}")
    print(f"End date: {end_date}")
    print(f"Days: {days}")
    print()

    try:
        print("📡 Đang fetch dữ liệu...")
        df = fetch_vn_prices(ticker, start_date, end_date)

        if df is not None and not df.empty:
            print("\n✅ THÀNH CÔNG!")
            print(f"   Số ngày dữ liệu: {len(df)}")
            print(f"   Từ: {df.index[0].strftime('%Y-%m-%d')}")
            print(f"   Đến: {df.index[-1].strftime('%Y-%m-%d')}")
            print(f"   Giá đầu: {df['Close'].iloc[0]:,.0f} VND")
            print(f"   Giá cuối: {df['Close'].iloc[-1]:,.0f} VND")

            # Tính số ngày thực tế
            actual_days = (df.index[-1] - df.index[0]).days
            print(f"   Khoảng thời gian: {actual_days} ngày")

            # Kiểm tra có đủ 1 năm không (khoảng 250 trading days)
            if len(df) >= 200:
                print(f"\n✅ Đủ dữ liệu cho phân tích 1 năm ({len(df)} trading days)")
            else:
                print(f"\n⚠️ Chưa đủ dữ liệu ({len(df)} trading days, cần ít nhất 200)")
        else:
            print("\n❌ KHÔNG THỂ FETCH DỮ LIỆU")

    except Exception as e:
        print(f"\n❌ LỖI: {e}")
        import traceback

        traceback.print_exc()


if __name__ == "__main__":
    test_fetch_1year()
