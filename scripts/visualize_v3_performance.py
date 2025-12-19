"""
Visualization script để thấy rõ hiệu quả của V3 Model.

Tạo 4 plots:
1. 100-day price forecast với confidence bands
2. Walk-forward validation (accuracy over time)
3. RMSE và MAPE evolution
4. Comparison: V3 vs Actual vs Simple trend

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


def visualize_v3_comprehensive(ticker='FPT'):
    """
    Tạo comprehensive visualization cho V3 model.

    Args:
        ticker: Stock ticker to visualize
    """
    logger.info("=" * 70)
    logger.info(f"📊 V3 MODEL VISUALIZATION: {ticker}")
    logger.info("=" * 70)

    # Load data
    logger.info("\n📥 Loading data...")
    df = pd.read_parquet(f'data/prices/{ticker}.parquet').reset_index()
    vnindex_df = pd.read_parquet('data/prices/VNINDEX.parquet').reset_index()

    df = df.sort_values('Date').reset_index(drop=True)
    vnindex_df = vnindex_df.sort_values('Date').reset_index(drop=True)

    logger.info(f"   Data: {len(df)} days")
    logger.info(f"   Period: {df['Date'].min()} to {df['Date'].max()}")

    # Train model
    logger.info("\n🔧 Training V3 model...")
    model = ThreeLayerPriceForecastV3(ticker=ticker)

    metrics = model.train(
        df=df,
        vnindex_df=vnindex_df,
        lookback=None,  # Use all data
        horizon=100,
        mode='fast'
    )

    # Make forecast
    logger.info("\n🔮 Making 100-day forecast...")
    forecast = model.predict(df, vnindex_df, horizon=100)

    # Create comprehensive plot
    logger.info("\n📊 Creating visualization...")
    fig = plt.figure(figsize=(20, 12))

    # Define colors
    color_actual = '#2E86AB'
    color_forecast = '#A23B72'
    color_band = '#F18F01'
    color_dynamic = '#C73E1D'
    color_static = '#6A994E'

    # ========================================================================
    # PLOT 1: 100-Day Forecast với Confidence Bands
    # ========================================================================
    ax1 = plt.subplot(2, 2, 1)

    # Historical data (last 200 days)
    historical_window = 200
    hist_prices = df['Close'].iloc[-historical_window:].values
    hist_dates = pd.to_datetime(df['Date'].iloc[-historical_window:])

    # Forecast dates
    last_date = pd.to_datetime(df['Date'].iloc[-1])
    forecast_dates = pd.date_range(
        start=last_date + timedelta(days=1),
        periods=100,
        freq='D'
    )

    # Plot historical
    ax1.plot(hist_dates, hist_prices,
             color=color_actual, linewidth=2, label='Historical', alpha=0.8)

    # Plot forecast
    ax1.plot(forecast_dates, forecast.price_trajectory,
             color=color_forecast, linewidth=2.5, label='V3 Forecast (Ensemble)',
             linestyle='-', marker='o', markersize=2, markevery=10)

    # Plot confidence bands
    ax1.fill_between(forecast_dates,
                     forecast.lower_band,
                     forecast.upper_band,
                     color=color_band, alpha=0.2, label='95% Confidence Band')

    # Plot expert components
    ax1.plot(forecast_dates, forecast.dynamic_forecast,
             color=color_dynamic, linewidth=1, alpha=0.5,
             linestyle='--', label='Dynamic Expert (70%)')
    ax1.plot(forecast_dates, forecast.static_forecast,
             color=color_static, linewidth=1, alpha=0.5,
             linestyle='--', label='Static Expert (25%)')

    # Mark current day
    ax1.axvline(x=last_date, color='black', linestyle='--',
                linewidth=1.5, alpha=0.7, label='Today')

    # Annotations for key points
    current_price = df['Close'].iloc[-1]
    forecast_100d = forecast.price_trajectory[99]

    ax1.annotate(f'Current\n{current_price:.2f}',
                xy=(last_date, current_price),
                xytext=(-50, 20), textcoords='offset points',
                bbox=dict(boxstyle='round,pad=0.5', facecolor='yellow', alpha=0.7),
                arrowprops=dict(arrowstyle='->', connectionstyle='arc3,rad=0'))

    ax1.annotate(f'Day 100\n{forecast_100d:.2f}\n({(forecast_100d/current_price-1)*100:+.1f}%)',
                xy=(forecast_dates[99], forecast_100d),
                xytext=(20, -50), textcoords='offset points',
                bbox=dict(boxstyle='round,pad=0.5', facecolor='lightgreen', alpha=0.7),
                arrowprops=dict(arrowstyle='->', connectionstyle='arc3,rad=0'))

    ax1.set_xlabel('Date', fontsize=11, fontweight='bold')
    ax1.set_ylabel('Price (VND)', fontsize=11, fontweight='bold')
    ax1.set_title(f'{ticker}: 100-Day Price Forecast\n'
                 f'RMSE: {forecast.rmse:.2f}, MAPE: {forecast.mape*100:.1f}%, '
                 f'Regime: {forecast.regime.upper()}',
                 fontsize=13, fontweight='bold')
    ax1.legend(loc='upper left', fontsize=9)
    ax1.grid(True, alpha=0.3, linestyle='--')
    ax1.xaxis.set_major_formatter(mdates.DateFormatter('%Y-%m-%d'))
    plt.setp(ax1.xaxis.get_majorticklabels(), rotation=45, ha='right')

    # ========================================================================
    # PLOT 2: Walk-Forward Validation (Multi-Window)
    # ========================================================================
    ax2 = plt.subplot(2, 2, 2)

    logger.info("   Computing walk-forward validation...")

    # Test với nhiều windows
    test_windows = 5
    window_size = 100

    mapes = []
    rmses = []
    window_labels = []

    for i in range(test_windows):
        # Get training data up to window i
        split_idx = len(df) - (test_windows - i) * window_size - 100

        if split_idx < 500:  # Need minimum data
            continue

        df_train = df.iloc[:split_idx].copy()
        actual_prices = df['Close'].iloc[split_idx:split_idx+100].values

        if len(actual_prices) < 100:
            continue

        # Train and predict
        temp_model = ThreeLayerPriceForecastV3(ticker=f"{ticker}_temp")
        try:
            temp_model.train(df_train, vnindex_df, lookback=500, horizon=100, mode='fast')
            temp_forecast = temp_model.predict(df_train, vnindex_df, horizon=100)

            # Compute metrics
            rmse = np.sqrt(np.mean((actual_prices - temp_forecast.price_trajectory)**2))
            mape = np.mean(np.abs((actual_prices - temp_forecast.price_trajectory) / actual_prices)) * 100

            mapes.append(mape)
            rmses.append(rmse)

            window_date = df['Date'].iloc[split_idx]
            window_labels.append(f"{pd.to_datetime(window_date).strftime('%Y-%m')}")

        except Exception as e:
            logger.warning(f"   Skip window {i}: {e}")
            continue

    # Plot walk-forward results
    x_pos = np.arange(len(window_labels))

    ax2_twin = ax2.twinx()

    bars1 = ax2.bar(x_pos - 0.2, mapes, 0.4, label='MAPE (%)',
                   color=color_forecast, alpha=0.7)
    bars2 = ax2_twin.bar(x_pos + 0.2, rmses, 0.4, label='RMSE',
                        color=color_actual, alpha=0.7)

    # Add value labels on bars
    for i, (m, r) in enumerate(zip(mapes, rmses)):
        ax2.text(i - 0.2, m + 1, f'{m:.1f}%', ha='center', va='bottom', fontsize=8)
        ax2_twin.text(i + 0.2, r + 1, f'{r:.1f}', ha='center', va='bottom', fontsize=8)

    ax2.set_xlabel('Test Window (Month)', fontsize=11, fontweight='bold')
    ax2.set_ylabel('MAPE (%)', fontsize=11, fontweight='bold', color=color_forecast)
    ax2_twin.set_ylabel('RMSE', fontsize=11, fontweight='bold', color=color_actual)

    ax2.set_title('Walk-Forward Validation\n(5 Different Test Windows)',
                 fontsize=13, fontweight='bold')
    ax2.set_xticks(x_pos)
    ax2.set_xticklabels(window_labels, rotation=45, ha='right')
    ax2.legend(loc='upper left', fontsize=9)
    ax2_twin.legend(loc='upper right', fontsize=9)
    ax2.grid(True, alpha=0.3, axis='y', linestyle='--')
    ax2.tick_params(axis='y', labelcolor=color_forecast)
    ax2_twin.tick_params(axis='y', labelcolor=color_actual)

    # Add average line
    if len(mapes) > 0:
        ax2.axhline(y=np.mean(mapes), color='red', linestyle='--',
                   linewidth=1.5, label=f'Avg MAPE: {np.mean(mapes):.1f}%', alpha=0.7)

    # ========================================================================
    # PLOT 3: Comparison - V3 vs Actual vs Simple Baseline
    # ========================================================================
    ax3 = plt.subplot(2, 2, 3)

    # Use last 100 days as test set
    test_actual = df['Close'].iloc[-100:].values
    test_dates = pd.to_datetime(df['Date'].iloc[-100:])

    # Get V3 forecast (retrain on data up to -100)
    df_train_for_test = df.iloc[:-100].copy()

    logger.info("   Training V3 for comparison test...")
    test_model = ThreeLayerPriceForecastV3(ticker=f"{ticker}_test")
    test_model.train(df_train_for_test, vnindex_df, lookback=500, horizon=100, mode='fast')
    test_forecast = test_model.predict(df_train_for_test, vnindex_df, horizon=100)

    # Simple baseline: Linear extrapolation
    train_prices = df['Close'].iloc[-200:-100].values
    slope = (train_prices[-1] - train_prices[0]) / len(train_prices)
    baseline = train_prices[-1] + slope * np.arange(1, 101)

    # Plot
    ax3.plot(test_dates, test_actual, color='green', linewidth=2.5,
            label='Actual Prices', marker='o', markersize=3, markevery=10)
    ax3.plot(test_dates, test_forecast.price_trajectory,
            color=color_forecast, linewidth=2, label='V3 Forecast',
            linestyle='--', marker='s', markersize=3, markevery=10)
    ax3.plot(test_dates, baseline, color='gray', linewidth=1.5,
            label='Simple Linear Baseline', linestyle=':', alpha=0.7)

    # Compute metrics
    v3_rmse = np.sqrt(np.mean((test_actual - test_forecast.price_trajectory)**2))
    v3_mape = np.mean(np.abs((test_actual - test_forecast.price_trajectory) / test_actual)) * 100
    baseline_rmse = np.sqrt(np.mean((test_actual - baseline)**2))
    baseline_mape = np.mean(np.abs((test_actual - baseline) / test_actual)) * 100

    # Add metrics text box
    metrics_text = (
        f'V3 Model:\n'
        f'  RMSE: {v3_rmse:.2f}\n'
        f'  MAPE: {v3_mape:.1f}%\n\n'
        f'Baseline:\n'
        f'  RMSE: {baseline_rmse:.2f}\n'
        f'  MAPE: {baseline_mape:.1f}%\n\n'
        f'Improvement:\n'
        f'  RMSE: {(1-v3_rmse/baseline_rmse)*100:+.1f}%\n'
        f'  MAPE: {(1-v3_mape/baseline_mape)*100:+.1f}%'
    )

    ax3.text(0.02, 0.98, metrics_text, transform=ax3.transAxes,
            fontsize=9, verticalalignment='top',
            bbox=dict(boxstyle='round', facecolor='wheat', alpha=0.8))

    ax3.set_xlabel('Date', fontsize=11, fontweight='bold')
    ax3.set_ylabel('Price (VND)', fontsize=11, fontweight='bold')
    ax3.set_title('V3 vs Actual vs Simple Baseline\n(Last 100 Days Test)',
                 fontsize=13, fontweight='bold')
    ax3.legend(loc='upper right', fontsize=9)
    ax3.grid(True, alpha=0.3, linestyle='--')
    ax3.xaxis.set_major_formatter(mdates.DateFormatter('%Y-%m-%d'))
    plt.setp(ax3.xaxis.get_majorticklabels(), rotation=45, ha='right')

    # ========================================================================
    # PLOT 4: Error Distribution và Forecast Uncertainty
    # ========================================================================
    ax4 = plt.subplot(2, 2, 4)

    # Compute prediction errors
    errors = test_actual - test_forecast.price_trajectory
    error_pct = (errors / test_actual) * 100

    # Create histogram
    n, bins, patches = ax4.hist(error_pct, bins=20, color=color_forecast,
                                alpha=0.7, edgecolor='black')

    # Color bars based on error magnitude
    for i, patch in enumerate(patches):
        if abs(bins[i]) < 5:
            patch.set_facecolor('green')
            patch.set_alpha(0.7)
        elif abs(bins[i]) < 10:
            patch.set_facecolor('yellow')
            patch.set_alpha(0.7)
        else:
            patch.set_facecolor('red')
            patch.set_alpha(0.7)

    # Add statistics
    mean_error = np.mean(error_pct)
    std_error = np.std(error_pct)

    ax4.axvline(x=mean_error, color='red', linestyle='--', linewidth=2,
               label=f'Mean Error: {mean_error:.2f}%')
    ax4.axvline(x=mean_error - std_error, color='orange', linestyle=':',
               linewidth=1.5, alpha=0.7)
    ax4.axvline(x=mean_error + std_error, color='orange', linestyle=':',
               linewidth=1.5, alpha=0.7, label=f'±1 Std: {std_error:.2f}%')

    # Add accuracy zones
    ax4.axvspan(-5, 5, alpha=0.1, color='green', label='High Accuracy (±5%)')
    ax4.axvspan(-10, -5, alpha=0.1, color='yellow')
    ax4.axvspan(5, 10, alpha=0.1, color='yellow', label='Medium Accuracy (±5-10%)')

    # Stats text
    stats_text = (
        f'Error Statistics:\n'
        f'  Mean: {mean_error:.2f}%\n'
        f'  Std: {std_error:.2f}%\n'
        f'  Min: {np.min(error_pct):.2f}%\n'
        f'  Max: {np.max(error_pct):.2f}%\n\n'
        f'Accuracy:\n'
        f'  Within ±5%: {np.sum(np.abs(error_pct) < 5)/len(error_pct)*100:.1f}%\n'
        f'  Within ±10%: {np.sum(np.abs(error_pct) < 10)/len(error_pct)*100:.1f}%'
    )

    ax4.text(0.98, 0.98, stats_text, transform=ax4.transAxes,
            fontsize=9, verticalalignment='top', horizontalalignment='right',
            bbox=dict(boxstyle='round', facecolor='lightblue', alpha=0.8))

    ax4.set_xlabel('Prediction Error (%)', fontsize=11, fontweight='bold')
    ax4.set_ylabel('Frequency', fontsize=11, fontweight='bold')
    ax4.set_title('Forecast Error Distribution\n(100 Test Days)',
                 fontsize=13, fontweight='bold')
    ax4.legend(loc='upper left', fontsize=8)
    ax4.grid(True, alpha=0.3, axis='y', linestyle='--')

    # ========================================================================
    # Final adjustments
    # ========================================================================
    plt.suptitle(f'{ticker} - V3 Model Performance Analysis (100-Day Forecasting)',
                fontsize=16, fontweight='bold', y=0.995)

    plt.tight_layout(rect=[0, 0, 1, 0.99])

    # Save
    output_path = Path('outputs') / f'{ticker}_V3_Comprehensive_Analysis.png'
    output_path.parent.mkdir(exist_ok=True)
    plt.savefig(output_path, dpi=150, bbox_inches='tight')
    logger.info(f"\n💾 Saved: {output_path}")

    # Show
    plt.show()

    # Print summary
    logger.info("\n" + "=" * 70)
    logger.info("📊 PERFORMANCE SUMMARY")
    logger.info("=" * 70)
    logger.info(f"\n✅ V3 Model Metrics:")
    logger.info(f"   Training RMSE: {forecast.rmse:.2f}")
    logger.info(f"   Training MAPE: {forecast.mape*100:.1f}%")
    logger.info(f"\n✅ Test Performance (Last 100 days):")
    logger.info(f"   V3 RMSE: {v3_rmse:.2f}")
    logger.info(f"   V3 MAPE: {v3_mape:.1f}%")
    logger.info(f"   Baseline RMSE: {baseline_rmse:.2f}")
    logger.info(f"   Baseline MAPE: {baseline_mape:.1f}%")
    logger.info(f"\n🎯 V3 Improvement over Baseline:")
    logger.info(f"   RMSE: {(1-v3_rmse/baseline_rmse)*100:+.1f}%")
    logger.info(f"   MAPE: {(1-v3_mape/baseline_mape)*100:+.1f}%")
    logger.info(f"\n📈 Forecast Quality:")
    logger.info(f"   Expected Return (100d): {(forecast_100d/current_price-1)*100:+.1f}%")
    logger.info(f"   Mean Error: {mean_error:.2f}%")
    logger.info(f"   Error Std: {std_error:.2f}%")
    logger.info(f"   Accuracy within ±5%: {np.sum(np.abs(error_pct) < 5)/len(error_pct)*100:.1f}%")
    logger.info(f"   Accuracy within ±10%: {np.sum(np.abs(error_pct) < 10)/len(error_pct)*100:.1f}%")
    logger.info("\n" + "=" * 70)


if __name__ == "__main__":
    visualize_v3_comprehensive(ticker='FPT')
