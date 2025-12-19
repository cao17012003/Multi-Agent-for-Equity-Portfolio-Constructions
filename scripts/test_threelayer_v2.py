#!/usr/bin/env python3
"""
Test Three-Layer Pipeline V2 - Enhanced Confidence & Direction.

Improvements tested:
1. Advanced feature engineering
2. Dual-head architecture (Regression + Classification)
3. Calibrated probabilities
4. Optimized threshold

Usage:
    python scripts/test_threelayer_v2.py --ticker FPT
"""

import sys
import argparse
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parent.parent))

import logging
import pandas as pd

from src.agents.ml_predictor_threelayer_v2 import (
    train_threelayer_v2_model,
    get_threelayer_v2_predictor
)
from src.settings import PRICES_DIR

# Configure logging
logging.basicConfig(
    level=logging.INFO,
    format='%(asctime)s - %(levelname)s - %(message)s'
)
logger = logging.getLogger(__name__)


def compare_v1_vs_v2(ticker: str):
    """Compare V1 and V2 predictions."""
    logger.info("\n" + "=" * 70)
    logger.info("🔄 COMPARING V1 vs V2")
    logger.info("=" * 70)

    # Load data
    df = pd.read_parquet(PRICES_DIR / f"{ticker}.parquet")
    vnindex_df = None
    vnindex_path = PRICES_DIR / "VNINDEX.parquet"
    if vnindex_path.exists():
        vnindex_df = pd.read_parquet(vnindex_path)

    current_price = df['Close'].iloc[-1]

    # V1 prediction
    try:
        from src.agents.ml_predictor_threelayer import get_threelayer_predictor

        v1_predictor = get_threelayer_predictor(ticker)
        if not v1_predictor.is_trained:
            logger.info("   Training V1 model...")
            from src.agents.ml_predictor_threelayer import train_threelayer_model
            train_threelayer_model(ticker, retrain=True)

        v1_pred = v1_predictor.predict(df, vnindex_df, horizon=5)

        logger.info(f"\n📊 V1 (Original Three-Layer):")
        logger.info(f"   Direction: {v1_pred.direction}")
        logger.info(f"   Confidence: {v1_pred.confidence:.1%}")
        logger.info(f"   5-day forecast: {v1_pred.ensemble_forecast[4]:.2f}")
        logger.info(f"   Change: {((v1_pred.ensemble_forecast[4] / current_price - 1) * 100):.2f}%")

    except Exception as e:
        logger.warning(f"   ⚠️ V1 not available: {e}")
        v1_pred = None

    # V2 prediction
    logger.info(f"\n📊 V2 (Enhanced Confidence & Direction):")
    v2_predictor = get_threelayer_v2_predictor(ticker)
    v2_pred = v2_predictor.predict(df, vnindex_df, horizon=5)

    logger.info(f"   Direction: {v2_pred.direction}")
    logger.info(f"   Confidence: {v2_pred.confidence:.1%}")
    logger.info(f"   Direction Probability: {v2_pred.direction_probability:.1%}")
    logger.info(f"   5-day forecast: {v2_pred.ensemble_forecast[4]:.2f}")
    logger.info(f"   Change: {((v2_pred.ensemble_forecast[4] / current_price - 1) * 100):.2f}%")

    # Comparison
    if v1_pred:
        logger.info(f"\n🔍 IMPROVEMENTS:")

        # Confidence change
        conf_change = (v2_pred.confidence - v1_pred.confidence) * 100
        if conf_change > 0:
            logger.info(f"   ✅ Confidence: +{conf_change:.1f}pp (V2 more confident)")
        else:
            logger.info(f"   ⚠️ Confidence: {conf_change:.1f}pp")

        # Agreement
        if v1_pred.direction == v2_pred.direction:
            logger.info(f"   ✅ Direction: Both agree on {v2_pred.direction}")
        else:
            logger.info(f"   ⚠️ Direction: V1={v1_pred.direction}, V2={v2_pred.direction}")


def evaluate_v2_quality(ticker: str, test_horizon: int = 20):
    """Evaluate V2 forecast quality."""
    logger.info("\n" + "=" * 70)
    logger.info("📈 EVALUATING V2 FORECAST QUALITY")
    logger.info("=" * 70)

    df = pd.read_parquet(PRICES_DIR / f"{ticker}.parquet")

    if len(df) < 200:
        logger.warning("Not enough data for evaluation")
        return

    vnindex_df = None
    vnindex_path = PRICES_DIR / "VNINDEX.parquet"
    if vnindex_path.exists():
        vnindex_df = pd.read_parquet(vnindex_path)

    # Split: train on 80%, test on 20%
    split_idx = int(len(df) * 0.8)
    train_df = df.iloc[:split_idx]

    # Train V2 on training set
    logger.info("   Training V2 on training set...")
    predictor = get_threelayer_v2_predictor(ticker)
    predictor.train(train_df, vnindex_df, lookback=100)

    # Walk forward on test set
    import numpy as np

    direction_correct = []
    direction_probas = []
    direction_trues = []

    test_df = df.iloc[split_idx:]

    for i in range(0, len(test_df) - test_horizon, 5):
        current_df = df.iloc[:split_idx + i]
        pred = predictor.predict(current_df, vnindex_df, horizon=test_horizon)

        if split_idx + i + test_horizon < len(df):
            actual_price = df['Close'].iloc[split_idx + i + test_horizon]
            current_price = current_df['Close'].iloc[-1]

            actual_direction = "UP" if actual_price > current_price else "DOWN"
            forecast_direction = pred.direction

            direction_correct.append(actual_direction == forecast_direction)
            direction_probas.append(pred.direction_probability)
            direction_trues.append(1 if actual_direction == "UP" else 0)

    if direction_correct:
        direction_accuracy = np.mean(direction_correct) * 100

        logger.info(f"\n📊 V2 QUALITY METRICS:")
        logger.info(f"   Direction Accuracy: {direction_accuracy:.1f}%")
        logger.info(f"   Test samples: {len(direction_correct)}")

        # Calibration analysis
        from sklearn.metrics import roc_auc_score, brier_score_loss

        if len(set(direction_trues)) > 1:  # Need both classes
            auc = roc_auc_score(direction_trues, direction_probas)
            brier = brier_score_loss(direction_trues, direction_probas)

            logger.info(f"   Direction AUC: {auc:.3f}")
            logger.info(f"   Brier Score: {brier:.3f} (lower is better, <0.25 is good)")

            if brier < 0.25:
                logger.info(f"   ✅ Well-calibrated probabilities")
            else:
                logger.info(f"   ⚠️ Probabilities may need better calibration")

        # Performance grade
        if direction_accuracy >= 65:
            logger.info(f"   ✅ Excellent direction prediction (>= 65%)")
        elif direction_accuracy >= 60:
            logger.info(f"   ✅ Good direction prediction (>= 60%)")
        elif direction_accuracy >= 55:
            logger.info(f"   ⚠️ Moderate direction prediction (>= 55%)")
        else:
            logger.info(f"   ❌ Poor direction prediction (< 55%)")


def main():
    parser = argparse.ArgumentParser(description='Test Three-Layer V2 Model')
    parser.add_argument(
        '--ticker',
        type=str,
        required=True,
        help='Ticker symbol (e.g., FPT)'
    )
    parser.add_argument(
        '--no-train',
        action='store_true',
        help='Skip training (use existing model)'
    )
    parser.add_argument(
        '--compare',
        action='store_true',
        help='Compare V1 vs V2'
    )
    parser.add_argument(
        '--evaluate',
        action='store_true',
        help='Evaluate forecast quality'
    )

    args = parser.parse_args()
    ticker = args.ticker.upper()

    # Load data
    price_file = PRICES_DIR / f"{ticker}.parquet"
    if not price_file.exists():
        logger.error(f"❌ Price data not found: {price_file}")
        sys.exit(1)

    df = pd.read_parquet(price_file)
    logger.info(f"✅ Loaded {len(df)} days of data for {ticker}")

    # Train model
    if not args.no_train:
        logger.info("\n" + "=" * 70)
        logger.info(f"🚀 TRAINING THREE-LAYER V2 MODEL: {ticker}")
        logger.info("=" * 70)

        metrics = train_threelayer_v2_model(ticker, retrain=True)

        logger.info(f"\n📊 TRAINING RESULTS:")
        logger.info(f"   Direction Accuracy: {metrics.get('direction_accuracy', 0):.1%}")
        logger.info(f"   Direction AUC: {metrics.get('direction_auc', 0):.3f}")
        logger.info(f"   Direction F1: {metrics.get('direction_f1', 0):.3f}")
        logger.info(f"   Optimal Threshold: {metrics.get('optimal_threshold', 0.5):.3f}")

    # Compare V1 vs V2
    if args.compare:
        compare_v1_vs_v2(ticker)

    # Evaluate quality
    if args.evaluate:
        evaluate_v2_quality(ticker)

    logger.info("\n" + "=" * 70)
    logger.info("✅ TESTING COMPLETE")
    logger.info("=" * 70)


if __name__ == "__main__":
    main()
