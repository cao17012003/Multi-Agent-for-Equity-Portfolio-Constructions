"""
Visualize V3 Ensemble Architecture - Breakdown of 3 experts.

Demo ensemble forecasting với:
1. Dynamic Expert (70%) - Full pipeline
2. Static Expert (25%) - Trend only
3. Risk Expert (5%) - Monte Carlo
4. Final Ensemble combination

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

from src.agents.ml_predictor_threelayer_v3_improved import ThreeLayerPriceForecastV3Improved

logging.basicConfig(level=logging.INFO, format='%(message)s')
logger = logging.getLogger(__name__)


def visualize_ensemble_breakdown(ticker='FPT'):
    """
    Visualize ensemble breakdown với 3 experts.
    """
    logger.info("=" * 70)
    logger.info(f"🎭 ENSEMBLE BREAKDOWN VISUALIZATION: {ticker}")
    logger.info("   3 Experts: Dynamic (70%), Static (25%), Risk (5%)")
    logger.info("=" * 70)

    # Load data
    logger.info("\n📥 Loading data...")
    df = pd.read_parquet(f'data/prices/{ticker}.parquet').reset_index()
    vnindex_df = pd.read_parquet('data/prices/VNINDEX.parquet').reset_index()

    df = df.sort_values('Date').reset_index(drop=True)
    vnindex_df = vnindex_df.sort_values('Date').reset_index(drop=True)

    # Train model
    logger.info("\n🔧 Training V3 Improved...")
    model = ThreeLayerPriceForecastV3Improved(ticker=ticker)

    metrics = model.train(
        df=df,
        vnindex_df=vnindex_df,
        lookback=None,
        horizon=100,
        mode='fast',
        use_adaptive=True
    )

    # Make forecast
    logger.info("\n🔮 Making forecast...")
    forecast = model.predict(df, vnindex_df, horizon=100)

    # Create visualization
    logger.info("\n🎨 Creating ensemble breakdown plot...")

    fig = plt.figure(figsize=(20, 12))

    # Colors
    colors = {
        'historical': '#1f77b4',
        'dynamic': '#2ca02c',
        'static': '#d62728',
        'risk': '#9467bd',
        'ensemble': '#ff7f0e',
        'grid': '#cccccc'
    }

    # Dates
    hist_window = min(200, len(df))
    hist_prices = df['Close'].iloc[-hist_window:].values
    hist_dates = pd.to_datetime(df['Date'].iloc[-hist_window:])

    last_date = hist_dates.iloc[-1]
    forecast_dates = pd.date_range(
        start=last_date + timedelta(days=1),
        periods=100,
        freq='D'
    )

    current_price = df['Close'].iloc[-1]

    # ========================================================================
    # PLOT 1: Full View - All Experts + Ensemble
    # ========================================================================
    ax1 = plt.subplot(2, 2, 1)

    # Historical
    ax1.plot(hist_dates, hist_prices,
             color=colors['historical'], linewidth=2.5,
             label='Historical', alpha=0.8, zorder=3)

    # Dynamic Expert (70%)
    ax1.plot(forecast_dates, forecast.dynamic_forecast,
             color=colors['dynamic'], linewidth=2,
             label='Dynamic Expert (70%)', alpha=0.6, linestyle='--', zorder=2)

    # Static Expert (25%)
    ax1.plot(forecast_dates, forecast.static_forecast,
             color=colors['static'], linewidth=2,
             label='Static Expert (25%)', alpha=0.6, linestyle='--', zorder=2)

    # Ensemble (Final)
    ax1.plot(forecast_dates, forecast.price_trajectory,
             color=colors['ensemble'], linewidth=3.5,
             label='Ensemble (Final)', alpha=0.9, zorder=4)

    # Confidence bands
    ax1.fill_between(forecast_dates,
                     forecast.lower_band,
                     forecast.upper_band,
                     color=colors['ensemble'], alpha=0.1, zorder=1)

    # Today marker
    ax1.axvline(x=last_date, color='black', linestyle=':',
                linewidth=2, alpha=0.5, label='Today', zorder=1)

    # Annotations
    ensemble_day100 = forecast.price_trajectory[99]
    dynamic_day100 = forecast.dynamic_forecast[99]
    static_day100 = forecast.static_forecast[99]

    # Dynamic annotation
    ax1.annotate(
        f'Dynamic\n{dynamic_day100:.1f}',
        xy=(forecast_dates[99], dynamic_day100),
        xytext=(-50, 20), textcoords='offset points',
        bbox=dict(boxstyle='round,pad=0.5', facecolor=colors['dynamic'], alpha=0.7),
        arrowprops=dict(arrowstyle='->', color='black', linewidth=1.5),
        fontsize=9, fontweight='bold'
    )

    # Static annotation
    ax1.annotate(
        f'Static\n{static_day100:.1f}',
        xy=(forecast_dates[99], static_day100),
        xytext=(20, -30), textcoords='offset points',
        bbox=dict(boxstyle='round,pad=0.5', facecolor=colors['static'], alpha=0.7),
        arrowprops=dict(arrowstyle='->', color='black', linewidth=1.5),
        fontsize=9, fontweight='bold'
    )

    # Ensemble annotation
    ax1.annotate(
        f'Ensemble\n{ensemble_day100:.1f}',
        xy=(forecast_dates[99], ensemble_day100),
        xytext=(20, 30), textcoords='offset points',
        bbox=dict(boxstyle='round,pad=0.5', facecolor=colors['ensemble'], alpha=0.8),
        arrowprops=dict(arrowstyle='->', color='black', linewidth=2),
        fontsize=10, fontweight='bold'
    )

    ax1.set_xlabel('Date', fontsize=11, fontweight='bold')
    ax1.set_ylabel('Price (VND)', fontsize=11, fontweight='bold')
    ax1.set_title(
        f'{ticker}: ENSEMBLE BREAKDOWN - 3 EXPERTS\n'
        f'Dynamic (70%) + Static (25%) + Risk (5%) = Final Forecast',
        fontsize=13, fontweight='bold'
    )
    ax1.legend(loc='upper left', fontsize=9)
    ax1.grid(True, alpha=0.3, linestyle='--', color=colors['grid'])
    ax1.xaxis.set_major_formatter(mdates.DateFormatter('%Y-%m'))
    plt.setp(ax1.xaxis.get_majorticklabels(), rotation=45, ha='right')

    # ========================================================================
    # PLOT 2: Expert Returns Comparison
    # ========================================================================
    ax2 = plt.subplot(2, 2, 2)

    dynamic_returns = (forecast.dynamic_forecast / current_price - 1) * 100
    static_returns = (forecast.static_forecast / current_price - 1) * 100
    ensemble_returns = (forecast.price_trajectory / current_price - 1) * 100

    ax2.plot(range(1, 101), dynamic_returns,
             color=colors['dynamic'], linewidth=2.5,
             label='Dynamic (70%)', alpha=0.7, linestyle='--')

    ax2.plot(range(1, 101), static_returns,
             color=colors['static'], linewidth=2.5,
             label='Static (25%)', alpha=0.7, linestyle='--')

    ax2.plot(range(1, 101), ensemble_returns,
             color=colors['ensemble'], linewidth=3.5,
             label='Ensemble (Final)', alpha=0.9)

    ax2.axhline(y=0, color='black', linestyle='--', linewidth=1, alpha=0.5)

    # Fill areas
    ax2.fill_between(range(1, 101), 0, ensemble_returns,
                     where=(ensemble_returns >= 0), color='green', alpha=0.2)
    ax2.fill_between(range(1, 101), 0, ensemble_returns,
                     where=(ensemble_returns < 0), color='red', alpha=0.2)

    # Key points
    for day in [19, 49, 99]:
        ax2.plot(day+1, ensemble_returns[day], 'o',
                color=colors['ensemble'], markersize=8)

    ax2.set_xlabel('Day', fontsize=11, fontweight='bold')
    ax2.set_ylabel('Expected Return (%)', fontsize=11, fontweight='bold')
    ax2.set_title('EXPERT RETURNS COMPARISON', fontsize=12, fontweight='bold')
    ax2.legend(loc='best', fontsize=10)
    ax2.grid(True, alpha=0.3, linestyle='--')

    # ========================================================================
    # PLOT 3: Ensemble Weights Breakdown
    # ========================================================================
    ax3 = plt.subplot(2, 2, 3)

    # Calculate contributions
    weights = [0.70, 0.25, 0.05]
    labels = ['Dynamic\n(70%)', 'Static\n(25%)', 'Risk\n(5%)']
    expert_colors = [colors['dynamic'], colors['static'], colors['risk']]

    # Pie chart
    wedges, texts, autotexts = ax3.pie(
        weights,
        labels=labels,
        colors=expert_colors,
        autopct='%1.0f%%',
        startangle=90,
        textprops={'fontsize': 11, 'fontweight': 'bold'},
        explode=(0.05, 0.05, 0.05)
    )

    for autotext in autotexts:
        autotext.set_color('white')
        autotext.set_fontsize(12)
        autotext.set_fontweight('bold')

    ax3.set_title('ENSEMBLE WEIGHTS\n(Bias-Variance Tradeoff)', fontsize=12, fontweight='bold')

    # Add legend with descriptions
    legend_labels = [
        'Dynamic (70%): Mũi nhọn tấn công',
        'Static (25%): Mỏ neo',
        'Risk (5%): Lớp đệm an toàn'
    ]
    ax3.legend(legend_labels, loc='lower left', fontsize=8, framealpha=0.9)

    # ========================================================================
    # PLOT 4: Expert Contribution Analysis
    # ========================================================================
    ax4 = plt.subplot(2, 2, 4)

    # Calculate actual contributions to day 100 forecast
    contrib_dynamic = 0.70 * dynamic_day100
    contrib_static = 0.25 * static_day100
    contrib_risk = 0.05 * (dynamic_day100 + static_day100) / 2  # Approx

    contributions = [contrib_dynamic, contrib_static, contrib_risk]
    expert_names = ['Dynamic\n(70%)', 'Static\n(25%)', 'Risk\n(5%)']

    bars = ax4.bar(range(3), contributions,
                   color=expert_colors,
                   alpha=0.7, edgecolor='black', linewidth=2)

    # Add value labels
    for i, (contrib, name) in enumerate(zip(contributions, expert_names)):
        ax4.text(i, contrib + max(contributions)*0.03,
                f'{contrib:.1f} VND',
                ha='center', va='bottom', fontsize=10, fontweight='bold')

    # Add sum line
    total = sum(contributions)
    ax4.axhline(y=total, color=colors['ensemble'], linestyle='--',
                linewidth=2, alpha=0.8, label=f'Total: {total:.1f} VND')

    ax4.set_xticks(range(3))
    ax4.set_xticklabels(expert_names, fontsize=10, fontweight='bold')
    ax4.set_ylabel('Contribution to Day 100 Forecast (VND)', fontsize=11, fontweight='bold')
    ax4.set_title('DAY 100 FORECAST BREAKDOWN', fontsize=12, fontweight='bold')
    ax4.legend(loc='upper right', fontsize=10)
    ax4.grid(True, alpha=0.3, axis='y', linestyle='--')

    # ========================================================================
    # Final touches
    # ========================================================================
    plt.tight_layout()

    # Save
    output_path = Path('outputs') / f'{ticker}_Ensemble_Breakdown.png'
    output_path.parent.mkdir(exist_ok=True)
    plt.savefig(output_path, dpi=200, bbox_inches='tight', facecolor='white')

    logger.info(f"\n💾 Plot saved: {output_path}")

    # Show
    plt.show()

    # ========================================================================
    # SUMMARY
    # ========================================================================
    logger.info("\n" + "=" * 70)
    logger.info("🎯 ENSEMBLE BREAKDOWN SUMMARY")
    logger.info("=" * 70)

    logger.info(f"\n💰 Current Price: {current_price:.2f} VND")

    logger.info("\n🎭 EXPERT FORECASTS (Day 100):")
    logger.info(f"   Dynamic (70%): {dynamic_day100:.2f} VND ({(dynamic_day100/current_price-1)*100:+.1f}%)")
    logger.info(f"   Static (25%):  {static_day100:.2f} VND ({(static_day100/current_price-1)*100:+.1f}%)")
    logger.info(f"   Risk (5%):     ~{(dynamic_day100+static_day100)/2:.2f} VND (approx)")

    logger.info("\n📊 CONTRIBUTIONS TO DAY 100:")
    logger.info(f"   Dynamic: {contrib_dynamic:.2f} VND")
    logger.info(f"   Static:  {contrib_static:.2f} VND")
    logger.info(f"   Risk:    {contrib_risk:.2f} VND")
    logger.info(f"   ─────────────────────────")
    logger.info(f"   Total:   {sum(contributions):.2f} VND")

    logger.info("\n🎯 FINAL ENSEMBLE:")
    logger.info(f"   Forecast: {ensemble_day100:.2f} VND")
    logger.info(f"   Return:   {(ensemble_day100/current_price-1)*100:+.1f}%")
    logger.info(f"   MAPE:     {forecast.mape*100:.1f}%")

    logger.info("\n💡 INTERPRETATION:")
    dynamic_return = (dynamic_day100/current_price-1)*100
    static_return = (static_day100/current_price-1)*100

    if abs(dynamic_return - static_return) > 5:
        logger.info("   ⚠️ Dynamic và Static khác biệt lớn (>5%)")
        if dynamic_return < static_return:
            logger.info("   → Dynamic nhận diện xu hướng giảm ngắn hạn")
            logger.info("   → Static giữ trend dài hạn")
            logger.info("   → Ensemble cân bằng giữa 2 quan điểm")
        else:
            logger.info("   → Dynamic nhận diện cơ hội tăng ngắn hạn")
            logger.info("   → Static thận trọng hơn")
            logger.info("   → Ensemble cân bằng rủi ro")
    else:
        logger.info("   ✅ Dynamic và Static đồng thuận")
        logger.info("   → Cả ngắn hạn và dài hạn đều cùng xu hướng")
        logger.info("   → Forecast có độ tin cậy cao")

    logger.info("\n" + "=" * 70)


if __name__ == "__main__":
    ticker = sys.argv[1] if len(sys.argv) > 1 else 'FPT'
    visualize_ensemble_breakdown(ticker=ticker)
