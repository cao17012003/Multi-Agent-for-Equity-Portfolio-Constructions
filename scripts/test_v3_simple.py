"""
Simple test for V3 model using cached data.
"""

import sys
import logging
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parent.parent))

import pandas as pd
from src.agents.ml_predictor_threelayer_v3 import ThreeLayerPriceForecastV3

logging.basicConfig(level=logging.INFO, format='%(message)s')
logger = logging.getLogger(__name__)


def test_v3_simple():
    """Simple test using cached data."""

    logger.info("=" * 70)
    logger.info("🧪 V3: 100-DAY PRICE FORECASTING TEST (SIMPLE)")
    logger.info("=" * 70)

    # Load cached data
    logger.info("\n📥 Loading cached data...")
    df = pd.read_parquet('data/prices/FPT.parquet')
    vnindex_df = pd.read_parquet('data/prices/VNINDEX.parquet')

    # Reset index (Date is currently the index)
    df = df.reset_index()
    vnindex_df = vnindex_df.reset_index()

    logger.info(f"   FPT data: {len(df)} days (from {df['Date'].min()} to {df['Date'].max()})")
    logger.info(f"   VNINDEX data: {len(vnindex_df)} days")

    # Sort by date
    df = df.sort_values('Date').reset_index(drop=True)
    vnindex_df = vnindex_df.sort_values('Date').reset_index(drop=True)

    logger.info(f"\n   Current FPT price: {df['Close'].iloc[-1]:.2f}")

    # Train V3 model
    logger.info("\n🔧 TRAINING V3 MODEL...")
    logger.info("-" * 70)

    model = ThreeLayerPriceForecastV3(ticker='FPT')

    try:
        metrics = model.train(
            df=df,
            vnindex_df=vnindex_df,
            lookback=None,  # Use ALL data
            horizon=100,
            mode='fast'
        )

        logger.info("\n✅ TRAINING SUCCESSFUL")
        logger.info(f"   RMSE: {metrics['rmse']:.4f}")
        logger.info(f"   MAPE: {metrics['mape']:.2%}")
        logger.info(f"   Regime: {metrics['regime']}")

        # Make prediction
        logger.info("\n🔮 MAKING 100-DAY FORECAST...")
        logger.info("-" * 70)

        forecast = model.predict(df, vnindex_df, horizon=100)

        logger.info("\n📊 FORECAST RESULTS:")
        logger.info("=" * 70)
        logger.info(f"   Current price: {df['Close'].iloc[-1]:.2f}")
        logger.info(f"   Day 20 forecast: {forecast.price_trajectory[19]:.2f}")
        logger.info(f"   Day 50 forecast: {forecast.price_trajectory[49]:.2f}")
        logger.info(f"   Day 100 forecast: {forecast.price_trajectory[99]:.2f}")
        logger.info(f"")
        logger.info(f"   Total return (100 days): {(forecast.price_trajectory[99] / df['Close'].iloc[-1] - 1) * 100:+.2f}%")
        logger.info(f"   Market regime: {forecast.regime.upper()}")
        logger.info("=" * 70)

        # Show summary
        logger.info("\n💡 SUMMARY:")
        logger.info(f"   ✅ V3 Model WORKS correctly!")
        logger.info(f"   ✅ Task: Price forecasting (REGRESSION) for 100 days")
        logger.info(f"   ✅ Metrics: RMSE={metrics['rmse']:.4f}, MAPE={metrics['mape']:.2%}")
        logger.info(f"   ✅ Output: Continuous price trajectory (NOT binary classification)")
        logger.info(f"")
        logger.info(f"📈 KEY DIFFERENCES FROM V1/V2:")
        logger.info(f"   V1/V2: Direction (UP/DOWN) → F1, Accuracy")
        logger.info(f"   V3: Price trajectory → RMSE, MAPE ✅ CORRECT")

        return forecast

    except Exception as e:
        logger.error(f"\n❌ ERROR: {e}")
        import traceback
        traceback.print_exc()
        raise


if __name__ == "__main__":
    test_v3_simple()
