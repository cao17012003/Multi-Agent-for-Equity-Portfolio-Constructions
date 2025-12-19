"""
Test script for V3 100-Day Price Forecasting Model.

This script:
1. Trains V3 model on FPT
2. Makes 100-day price forecast
3. Evaluates with RMSE and MAPE metrics
4. Visualizes results

Usage:
    python scripts/test_v3_100d_forecast.py
"""

import sys
import logging
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parent.parent))

import numpy as np
import pandas as pd
import matplotlib.pyplot as plt
from vnstock3 import Vnstock

from src.agents.ml_predictor_threelayer_v3 import (
    train_v3_100d_model,
    get_v3_100d_predictor
)

logging.basicConfig(level=logging.INFO, format='%(message)s')
logger = logging.getLogger(__name__)


def test_v3_model(ticker='FPT', mode='fast'):
    """
    Test V3 100-day price forecasting model.

    Args:
        ticker: Stock ticker
        mode: Training mode ('fast' or 'optimized')
    """
    logger.info("=" * 70)
    logger.info("🧪 TESTING V3: 100-DAY PRICE FORECASTING MODEL")
    logger.info("=" * 70)
    logger.info(f"   Ticker: {ticker}")
    logger.info(f"   Mode: {mode.upper()}")
    logger.info(f"   Task: PRICE FORECASTING (Regression)")
    logger.info(f"   Horizon: 100 days")
    logger.info(f"   Metrics: RMSE, MAPE")
    logger.info("=" * 70)
    logger.info("")

    # Fetch data
    logger.info(f"📥 Fetching data for {ticker}...")
    stock = Vnstock().stock(symbol=ticker, source='VCI')
    df = stock.quote.history(start='2020-01-01', end='2025-12-17')

    vnindex = Vnstock().stock(symbol='VNINDEX', source='VCI')
    vnindex_df = vnindex.quote.history(start='2020-01-01', end='2025-12-17')

    logger.info(f"   Total data: {len(df)} days")
    logger.info("")

    # Train model
    logger.info("🔧 TRAINING MODEL...")
    logger.info("-" * 70)
    metrics = train_v3_100d_model(
        ticker=ticker,
        retrain=True,
        lookback=None,  # Use ALL data
        mode=mode
    )

    # Load trained model
    logger.info("")
    logger.info("🔮 MAKING 100-DAY FORECAST...")
    logger.info("-" * 70)
    predictor = get_v3_100d_predictor(ticker)

    # Make prediction
    forecast = predictor.predict(df, vnindex_df, horizon=100)

    # Display results
    logger.info("")
    logger.info("=" * 70)
    logger.info("📊 FORECAST RESULTS")
    logger.info("=" * 70)
    logger.info(f"\n✅ MODEL TRAINED SUCCESSFULLY")
    logger.info(f"   Training RMSE: {forecast.rmse:.4f}")
    logger.info(f"   Training MAPE: {forecast.mape:.2%}")
    logger.info(f"   Market regime: {forecast.regime.upper()}")
    logger.info("")
    logger.info(f"🔮 100-DAY FORECAST:")
    logger.info(f"   Current price: {df['Close'].iloc[-1]:.2f}")
    logger.info(f"   Day 20 forecast: {forecast.price_trajectory[19]:.2f}")
    logger.info(f"   Day 50 forecast: {forecast.price_trajectory[49]:.2f}")
    logger.info(f"   Day 100 forecast: {forecast.price_trajectory[99]:.2f}")
    logger.info("")
    logger.info(f"   Total return (100 days): {(forecast.price_trajectory[99] / df['Close'].iloc[-1] - 1) * 100:+.2f}%")
    logger.info("")
    logger.info(f"📈 PRICE TRAJECTORY SUMMARY:")
    logger.info(f"   Min price: {forecast.price_trajectory.min():.2f} (Day {forecast.price_trajectory.argmin() + 1})")
    logger.info(f"   Max price: {forecast.price_trajectory.max():.2f} (Day {forecast.price_trajectory.argmax() + 1})")
    logger.info(f"   Mean price: {forecast.price_trajectory.mean():.2f}")
    logger.info(f"   Std deviation: {forecast.price_trajectory.std():.2f}")
    logger.info("")

    # Visualize
    logger.info("📊 Generating visualization...")
    visualize_forecast(df, forecast, ticker)

    logger.info("")
    logger.info("=" * 70)
    logger.info("✅ TEST COMPLETE")
    logger.info("=" * 70)

    return forecast


def visualize_forecast(df: pd.DataFrame, forecast, ticker: str):
    """
    Visualize 100-day price forecast.

    Args:
        df: Historical price data
        forecast: PriceForecast100D object
        ticker: Stock ticker
    """
    import matplotlib.pyplot as plt
    import matplotlib.dates as mdates
    from datetime import datetime, timedelta

    # Create figure
    fig, (ax1, ax2) = plt.subplots(2, 1, figsize=(14, 10))
    fig.suptitle(f'{ticker}: 100-Day Price Forecast (V3 Model)', fontsize=16, fontweight='bold')

    # Plot 1: Historical + Forecast
    historical_days = 200  # Show last 200 days of history
    historical_prices = df['Close'].iloc[-historical_days:].values
    historical_dates = pd.date_range(end=datetime.now(), periods=historical_days, freq='D')

    # Forecast dates (next 100 days)
    forecast_dates = pd.date_range(start=datetime.now() + timedelta(days=1), periods=100, freq='D')

    ax1.plot(historical_dates, historical_prices, 'b-', linewidth=1.5, label='Historical', alpha=0.7)
    ax1.plot(forecast_dates, forecast.price_trajectory, 'r-', linewidth=2, label='Forecast (Ensemble)', alpha=0.8)
    ax1.fill_between(forecast_dates, forecast.lower_band, forecast.upper_band, color='red', alpha=0.2, label='95% CI')

    # Add expert forecasts
    ax1.plot(forecast_dates, forecast.dynamic_forecast, 'g--', linewidth=1, label='Dynamic (70%)', alpha=0.5)
    ax1.plot(forecast_dates, forecast.static_forecast, 'orange', linestyle='--', linewidth=1, label='Static (25%)', alpha=0.5)

    ax1.axvline(x=datetime.now(), color='black', linestyle='--', linewidth=1, alpha=0.5)
    ax1.text(datetime.now(), ax1.get_ylim()[1] * 0.95, ' Today', fontsize=10)

    ax1.set_xlabel('Date', fontsize=12)
    ax1.set_ylabel('Price (VND)', fontsize=12)
    ax1.set_title(f'Price Trajectory (RMSE: {forecast.rmse:.4f}, MAPE: {forecast.mape:.2%})', fontsize=12)
    ax1.legend(loc='best', fontsize=10)
    ax1.grid(True, alpha=0.3)
    ax1.xaxis.set_major_formatter(mdates.DateFormatter('%Y-%m-%d'))
    plt.setp(ax1.xaxis.get_majorticklabels(), rotation=45)

    # Plot 2: Returns distribution
    current_price = df['Close'].iloc[-1]
    returns = (forecast.price_trajectory - current_price) / current_price * 100

    ax2.plot(range(1, 101), returns, 'b-', linewidth=2)
    ax2.fill_between(range(1, 101), returns, 0, where=(returns >= 0), color='green', alpha=0.3, label='Profit')
    ax2.fill_between(range(1, 101), returns, 0, where=(returns < 0), color='red', alpha=0.3, label='Loss')
    ax2.axhline(y=0, color='black', linestyle='--', linewidth=1, alpha=0.5)

    ax2.set_xlabel('Day', fontsize=12)
    ax2.set_ylabel('Return (%)', fontsize=12)
    ax2.set_title(f'Expected Returns Over 100 Days (Regime: {forecast.regime.upper()})', fontsize=12)
    ax2.legend(loc='best', fontsize=10)
    ax2.grid(True, alpha=0.3)

    # Add annotations for key points
    days_to_annotate = [19, 49, 99]  # Day 20, 50, 100
    for day in days_to_annotate:
        ax2.annotate(f'Day {day+1}\n{returns[day]:+.1f}%',
                     xy=(day+1, returns[day]),
                     xytext=(day+1, returns[day] + 5 if returns[day] > 0 else returns[day] - 5),
                     fontsize=9,
                     ha='center',
                     bbox=dict(boxstyle='round,pad=0.3', facecolor='yellow', alpha=0.3),
                     arrowprops=dict(arrowstyle='->', connectionstyle='arc3,rad=0', color='black', alpha=0.5))

    plt.tight_layout()

    # Save plot
    output_dir = Path('outputs')
    output_dir.mkdir(exist_ok=True)
    output_path = output_dir / f'{ticker}_v3_100d_forecast.png'
    plt.savefig(output_path, dpi=150, bbox_inches='tight')
    logger.info(f"   Saved plot: {output_path}")

    # Show plot
    plt.show()


def main():
    """Main test function."""
    try:
        forecast = test_v3_model(ticker='FPT', mode='fast')

        logger.info("\n💡 KEY INSIGHTS:")
        current_price = 140.5  # Approximate current FPT price
        forecast_price = forecast.price_trajectory[99]
        expected_return = (forecast_price / current_price - 1) * 100

        if expected_return > 10:
            logger.info(f"   🚀 STRONG BUY: {expected_return:+.1f}% expected return in 100 days")
        elif expected_return > 5:
            logger.info(f"   ✅ BUY: {expected_return:+.1f}% expected return in 100 days")
        elif expected_return > 0:
            logger.info(f"   ➡️ HOLD: {expected_return:+.1f}% expected return in 100 days")
        else:
            logger.info(f"   ⚠️ CAUTION: {expected_return:+.1f}% expected return in 100 days")

        logger.info(f"\n📋 NEXT STEPS:")
        logger.info(f"   1. Review plot: outputs/{forecast.ticker}_v3_100d_forecast.png")
        logger.info(f"   2. Train on more tickers: python scripts/train_threelayer_v3_model.py --all")
        logger.info(f"   3. Use for trading: Integrate forecast into trading strategy")
        logger.info(f"   4. Monitor: Retrain weekly with new data")

    except Exception as e:
        logger.error(f"\n❌ TEST FAILED: {e}")
        raise


if __name__ == "__main__":
    main()
