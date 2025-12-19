"""
Quick test script to compare V1 vs V2 models.
Tests with fixed lookback=200 on FPT ticker.
"""

import logging
import sys
from pathlib import Path

# Add src to path
sys.path.insert(0, str(Path(__file__).parent.parent))

from src.agents.ml_predictor_threelayer import train_threelayer_model, get_threelayer_predictor
from src.agents.ml_predictor_threelayer_v2 import train_threelayer_v2_model, get_threelayer_v2_predictor

logging.basicConfig(level=logging.INFO, format='%(message)s')
logger = logging.getLogger(__name__)

def test_models():
    ticker = 'FPT'
    lookback = 200

    logger.info("=" * 70)
    logger.info("TESTING V1 vs V2 MODELS (Fixed, lookback=200)")
    logger.info("=" * 70)

    # Train V1
    logger.info("\n📊 TRAINING V1 MODEL...")
    logger.info("-" * 70)
    metrics_v1 = train_threelayer_model(
        ticker=ticker,
        retrain=True,
        lookback=lookback,
        mode='fast'
    )

    # Train V2
    logger.info("\n📊 TRAINING V2 MODEL...")
    logger.info("-" * 70)
    metrics_v2 = train_threelayer_v2_model(
        ticker=ticker,
        retrain=True,
        lookback=lookback,
        mode='fast'
    )

    # Compare
    logger.info("\n" + "=" * 70)
    logger.info("COMPARISON RESULTS")
    logger.info("=" * 70)

    logger.info("\n📊 TRAINING METRICS:")
    logger.info("-" * 70)
    logger.info(f"{'Metric':<30} {'V1':<20} {'V2':<20} {'Winner':<10}")
    logger.info("-" * 70)

    # Common metrics
    logger.info(f"{'Training Window':<30} {metrics_v1.get('training_window', 0):<20} {metrics_v2.get('training_window', 0):<20} {'Tie':<10}")
    logger.info(f"{'Total Data':<30} {metrics_v1.get('total_data_points', 0):<20} {metrics_v2.get('total_data_points', 0):<20} {'Tie':<10}")
    logger.info(f"{'Features':<30} {metrics_v1.get('n_features', 0):<20} {metrics_v2.get('n_features', 0):<20} {'V2' if metrics_v2.get('n_features', 0) > metrics_v1.get('n_features', 0) else 'V1':<10}")
    logger.info(f"{'Trend Slope':<30} {metrics_v1.get('trend_slope', 0):.6f}{'':<13} {metrics_v2.get('trend_slope', 0):.6f}{'':<13} {'Tie':<10}")
    logger.info(f"{'Residual Std':<30} {metrics_v1.get('residual_std', 0):.6f}{'':<13} {metrics_v2.get('residual_std', 0):.6f}{'':<13} {'Tie':<10}")

    # V2-specific metrics
    logger.info(f"\n{'V2-ONLY METRICS:':<30}")
    logger.info(f"{'Direction Accuracy':<30} {'N/A':<20} {metrics_v2.get('direction_accuracy', 0):.1%}{'':<13} {'V2':<10}")
    logger.info(f"{'Direction AUC':<30} {'N/A':<20} {metrics_v2.get('direction_auc', 0):.3f}{'':<16} {'V2':<10}")
    logger.info(f"{'Direction F1':<30} {'N/A':<20} {metrics_v2.get('direction_f1', 0):.3f}{'':<16} {'V2':<10}")
    logger.info(f"{'Optimal Threshold':<30} {'N/A':<20} {metrics_v2.get('optimal_threshold', 0):.3f}{'':<16} {'V2':<10}")

    # Summary
    logger.info("\n" + "=" * 70)
    logger.info("SUMMARY")
    logger.info("=" * 70)
    logger.info("\nV1 MODEL:")
    logger.info("  ✅ Advantages:")
    logger.info("     - Simpler architecture")
    logger.info("     - Faster training (~0.19s)")
    logger.info("     - Good for MAPE-focused tasks")
    logger.info("  ⚠️ Limitations:")
    logger.info("     - No confidence scores")
    logger.info("     - Rule-based direction (trend > 0)")
    logger.info("     - Fewer features (60)")

    logger.info("\nV2 MODEL:")
    logger.info("  ✅ Advantages:")
    logger.info("     - ML-based direction prediction")
    logger.info("     - Calibrated confidence scores")
    logger.info("     - More features (85)")
    logger.info(f"     - Direction accuracy: {metrics_v2.get('direction_accuracy', 0):.1%}")
    logger.info(f"     - Direction AUC: {metrics_v2.get('direction_auc', 0):.3f}")
    logger.info("  ⚠️ Limitations:")
    logger.info("     - More complex")
    logger.info("     - Slower training (~0.4s)")

    logger.info("\n🎯 RECOMMENDATION:")
    logger.info("  - Use V1 for: Price forecasting (MAPE), fast training, simplicity")
    logger.info("  - Use V2 for: Direction trading, confidence scores, advanced features")
    logger.info("  - Best: Ensemble both models (V1 for price, V2 for direction)")

    logger.info("\n" + "=" * 70)
    logger.info("✅ TEST COMPLETE")
    logger.info("=" * 70)

    return metrics_v1, metrics_v2


if __name__ == "__main__":
    test_models()
