"""
Test V3 improvements - So sánh V3 original vs V3 improved.

Demo:
    python scripts/test_v3_improvements.py FPT

Output:
    - Side-by-side comparison
    - Metrics improvement
    - Visual comparison plot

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
from datetime import timedelta

from src.agents.ml_predictor_threelayer_v3 import ThreeLayerPriceForecastV3
from src.agents.ml_predictor_threelayer_v3_improved import ThreeLayerPriceForecastV3Improved

logging.basicConfig(
    level=logging.INFO,
    format='%(message)s'
)
logger = logging.getLogger(__name__)


def test_improvements(ticker='FPT'):
    """
    Test V3 improvements với side-by-side comparison.
    """
    logger.info("=" * 70)
    logger.info(f"🔬 V3 IMPROVEMENTS TEST: {ticker}")
    logger.info("   Comparing: V3 Original vs V3 Improved")
    logger.info("=" * 70)

    # Load cached data
    logger.info("\n📥 Loading cached data...")
    df = pd.read_parquet(f'data/prices/{ticker}.parquet').reset_index()
    vnindex_df = pd.read_parquet('data/prices/VNINDEX.parquet').reset_index()

    df = df.sort_values('Date').reset_index(drop=True)
    vnindex_df = vnindex_df.sort_values('Date').reset_index(drop=True)

    logger.info(f"   {ticker}: {len(df)} days")
    logger.info(f"   VNINDEX: {len(vnindex_df)} days")

    # ========================================================================
    # Train V3 ORIGINAL
    # ========================================================================
    logger.info("\n" + "=" * 70)
    logger.info("🔧 TRAINING V3 ORIGINAL (Baseline)")
    logger.info("=" * 70)

    model_v3 = ThreeLayerPriceForecastV3(ticker=ticker)
    metrics_v3 = model_v3.train(
        df=df,
        vnindex_df=vnindex_df,
        lookback=None,  # ALL data
        horizon=100,
        mode='fast'
    )

    forecast_v3 = model_v3.predict(df, vnindex_df, horizon=100)

    # ========================================================================
    # Train V3 IMPROVED
    # ========================================================================
    logger.info("\n" + "=" * 70)
    logger.info("🔧 TRAINING V3 IMPROVED (Adaptive + Weighted)")
    logger.info("=" * 70)

    model_v3_improved = ThreeLayerPriceForecastV3Improved(ticker=ticker)
    metrics_v3_improved = model_v3_improved.train(
        df=df,
        vnindex_df=vnindex_df,
        lookback=None,  # Auto-adaptive
        horizon=100,
        mode='fast',
        use_adaptive=True  # Enable adaptive window
    )

    forecast_v3_improved = model_v3_improved.predict(df, vnindex_df, horizon=100)

    # ========================================================================
    # COMPARISON
    # ========================================================================
    logger.info("\n" + "=" * 70)
    logger.info("📊 COMPARISON: V3 Original vs V3 Improved")
    logger.info("=" * 70)

    current_price = df['Close'].iloc[-1]

    logger.info(f"\n💰 Current Price: {current_price:.2f} VND")
    logger.info("\n" + "-" * 70)
    logger.info("MODEL              | MAPE      | RMSE     | Day 100 Forecast | Return")
    logger.info("-" * 70)

    # V3 Original
    v3_day100 = forecast_v3.price_trajectory[99]
    v3_return = (v3_day100 / current_price - 1) * 100
    logger.info(f"V3 Original        | {forecast_v3.mape*100:6.2f}%  | {forecast_v3.rmse:8.2f} | {v3_day100:16.2f} | {v3_return:+6.1f}%")

    # V3 Improved
    v3i_day100 = forecast_v3_improved.price_trajectory[99]
    v3i_return = (v3i_day100 / current_price - 1) * 100
    logger.info(f"V3 Improved (NEW)  | {forecast_v3_improved.mape*100:6.2f}%  | {forecast_v3_improved.rmse:8.2f} | {v3i_day100:16.2f} | {v3i_return:+6.1f}%")

    logger.info("-" * 70)

    # Improvement
    mape_improvement = (metrics_v3['mape'] - metrics_v3_improved['mape']) / metrics_v3['mape'] * 100
    rmse_improvement = (metrics_v3['rmse'] - metrics_v3_improved['rmse']) / metrics_v3['rmse'] * 100

    logger.info(f"\n✅ IMPROVEMENT:")
    logger.info(f"   MAPE: {mape_improvement:+.1f}% {'✅' if mape_improvement > 0 else '❌'}")
    logger.info(f"   RMSE: {rmse_improvement:+.1f}% {'✅' if rmse_improvement > 0 else '❌'}")

    # ========================================================================
    # VISUALIZATION
    # ========================================================================
    logger.info("\n🎨 Creating comparison plot...")

    fig = plt.figure(figsize=(18, 12))

    # Define colors
    colors = {
        'historical': '#1f77b4',
        'v3_original': '#ff7f0e',
        'v3_improved': '#2ca02c',
        'grid': '#cccccc'
    }

    # ========================================================================
    # PLOT 1: Full comparison (last 300 days + 100 day forecast)
    # ========================================================================
    ax1 = plt.subplot(2, 2, 1)

    hist_window = min(300, len(df))
    hist_prices = df['Close'].iloc[-hist_window:].values
    hist_dates = pd.to_datetime(df['Date'].iloc[-hist_window:])

    last_date = hist_dates.iloc[-1]
    forecast_dates = pd.date_range(
        start=last_date + timedelta(days=1),
        periods=100,
        freq='D'
    )

    # Historical
    ax1.plot(hist_dates, hist_prices,
             color=colors['historical'], linewidth=2.5,
             label='Historical', alpha=0.8, zorder=3)

    # V3 Original
    ax1.plot(forecast_dates, forecast_v3.price_trajectory,
             color=colors['v3_original'], linewidth=2.5,
             label='V3 Original', alpha=0.8, linestyle='--', zorder=2)

    # V3 Improved
    ax1.plot(forecast_dates, forecast_v3_improved.price_trajectory,
             color=colors['v3_improved'], linewidth=3,
             label='V3 Improved (NEW)', alpha=0.9, zorder=4)

    # Today marker
    ax1.axvline(x=last_date, color='black', linestyle=':',
                linewidth=2, alpha=0.5, label='Today', zorder=1)

    # Styling
    ax1.set_xlabel('Date', fontsize=11, fontweight='bold')
    ax1.set_ylabel('Price (VND)', fontsize=11, fontweight='bold')
    ax1.set_title(
        f'{ticker}: V3 Original vs V3 Improved\\n'
        f'Full View (Last 300 days + 100-day forecast)',
        fontsize=12, fontweight='bold'
    )
    ax1.legend(loc='upper left', fontsize=10)
    ax1.grid(True, alpha=0.3, linestyle='--', color=colors['grid'])
    ax1.xaxis.set_major_formatter(mdates.DateFormatter('%Y-%m-%d'))
    plt.setp(ax1.xaxis.get_majorticklabels(), rotation=45, ha='right')

    # ========================================================================
    # PLOT 2: Forecast Only (100 days)
    # ========================================================================
    ax2 = plt.subplot(2, 2, 2)

    # V3 Original
    ax2.plot(range(1, 101), forecast_v3.price_trajectory,
             color=colors['v3_original'], linewidth=2.5,
             label=f'V3 Original (MAPE: {forecast_v3.mape*100:.1f}%)',
             alpha=0.8, linestyle='--', marker='o', markersize=4, markevery=10)

    # V3 Improved
    ax2.plot(range(1, 101), forecast_v3_improved.price_trajectory,
             color=colors['v3_improved'], linewidth=3,
             label=f'V3 Improved (MAPE: {forecast_v3_improved.mape*100:.1f}%)',
             alpha=0.9, marker='s', markersize=4, markevery=10)

    # Current price line
    ax2.axhline(y=current_price, color='black', linestyle=':',
                linewidth=2, alpha=0.5, label=f'Current: {current_price:.1f}')

    # Key points annotation
    for day in [19, 49, 99]:
        # V3 Original
        ax2.plot(day+1, forecast_v3.price_trajectory[day],
                'o', color=colors['v3_original'], markersize=8)

        # V3 Improved
        ax2.plot(day+1, forecast_v3_improved.price_trajectory[day],
                's', color=colors['v3_improved'], markersize=8)

    ax2.set_xlabel('Day', fontsize=11, fontweight='bold')
    ax2.set_ylabel('Price (VND)', fontsize=11, fontweight='bold')
    ax2.set_title(
        f'100-Day Forecast Comparison\\n'
        f'V3 Original vs V3 Improved',
        fontsize=12, fontweight='bold'
    )
    ax2.legend(loc='best', fontsize=10)
    ax2.grid(True, alpha=0.3, linestyle='--', color=colors['grid'])

    # ========================================================================
    # PLOT 3: Return Trajectory Comparison
    # ========================================================================
    ax3 = plt.subplot(2, 2, 3)

    returns_v3 = (forecast_v3.price_trajectory / current_price - 1) * 100
    returns_v3i = (forecast_v3_improved.price_trajectory / current_price - 1) * 100

    ax3.plot(range(1, 101), returns_v3,
             color=colors['v3_original'], linewidth=2.5,
             label='V3 Original', alpha=0.8, linestyle='--')

    ax3.plot(range(1, 101), returns_v3i,
             color=colors['v3_improved'], linewidth=3,
             label='V3 Improved', alpha=0.9)

    ax3.axhline(y=0, color='black', linestyle='--', linewidth=1, alpha=0.5)

    # Fill areas
    ax3.fill_between(range(1, 101), 0, returns_v3,
                     where=(returns_v3 >= 0), color=colors['v3_original'],
                     alpha=0.2)
    ax3.fill_between(range(1, 101), 0, returns_v3i,
                     where=(returns_v3i >= 0), color=colors['v3_improved'],
                     alpha=0.2)

    ax3.set_xlabel('Day', fontsize=11, fontweight='bold')
    ax3.set_ylabel('Expected Return (%)', fontsize=11, fontweight='bold')
    ax3.set_title('Return Trajectory Comparison', fontsize=12, fontweight='bold')
    ax3.legend(loc='best', fontsize=10)
    ax3.grid(True, alpha=0.3, linestyle='--', color=colors['grid'])

    # ========================================================================
    # PLOT 4: Metrics Comparison
    # ========================================================================
    ax4 = plt.subplot(2, 2, 4)

    metrics = ['MAPE (%)', 'RMSE', 'Day 100 Return (%)']
    v3_vals = [
        forecast_v3.mape * 100,
        forecast_v3.rmse,
        abs(v3_return)
    ]
    v3i_vals = [
        forecast_v3_improved.mape * 100,
        forecast_v3_improved.rmse,
        abs(v3i_return)
    ]

    x = np.arange(len(metrics))
    width = 0.35

    bars1 = ax4.bar(x - width/2, v3_vals, width,
                    label='V3 Original', color=colors['v3_original'],
                    alpha=0.7, edgecolor='black', linewidth=1.5)

    bars2 = ax4.bar(x + width/2, v3i_vals, width,
                    label='V3 Improved', color=colors['v3_improved'],
                    alpha=0.7, edgecolor='black', linewidth=1.5)

    # Add value labels
    for i, (v1, v2) in enumerate(zip(v3_vals, v3i_vals)):
        ax4.text(i - width/2, v1 + max(v3_vals)*0.02, f'{v1:.1f}',
                ha='center', va='bottom', fontsize=9, fontweight='bold')
        ax4.text(i + width/2, v2 + max(v3i_vals)*0.02, f'{v2:.1f}',
                ha='center', va='bottom', fontsize=9, fontweight='bold')

    ax4.set_xticks(x)
    ax4.set_xticklabels(metrics, fontsize=10, fontweight='bold')
    ax4.set_ylabel('Value', fontsize=11, fontweight='bold')
    ax4.set_title('Metrics Comparison', fontsize=12, fontweight='bold')
    ax4.legend(loc='upper right', fontsize=10)
    ax4.grid(True, alpha=0.3, axis='y', linestyle='--')

    # ========================================================================
    # Final touches
    # ========================================================================
    plt.tight_layout()

    # Save
    output_path = Path('outputs') / f'{ticker}_V3_Comparison.png'
    output_path.parent.mkdir(exist_ok=True)
    plt.savefig(output_path, dpi=200, bbox_inches='tight', facecolor='white')

    logger.info(f"💾 Plot saved: {output_path}")

    # Show
    plt.show()

    # ========================================================================
    # SUMMARY
    # ========================================================================
    logger.info("\n" + "=" * 70)
    logger.info("🎯 SUMMARY")
    logger.info("=" * 70)

    logger.info("\n📈 V3 Original:")
    logger.info(f"   Training window: ALL {len(df)} days")
    logger.info(f"   MAPE: {forecast_v3.mape*100:.2f}%")
    logger.info(f"   RMSE: {forecast_v3.rmse:.2f}")
    logger.info(f"   Day 100 forecast: {v3_day100:.2f} ({v3_return:+.1f}%)")

    logger.info("\n📈 V3 Improved:")
    logger.info(f"   Training window: ADAPTIVE {forecast_v3_improved.adaptive_lookback} days")
    logger.info(f"   MAPE: {forecast_v3_improved.mape*100:.2f}%")
    logger.info(f"   RMSE: {forecast_v3_improved.rmse:.2f}")
    logger.info(f"   Day 100 forecast: {v3i_day100:.2f} ({v3i_return:+.1f}%)")

    logger.info("\n✅ Improvement:")
    logger.info(f"   MAPE: {mape_improvement:+.1f}%")
    logger.info(f"   RMSE: {rmse_improvement:+.1f}%")

    if mape_improvement > 10:
        logger.info("\n🎉 EXCELLENT! V3 Improved shows significant improvement!")
    elif mape_improvement > 0:
        logger.info("\n✅ GOOD! V3 Improved performs better.")
    else:
        logger.info("\n⚠️ V3 Improved needs further tuning.")

    logger.info("\n" + "=" * 70)


if __name__ == "__main__":
    ticker = sys.argv[1] if len(sys.argv) > 1 else 'FPT'
    test_improvements(ticker=ticker)
