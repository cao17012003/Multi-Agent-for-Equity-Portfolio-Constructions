#!/usr/bin/env python3
"""
Script vẽ biểu đồ giá FPT trong 1 năm vừa qua
"""

import sys
from datetime import datetime, timedelta
from pathlib import Path

import matplotlib.dates as mdates
import matplotlib.pyplot as plt
import pandas as pd

# Thêm src vào path
sys.path.append(str(Path(__file__).parent.parent / "src"))

from settings import PRICES_DIR

# Cấu hình font tiếng Việt
plt.rcParams["font.family"] = "DejaVu Sans"
plt.rcParams["axes.unicode_minus"] = False


def load_from_database(ticker: str):
    """Load dữ liệu từ PostgreSQL database"""
    try:
        import os

        import psycopg2

        # Thử kết nối với Docker postgres trước, fallback về localhost
        db_host = os.getenv("POSTGRES_HOST", "postgres")
        db_port = int(os.getenv("POSTGRES_PORT", "5432"))

        # Nếu không trong Docker, thử localhost
        try:
            db_conn = psycopg2.connect(
                host=db_host,
                port=db_port,
                database="autogen_db",
                user="autogen_user",
                password="autogen_pass",
            )
        except:
            # Fallback to localhost
            db_conn = psycopg2.connect(
                host="localhost",
                port=5432,
                database="autogen_db",
                user="autogen_user",
                password="autogen_pass",
            )

        query = """
            SELECT date, open_price as "Open", high_price as "High", 
                   low_price as "Low", close_price as "Close", 
                   adj_close as "Adj Close", volume as "Volume"
            FROM price_data
            WHERE ticker = %s
            ORDER BY date ASC
        """

        df = pd.read_sql(query, db_conn, params=(ticker,))
        db_conn.close()

        if not df.empty:
            df["date"] = pd.to_datetime(df["date"])
            df.set_index("date", inplace=True)
            print(f"✅ Đã load {len(df)} ngày từ database")
            print(f"   Từ: {df.index[0].strftime('%Y-%m-%d')}")
            print(f"   Đến: {df.index[-1].strftime('%Y-%m-%d')}")
            return df.sort_index()
        return None
    except Exception as e:
        print(f"⚠️ Không thể load từ database: {e}")
        return None


def fetch_new_data(ticker: str, days: int = 365):
    """Fetch dữ liệu mới từ vnstock"""
    try:
        from datetime import datetime, timedelta

        from src.datafeed.vn_prices import fetch_vn_prices

        end_date = datetime.now().strftime("%Y-%m-%d")
        start_date = (datetime.now() - timedelta(days=days)).strftime("%Y-%m-%d")

        print(f"\n📡 Đang fetch dữ liệu {ticker} từ {start_date} đến {end_date}...")
        df = fetch_vn_prices(ticker, start_date, end_date)

        if df is not None and not df.empty:
            print(f"✅ Đã fetch {len(df)} ngày dữ liệu mới")
            return df
        return None
    except Exception as e:
        print(f"⚠️ Không thể fetch dữ liệu: {e}")
        return None


def load_fpt_data():
    """Load dữ liệu FPT từ database hoặc file, nếu thiếu thì fetch mới"""
    ticker = "FPT"

    # Bước 1: Thử load từ database
    print("🔍 Bước 1: Kiểm tra database...")
    df = load_from_database(ticker)

    # Bước 2: Nếu không có trong database, thử load từ file parquet
    if df is None or df.empty:
        print("\n🔍 Bước 2: Kiểm tra file parquet...")
        file_path = PRICES_DIR / f"{ticker}.parquet"

        if file_path.exists():
            try:
                df = pd.read_parquet(file_path)
                if not df.empty:
                    if not isinstance(df.index, pd.DatetimeIndex):
                        df.index = pd.to_datetime(df.index)
                    df = df.sort_index()
                    print(f"✅ Đã load {len(df)} ngày từ file")
                    print(f"   Từ: {df.index[0].strftime('%Y-%m-%d')}")
                    print(f"   Đến: {df.index[-1].strftime('%Y-%m-%d')}")
            except Exception as e:
                print(f"⚠️ Lỗi khi load từ file: {e}")
                df = None

    # Bước 3: Kiểm tra xem có đủ dữ liệu 1 năm không
    days_needed = 365
    if df is not None and not df.empty:
        # Tính số ngày giao dịch thực tế (không tính cuối tuần)
        # Và kiểm tra xem có đủ dữ liệu trong 1 năm vừa qua không
        end_date = datetime.now()
        start_date = end_date - timedelta(days=days_needed)

        # Lọc dữ liệu trong khoảng 1 năm
        df_recent = df[(df.index >= start_date) & (df.index <= end_date)]
        days_available = len(df_recent)

        # Thường thì 1 năm có khoảng 250 ngày giao dịch (252 trading days)
        # Nhưng để an toàn, kiểm tra nếu có ít hơn 200 ngày thì fetch thêm
        if days_available < 200:
            print(
                f"\n⚠️ Chỉ có {days_available} ngày giao dịch trong 1 năm, cần ít nhất 200 ngày"
            )
            print(
                f"📡 Đang fetch dữ liệu từ {start_date.strftime('%Y-%m-%d')} đến {end_date.strftime('%Y-%m-%d')}..."
            )
            new_df = fetch_new_data(ticker, days=days_needed)
            if new_df is not None and not new_df.empty:
                # Merge với dữ liệu cũ
                if df is not None:
                    df = pd.concat([df, new_df])
                    df = df[~df.index.duplicated(keep="last")]
                    df = df.sort_index()
                    print(f"✅ Đã merge thành {len(df)} ngày dữ liệu")
                else:
                    df = new_df
    else:
        # Bước 4: Nếu hoàn toàn không có dữ liệu, fetch mới
        print("\n📡 Không có dữ liệu, đang fetch mới...")
        df = fetch_new_data(ticker, days=365)

    if df is None or df.empty:
        print("❌ Không thể load hoặc fetch dữ liệu")
        return None

    return df


def filter_one_year(df):
    """Lọc dữ liệu trong 1 năm vừa qua"""
    end_date = datetime.now()
    start_date = end_date - timedelta(days=365)

    filtered = df[(df.index >= start_date) & (df.index <= end_date)]

    print("\n📊 Dữ liệu sau khi lọc (1 năm):")
    print(f"   Số ngày: {len(filtered)}")
    if len(filtered) > 0:
        print(f"   Từ: {filtered.index[0].strftime('%Y-%m-%d')}")
        print(f"   Đến: {filtered.index[-1].strftime('%Y-%m-%d')}")
        print(f"   Giá đầu: {filtered['Close'].iloc[0]:,.0f} VND")
        print(f"   Giá cuối: {filtered['Close'].iloc[-1]:,.0f} VND")

        price_change = (
            (filtered["Close"].iloc[-1] - filtered["Close"].iloc[0])
            / filtered["Close"].iloc[0]
        ) * 100
        print(f"   Biến động: {price_change:+.2f}%")

    return filtered


def plot_price_chart(df):
    """Vẽ biểu đồ giá FPT"""
    if df is None or df.empty:
        print("❌ Không có dữ liệu để vẽ")
        return

    # Tạo figure với kích thước lớn
    fig, ax = plt.subplots(figsize=(16, 8))

    # Vẽ đường giá đóng cửa
    ax.plot(
        df.index,
        df["Close"],
        linewidth=2,
        color="#2563eb",
        label="Giá đóng cửa (Close)",
    )

    # Vẽ vùng giá (High-Low) nếu có
    if "High" in df.columns and "Low" in df.columns:
        ax.fill_between(
            df.index,
            df["Low"],
            df["High"],
            alpha=0.2,
            color="#93c5fd",
            label="Vùng giá (High-Low)",
        )

    # Tính toán và hiển thị các đường trung bình
    if len(df) >= 20:
        df["MA20"] = df["Close"].rolling(window=20).mean()
        ax.plot(
            df.index,
            df["MA20"],
            linewidth=1.5,
            color="#f59e0b",
            linestyle="--",
            alpha=0.7,
            label="MA20 (Trung bình 20 ngày)",
        )

    if len(df) >= 50:
        df["MA50"] = df["Close"].rolling(window=50).mean()
        ax.plot(
            df.index,
            df["MA50"],
            linewidth=1.5,
            color="#ef4444",
            linestyle="--",
            alpha=0.7,
            label="MA50 (Trung bình 50 ngày)",
        )

    # Đánh dấu giá cao nhất và thấp nhất
    max_price_idx = df["Close"].idxmax()
    min_price_idx = df["Close"].idxmin()

    ax.scatter(
        [max_price_idx],
        [df.loc[max_price_idx, "Close"]],
        color="#10b981",
        s=100,
        zorder=5,
        label=f"Giá cao nhất: {df.loc[max_price_idx, 'Close']:,.0f} VND",
    )
    ax.scatter(
        [min_price_idx],
        [df.loc[min_price_idx, "Close"]],
        color="#ef4444",
        s=100,
        zorder=5,
        label=f"Giá thấp nhất: {df.loc[min_price_idx, 'Close']:,.0f} VND",
    )

    # Cấu hình trục X
    ax.xaxis.set_major_formatter(mdates.DateFormatter("%Y-%m"))
    ax.xaxis.set_major_locator(mdates.MonthLocator(interval=2))
    plt.xticks(rotation=45)

    # Cấu hình trục Y
    ax.set_ylabel("Giá (VND)", fontsize=12, fontweight="bold")
    ax.yaxis.set_major_formatter(plt.FuncFormatter(lambda x, p: f"{x:,.0f}"))

    # Grid
    ax.grid(True, alpha=0.3, linestyle="--")
    ax.set_axisbelow(True)

    # Title và labels
    ax.set_title(
        "Biểu đồ biến động giá FPT trong 1 năm vừa qua",
        fontsize=16,
        fontweight="bold",
        pad=20,
    )

    # Legend
    ax.legend(loc="best", fontsize=10, framealpha=0.9)

    # Thông tin thống kê
    current_price = df["Close"].iloc[-1]
    price_change_1y = (
        (df["Close"].iloc[-1] - df["Close"].iloc[0]) / df["Close"].iloc[0]
    ) * 100

    stats_text = f"Giá hiện tại: {current_price:,.0f} VND\n"
    stats_text += f"Biến động 1 năm: {price_change_1y:+.2f}%\n"
    stats_text += f"Số ngày giao dịch: {len(df)}"

    ax.text(
        0.02,
        0.98,
        stats_text,
        transform=ax.transAxes,
        fontsize=10,
        verticalalignment="top",
        bbox=dict(boxstyle="round", facecolor="wheat", alpha=0.8),
    )

    # Tối ưu layout
    plt.tight_layout()

    # Lưu file
    output_path = Path(__file__).parent.parent / "data" / "fpt_price_chart.png"
    output_path.parent.mkdir(parents=True, exist_ok=True)
    plt.savefig(output_path, dpi=300, bbox_inches="tight")
    print(f"\n✅ Đã lưu biểu đồ: {output_path}")

    # Hiển thị
    plt.show()


def main():
    """Hàm main"""
    print("=" * 60)
    print("📊 VẼ BIỂU ĐỒ GIÁ FPT TRONG 1 NĂM VỪA QUA")
    print("=" * 60)

    # Load dữ liệu
    df = load_fpt_data()
    if df is None:
        return

    # Lọc 1 năm
    df_1y = filter_one_year(df)

    if df_1y.empty:
        print("\n⚠️ Không có đủ dữ liệu trong 1 năm vừa qua")
        print("   Sử dụng toàn bộ dữ liệu có sẵn...")
        df_1y = df

    # Vẽ biểu đồ
    print("\n🎨 Đang vẽ biểu đồ...")
    plot_price_chart(df_1y)

    print("\n✅ Hoàn tất!")


if __name__ == "__main__":
    main()
