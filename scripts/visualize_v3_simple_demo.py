"""
Simple demo visualization cho V3 model - Dễ hiểu và đẹp mắt.

Tạo 2 plots chính:
1. 100-day forecast với expert breakdown
2. Accuracy metrics và comparison

Author: AlphaAgents R&D Team
"""

import sys
import logging
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parent.parent))

import numpy as np
import pandas as pd
import matplotlib.pyplot as plt
import matplotlib.dates as mdates
from datetime import datetime, timedelta

from src.agents.ml_predictor_threelayer_v3 import ThreeLayerPriceForecastV3

logging.basicConfig(level=logging.INFO, format='%(message)s')
logger = logging.getLogger(__name__)


def create_simple_demo(ticker='FPT'):
    """
    Tạo simple demo visualization cho V3.
    """
    logger.info("=" * 70)
    logger.info(f"🎨 V3 SIMPLE DEMO VISUALIZATION: {ticker}")
    logger.info("=" * 70)

    # Load data
    logger.info("\n📥 Loading data...")
    df = pd.read_parquet(f'data/prices/{ticker}.parquet').reset_index()
    vnindex_df = pd.read_parquet('data/prices/VNINDEX.parquet').reset_index()

    df = df.sort_values('Date').reset_index(drop=True)
    vnindex_df = vnindex_df.sort_values('Date').reset_index(drop=True)

    # Train model
    logger.info("\n🔧 Training V3 model...")
    model = ThreeLayerPriceForecastV3(ticker=ticker)

    metrics = model.train(
        df=df,
        vnindex_df=vnindex_df,
        lookback=None,
        horizon=100,
        mode='fast'
    )

    # Make forecast
    logger.info("\n🔮 Making forecast...")
    forecast = model.predict(df, vnindex_df, horizon=100)

    # Create figure
    fig = plt.figure(figsize=(18, 10))

    # Define professional colors
    colors = {
        'historical': '#1f77b4',     # Blue
        'forecast': '#ff7f0e',        # Orange
        'dynamic': '#2ca02c',         # Green
        'static': '#d62728',          # Red
        'risk': '#9467bd',            # Purple
        'band': '#ff9896',            # Light red
        'grid': '#cccccc'             # Light gray
    }

    # ========================================================================
    # PLOT 1: Main Forecast View
    # ========================================================================
    ax1 = plt.subplot(2, 1, 1)

    # Historical prices (last 300 days for context)
    hist_window = min(300, len(df))
    hist_prices = df['Close'].iloc[-hist_window:].values
    hist_dates = pd.to_datetime(df['Date'].iloc[-hist_window:])

    # Forecast dates
    last_date = hist_dates.iloc[-1]
    forecast_dates = pd.date_range(
        start=last_date + timedelta(days=1),
        periods=100,
        freq='D'
    )

    # Plot historical (thicker line)
    ax1.plot(hist_dates, hist_prices,
             color=colors['historical'], linewidth=2.5,
             label='Giá Lịch Sử', alpha=0.8, zorder=3)

    # Plot main forecast (ensemble)
    ax1.plot(forecast_dates, forecast.price_trajectory,
             color=colors['forecast'], linewidth=3,
             label='Dự Báo V3 (Ensemble)', alpha=0.9,
             marker='o', markersize=4, markevery=10, zorder=4)

    # Confidence bands
    ax1.fill_between(forecast_dates,
                     forecast.lower_band,
                     forecast.upper_band,
                     color=colors['band'], alpha=0.15,
                     label='95% Confidence Band', zorder=1)

    # Expert components (lighter, dashed)
    ax1.plot(forecast_dates, forecast.dynamic_forecast,
             color=colors['dynamic'], linewidth=1.5, alpha=0.4,
             linestyle='--', label='Dynamic (70%)', zorder=2)

    ax1.plot(forecast_dates, forecast.static_forecast,
             color=colors['static'], linewidth=1.5, alpha=0.4,
             linestyle='--', label='Static (25%)', zorder=2)

    # Mark today
    ax1.axvline(x=last_date, color='black', linestyle=':',
                linewidth=2, alpha=0.5, label='Hôm Nay', zorder=2)

    # Key annotations
    current_price = df['Close'].iloc[-1]
    price_20d = forecast.price_trajectory[19]
    price_50d = forecast.price_trajectory[49]
    price_100d = forecast.price_trajectory[99]

    # Annotation style
    bbox_style = dict(boxstyle='round,pad=0.5', facecolor='yellow',
                     edgecolor='black', alpha=0.8, linewidth=1.5)
    arrow_style = dict(arrowstyle='->', connectionstyle='arc3,rad=0.3',
                      linewidth=2, color='black')

    # Current price
    ax1.annotate(
        f'Hiện tại\n{current_price:.1f} VND',
        xy=(last_date, current_price),
        xytext=(-80, -30), textcoords='offset points',
        bbox=bbox_style, arrowprops=arrow_style,
        fontsize=10, fontweight='bold', ha='center'
    )

    # Day 100 forecast
    return_100d = (price_100d / current_price - 1) * 100
    color_100d = 'lightgreen' if return_100d > 0 else 'lightcoral'

    ax1.annotate(
        f'Ngày 100\n{price_100d:.1f} VND\n({return_100d:+.1f}%)',
        xy=(forecast_dates[99], price_100d),
        xytext=(30, 30), textcoords='offset points',
        bbox=dict(boxstyle='round,pad=0.5', facecolor=color_100d,
                 edgecolor='black', alpha=0.8, linewidth=1.5),
        arrowprops=arrow_style,
        fontsize=10, fontweight='bold', ha='center'
    )

    # Milestones (Day 20, 50)
    for day, price in [(19, price_20d), (49, price_50d)]:
        ax1.plot(forecast_dates[day], price, 'o',
                color='black', markersize=8, zorder=5)
        ax1.text(forecast_dates[day], price,
                f'  Day {day+1}',
                fontsize=8, ha='left', va='center',
                bbox=dict(boxstyle='round,pad=0.3',
                         facecolor='white', alpha=0.7))

    # Styling
    ax1.set_xlabel('Ngày', fontsize=12, fontweight='bold')
    ax1.set_ylabel('Giá (VND)', fontsize=12, fontweight='bold')
    ax1.set_title(
        f'{ticker}: DỰ BÁO GIÁ 100 NGÀY VỚI V3 MODEL\n'
        f'Recursive Forecasting | RMSE: {forecast.rmse:.1f} | '
        f'MAPE: {forecast.mape*100:.1f}% | Regime: {forecast.regime.upper()}',
        fontsize=14, fontweight='bold', pad=15
    )

    ax1.legend(loc='upper left', fontsize=10, framealpha=0.9)
    ax1.grid(True, alpha=0.3, linestyle='--', color=colors['grid'])
    ax1.xaxis.set_major_formatter(mdates.DateFormatter('%Y-%m-%d'))
    plt.setp(ax1.xaxis.get_majorticklabels(), rotation=45, ha='right')

    # Add background color for forecast region
    ax1.axvspan(forecast_dates[0], forecast_dates[-1],
               alpha=0.05, color='orange', zorder=0)

    # ========================================================================
    # PLOT 2: Performance Metrics Dashboard
    # ========================================================================
    ax2 = plt.subplot(2, 3, 4)
    ax3 = plt.subplot(2, 3, 5)
    ax4 = plt.subplot(2, 3, 6)

    # --- Panel 1: Return Trajectory ---
    returns = (forecast.price_trajectory / current_price - 1) * 100

    ax2.plot(range(1, 101), returns, color=colors['forecast'],
            linewidth=2.5, marker='o', markersize=3, markevery=10)
    ax2.fill_between(range(1, 101), 0, returns,
                    where=(returns >= 0), color='green',
                    alpha=0.3, label='Lợi nhuận')
    ax2.fill_between(range(1, 101), 0, returns,
                    where=(returns < 0), color='red',
                    alpha=0.3, label='Lỗ')
    ax2.axhline(y=0, color='black', linestyle='--', linewidth=1, alpha=0.5)

    # Mark key points
    for day in [19, 49, 99]:
        ax2.plot(day+1, returns[day], 'o', color='black', markersize=8)
        ax2.text(day+1, returns[day] + 2,
                f'{returns[day]:+.1f}%',
                fontsize=8, ha='center', fontweight='bold')

    ax2.set_xlabel('Ngày', fontsize=11, fontweight='bold')
    ax2.set_ylabel('Lợi nhuận Kỳ vọng (%)', fontsize=11, fontweight='bold')
    ax2.set_title('BIỂU ĐỒ LỢI NHUẬN', fontsize=12, fontweight='bold')
    ax2.legend(loc='best', fontsize=9)
    ax2.grid(True, alpha=0.3, linestyle='--')

    # --- Panel 2: Ensemble Breakdown ---
    expert_labels = ['Dynamic\n(70%)', 'Static\n(25%)', 'Risk\n(5%)']
    expert_values = [0.70, 0.25, 0.05]
    expert_colors = [colors['dynamic'], colors['static'], colors['risk']]

    wedges, texts, autotexts = ax3.pie(
        expert_values,
        labels=expert_labels,
        colors=expert_colors,
        autopct='%1.0f%%',
        startangle=90,
        textprops={'fontsize': 10, 'fontweight': 'bold'},
        explode=(0.05, 0.05, 0.05)
    )

    for autotext in autotexts:
        autotext.set_color('white')
        autotext.set_fontsize(11)
        autotext.set_fontweight('bold')

    ax3.set_title('CẤU TRÚC ENSEMBLE', fontsize=12, fontweight='bold')

    # --- Panel 3: Quality Metrics ---
    metrics_data = {
        'MAPE': forecast.mape * 100,
        'RMSE': forecast.rmse,
        'Return\n(Day 100)': abs(return_100d)
    }

    bars = ax4.bar(range(len(metrics_data)), list(metrics_data.values()),
                   color=[colors['forecast'], colors['dynamic'], colors['risk']],
                   alpha=0.7, edgecolor='black', linewidth=1.5)

    # Add value labels
    for i, (key, val) in enumerate(metrics_data.items()):
        if 'Return' in key:
            label = f'{val:.1f}%'
        elif 'MAPE' in key:
            label = f'{val:.1f}%'
        else:
            label = f'{val:.1f}'

        ax4.text(i, val + max(metrics_data.values())*0.05, label,
                ha='center', va='bottom', fontsize=10, fontweight='bold')

    ax4.set_xticks(range(len(metrics_data)))
    ax4.set_xticklabels(list(metrics_data.keys()), fontsize=10, fontweight='bold')
    ax4.set_ylabel('Giá trị', fontsize=11, fontweight='bold')
    ax4.set_title('CHỈ SỐ CHẤT LƯỢNG', fontsize=12, fontweight='bold')
    ax4.grid(True, alpha=0.3, axis='y', linestyle='--')

    # ========================================================================
    # Final touches
    # ========================================================================
    plt.tight_layout()

    # Save
    output_path = Path('outputs') / f'{ticker}_V3_Demo.png'
    output_path.parent.mkdir(exist_ok=True)
    plt.savefig(output_path, dpi=200, bbox_inches='tight', facecolor='white')

    logger.info(f"\n💾 Đã lưu: {output_path}")

    # Show
    plt.show()

    # Print summary
    logger.info("\n" + "=" * 70)
    logger.info("🎯 TÓM TẮT DỰ BÁO")
    logger.info("=" * 70)
    logger.info(f"\n📊 {ticker} - Dự báo 100 ngày:")
    logger.info(f"   Giá hiện tại: {current_price:.2f} VND")
    logger.info(f"   Dự báo ngày 20: {price_20d:.2f} VND ({(price_20d/current_price-1)*100:+.1f}%)")
    logger.info(f"   Dự báo ngày 50: {price_50d:.2f} VND ({(price_50d/current_price-1)*100:+.1f}%)")
    logger.info(f"   Dự báo ngày 100: {price_100d:.2f} VND ({return_100d:+.1f}%)")
    logger.info(f"\n📈 Chất lượng dự báo:")
    logger.info(f"   RMSE: {forecast.rmse:.2f}")
    logger.info(f"   MAPE: {forecast.mape*100:.1f}%")
    logger.info(f"   Market Regime: {forecast.regime.upper()}")
    logger.info(f"\n💡 Khuyến nghị:")

    if return_100d > 15:
        logger.info(f"   ✅ MUA MẠNH - Dự báo tăng trưởng tốt (+{return_100d:.1f}%)")
    elif return_100d > 5:
        logger.info(f"   ✅ MUA - Dự báo tăng trưởng vừa phải (+{return_100d:.1f}%)")
    elif return_100d > -5:
        logger.info(f"   ➡️ HOLD - Biến động nhẹ ({return_100d:+.1f}%)")
    else:
        logger.info(f"   ⚠️ CẨN TRỌNG - Dự báo giảm ({return_100d:+.1f}%)")

    logger.info("\n" + "=" * 70)


if __name__ == "__main__":
    import sys
    ticker = sys.argv[1] if len(sys.argv) > 1 else 'FPT'
    create_simple_demo(ticker=ticker)
