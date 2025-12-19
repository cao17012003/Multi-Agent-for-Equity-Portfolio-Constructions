#!/usr/bin/env python3
"""
Test and Evaluate Three-Layer Pipeline Model.

This script:
1. Trains the three-layer model on a ticker
2. Generates forecasts for multiple horizons
3. Visualizes results
4. Compares with existing models

Usage:
    python scripts/test_threelayer_model.py --ticker FPT
    python scripts/test_threelayer_model.py --ticker FPT --horizon 50
"""

import sys
import argparse
import logging
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parent.parent))

import numpy as np
import pandas as pd
import matplotlib.pyplot as plt

from src.agents.ml_predictor_threelayer import (
    get_threelayer_predictor,
    train_threelayer_model,
    ThreeLayerPrediction
)
from src.agents.ml_predictor_hybrid import get_hybrid_predictor
from src.settings import PRICES_DIR

# Configure logging
logging.basicConfig(
    level=logging.INFO,
    format='%(asctime)s - %(levelname)s - %(message)s'
)
logger = logging.getLogger(__name__)


def visualize_forecast(
    ticker: str,
    df: pd.DataFrame,
    prediction: ThreeLayerPrediction,
    save_path: Path = None
):
    """
    Visualize the three-layer forecast.

    Args:
        ticker: Ticker symbol
        df: Historical price DataFrame
        prediction: ThreeLayerPrediction object
        save_path: Optional path to save plot
    """
    fig, axes = plt.subplots(2, 1, figsize=(14, 10))

    # === PLOT 1: Full Forecast with Uncertainty ===
    ax1 = axes[0]

    # Historical prices
    historical_dates = df.index[-100:]
    historical_prices = df['Close'].values[-100:]

    # Forecast dates
    last_date = df.index[-1]
    forecast_dates = pd.date_range(
        start=last_date,
        periods=prediction.horizon + 1,
        freq='D'
    )[1:]

    # Plot historical
    ax1.plot(historical_dates, historical_prices, 'b-', label='Historical', linewidth=2)

    # Plot ensemble forecast
    ax1.plot(
        forecast_dates,
        prediction.ensemble_forecast,
        'r-',
        label='Ensemble Forecast',
        linewidth=2
    )

    # Plot uncertainty bands
    ax1.fill_between(
        forecast_dates,
        prediction.lower_band,
        prediction.upper_band,
        alpha=0.2,
        color='red',
        label='Uncertainty Band (±15%)'
    )

    # Plot static (trend-only) forecast
    ax1.plot(
        forecast_dates,
        prediction.static_forecast,
        'g--',
        label='Static (Trend Only)',
        linewidth=1.5,
        alpha=0.7
    )

    ax1.axvline(x=last_date, color='black', linestyle='--', alpha=0.5, label='Today')
    ax1.set_xlabel('Date', fontsize=12)
    ax1.set_ylabel('Price', fontsize=12)
    ax1.set_title(f'{ticker} - Three-Layer Forecast ({prediction.horizon} days)', fontsize=14, fontweight='bold')
    ax1.legend(loc='best', fontsize=10)
    ax1.grid(True, alpha=0.3)

    # === PLOT 2: Forecast Components Comparison ===
    ax2 = axes[1]

    days = np.arange(1, prediction.horizon + 1)

    ax2.plot(days, prediction.dynamic_forecast, 'r-', label='Dynamic (Full Pipeline)', linewidth=2)
    ax2.plot(days, prediction.static_forecast, 'g-', label='Static (Trend Only)', linewidth=2)
    ax2.plot(days, prediction.ensemble_forecast, 'b-', label='Ensemble (Weighted)', linewidth=2, alpha=0.8)

    ax2.axhline(y=df['Close'].iloc[-1], color='black', linestyle='--', alpha=0.5, label='Current Price')

    ax2.set_xlabel('Days Ahead', fontsize=12)
    ax2.set_ylabel('Price', fontsize=12)
    ax2.set_title('Forecast Components Comparison', fontsize=14, fontweight='bold')
    ax2.legend(loc='best', fontsize=10)
    ax2.grid(True, alpha=0.3)

    plt.tight_layout()

    if save_path:
        plt.savefig(save_path, dpi=150, bbox_inches='tight')
        logger.info(f"📊 Plot saved to {save_path}")

    plt.show()


def compare_with_hybrid(ticker: str, df: pd.DataFrame, vnindex_df: pd.DataFrame = None):
    """
    Compare three-layer model with existing hybrid model.

    Args:
        ticker: Ticker symbol
        df: Price DataFrame
        vnindex_df: VN-Index DataFrame
    """
    logger.info("\n" + "=" * 70)
    logger.info("🔄 COMPARING MODELS")
    logger.info("=" * 70)

    # Get three-layer prediction
    threelayer = get_threelayer_predictor(ticker)
    tl_pred = threelayer.predict(df, vnindex_df, horizon=5)

    logger.info(f"\n📊 Three-Layer Model:")
    logger.info(f"   Direction: {tl_pred.direction}")
    logger.info(f"   Confidence: {tl_pred.confidence:.2%}")
    logger.info(f"   Regime: {tl_pred.regime}")
    logger.info(f"   5-day forecast: {tl_pred.ensemble_forecast[4]:.2f}")

    # Get hybrid prediction (if available)
    try:
        hybrid = get_hybrid_predictor()
        if hybrid.is_trained or hybrid._load_model():
            hybrid_pred = hybrid.predict(ticker, df, vnindex_df)

            logger.info(f"\n📊 Hybrid Model (SVR + XGBoost):")
            logger.info(f"   Direction: {hybrid_pred.direction}")
            logger.info(f"   Confidence: {hybrid_pred.confidence:.2%}")
            logger.info(f"   Up Probability: {hybrid_pred.up_probability:.2%}")

            # Compare
            logger.info(f"\n🔍 COMPARISON:")
            agreement = tl_pred.direction == hybrid_pred.direction
            logger.info(f"   Agreement: {'✅ YES' if agreement else '❌ NO'}")

            if agreement:
                logger.info(f"   → Both models predict {tl_pred.direction}")
                logger.info(f"   → Higher confidence signal!")
            else:
                logger.info(f"   → Three-Layer: {tl_pred.direction} ({tl_pred.confidence:.0%})")
                logger.info(f"   → Hybrid: {hybrid_pred.direction} ({hybrid_pred.confidence:.0%})")
                logger.info(f"   → Consider HOLD or deeper analysis")

        else:
            logger.info("\n⚠️ Hybrid model not trained yet")

    except Exception as e:
        logger.warning(f"⚠️ Could not load hybrid model: {e}")


def evaluate_forecast_quality(
    ticker: str,
    df: pd.DataFrame,
    vnindex_df: pd.DataFrame = None,
    test_horizon: int = 20
):
    """
    Evaluate forecast quality on historical data.

    Args:
        ticker: Ticker symbol
        df: Full price DataFrame
        vnindex_df: VN-Index DataFrame
        test_horizon: Number of days to test ahead
    """
    logger.info("\n" + "=" * 70)
    logger.info("📈 EVALUATING FORECAST QUALITY (Walk-Forward)")
    logger.info("=" * 70)

    if len(df) < 150:
        logger.warning("Not enough data for walk-forward evaluation")
        return

    # Split: train on first 80%, test on last 20%
    split_idx = int(len(df) * 0.8)
    train_df = df.iloc[:split_idx]

    # Train model on training set
    predictor = get_threelayer_predictor(ticker)
    predictor.train(train_df, vnindex_df, lookback=100)

    # Walk forward on test set
    errors = []
    directions_correct = []

    test_df = df.iloc[split_idx:]

    for i in range(0, len(test_df) - test_horizon, 5):  # Step by 5 days
        # Use data up to current point
        current_df = df.iloc[:split_idx + i]

        # Make prediction
        pred = predictor.predict(current_df, vnindex_df, horizon=test_horizon)

        # Get actual future price
        if split_idx + i + test_horizon < len(df):
            actual_price = df['Close'].iloc[split_idx + i + test_horizon]
            forecast_price = pred.ensemble_forecast[test_horizon - 1]

            # Compute error
            error = abs(actual_price - forecast_price) / actual_price
            errors.append(error)

            # Check direction
            current_price = current_df['Close'].iloc[-1]
            actual_direction = "UP" if actual_price > current_price else "DOWN"
            forecast_direction = "UP" if forecast_price > current_price else "DOWN"
            directions_correct.append(actual_direction == forecast_direction)

    if errors:
        mape = np.mean(errors) * 100
        direction_accuracy = np.mean(directions_correct) * 100

        logger.info(f"\n📊 FORECAST QUALITY METRICS:")
        logger.info(f"   MAPE ({test_horizon}-day): {mape:.2f}%")
        logger.info(f"   Direction Accuracy: {direction_accuracy:.1f}%")
        logger.info(f"   Test samples: {len(errors)}")

        if mape < 10:
            logger.info(f"   ✅ Excellent forecast quality (MAPE < 10%)")
        elif mape < 15:
            logger.info(f"   ✅ Good forecast quality (MAPE < 15%)")
        elif mape < 20:
            logger.info(f"   ⚠️ Moderate forecast quality (MAPE < 20%)")
        else:
            logger.info(f"   ❌ Poor forecast quality (MAPE >= 20%)")

        if direction_accuracy > 60:
            logger.info(f"   ✅ Good directional prediction (> 60%)")
        elif direction_accuracy > 50:
            logger.info(f"   ⚠️ Moderate directional prediction (> 50%)")
        else:
            logger.info(f"   ❌ Poor directional prediction (<= 50%)")


def main():
    parser = argparse.ArgumentParser(description='Test Three-Layer Pipeline Model')
    parser.add_argument(
        '--ticker',
        type=str,
        required=True,
        help='Ticker symbol to test (e.g., FPT)'
    )
    parser.add_argument(
        '--horizon',
        type=int,
        default=100,
        help='Forecast horizon in days (default: 100)'
    )
    parser.add_argument(
        '--no-plot',
        action='store_true',
        help='Skip visualization'
    )
    parser.add_argument(
        '--compare',
        action='store_true',
        help='Compare with hybrid model'
    )
    parser.add_argument(
        '--evaluate',
        action='store_true',
        help='Evaluate forecast quality on historical data'
    )

    args = parser.parse_args()
    ticker = args.ticker.upper()

    # Load data
    price_file = PRICES_DIR / f"{ticker}.parquet"
    if not price_file.exists():
        logger.error(f"❌ Price data not found: {price_file}")
        sys.exit(1)

    df = pd.read_parquet(price_file)
    logger.info(f"✅ Loaded {len(df)} days of price data for {ticker}")

    # Load VN-Index
    vnindex_df = None
    vnindex_path = PRICES_DIR / "VNINDEX.parquet"
    if vnindex_path.exists():
        vnindex_df = pd.read_parquet(vnindex_path)
        logger.info(f"✅ Loaded VN-Index data")

    # Train model
    logger.info("\n" + "=" * 70)
    logger.info(f"🚀 TRAINING THREE-LAYER MODEL FOR {ticker}")
    logger.info("=" * 70)

    metrics = train_threelayer_model(ticker, retrain=True, lookback=100)

    # Make prediction
    logger.info("\n" + "=" * 70)
    logger.info(f"🔮 GENERATING {args.horizon}-DAY FORECAST")
    logger.info("=" * 70)

    predictor = get_threelayer_predictor(ticker)
    prediction = predictor.predict(df, vnindex_df, horizon=args.horizon)

    logger.info(f"\n📊 FORECAST RESULTS:")
    logger.info(f"   Ticker: {prediction.ticker}")
    logger.info(f"   Horizon: {prediction.horizon} days")
    logger.info(f"   Regime: {prediction.regime.upper()}")
    logger.info(f"   5-day Direction: {prediction.direction}")
    logger.info(f"   Confidence: {prediction.confidence:.2%}")
    logger.info(f"   Current Price: {df['Close'].iloc[-1]:.2f}")
    logger.info(f"   5-day Forecast: {prediction.ensemble_forecast[4]:.2f}")
    logger.info(f"   {args.horizon}-day Forecast: {prediction.ensemble_forecast[-1]:.2f}")

    # Visualize
    if not args.no_plot:
        output_dir = Path("outputs/threelayer_forecasts")
        output_dir.mkdir(parents=True, exist_ok=True)
        save_path = output_dir / f"{ticker}_forecast_{args.horizon}d.png"

        visualize_forecast(ticker, df, prediction, save_path=save_path)

    # Compare with hybrid
    if args.compare:
        compare_with_hybrid(ticker, df, vnindex_df)

    # Evaluate quality
    if args.evaluate:
        evaluate_forecast_quality(ticker, df, vnindex_df, test_horizon=20)

    logger.info("\n" + "=" * 70)
    logger.info("✅ TESTING COMPLETE")
    logger.info("=" * 70)


if __name__ == "__main__":
    main()
