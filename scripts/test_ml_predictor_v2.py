"""
Test script cho ML Predictor V2.

Test flow:
1. Load price data cho FPT
2. Train ensemble model
3. Get prediction
4. Check ML advisor tool integration

Usage:
    source venv_import/bin/activate
    python test_ml_predictor_v2.py
"""

import sys
import logging
from pathlib import Path

# Add src to path
sys.path.insert(0, str(Path(__file__).parent))

logging.basicConfig(
    level=logging.INFO,
    format='%(asctime)s - %(name)s - %(levelname)s - %(message)s'
)

logger = logging.getLogger(__name__)


def test_ml_predictor():
    """Test ML predictor V2."""
    from src.agents.ml_predictor_v2 import EnsemblePredictor, get_ml_prediction_v2
    import pandas as pd

    ticker = "FPT"

    logger.info(f"\n{'='*60}")
    logger.info(f"TEST 1: Load price data cho {ticker}")
    logger.info(f"{'='*60}")

    # Load from parquet
    price_file = Path(f"data/prices/{ticker}.parquet")
    if not price_file.exists():
        logger.error(f"❌ File not found: {price_file}")
        return False

    df = pd.read_parquet(price_file)

    if df is None or len(df) < 100:
        logger.error(f"❌ Không đủ dữ liệu: {len(df) if df is not None else 0} rows")
        return False

    logger.info(f"✅ Loaded {len(df)} rows from {df.index.min()} to {df.index.max()}")
    logger.info(f"   Columns: {list(df.columns)}")

    logger.info(f"\n{'='*60}")
    logger.info(f"TEST 2: Train Ensemble model")
    logger.info(f"{'='*60}")

    predictor = EnsemblePredictor(ticker)

    # Train with hyperparameter tuning (optional, slower)
    tune_params = False  # Set to True for full tuning

    auc = predictor.train(
        df,
        fundamental_data=None,  # Will fetch from FundamentalService
        news_sentiment=None,  # Will fetch from NewsCollector
        horizon=5,
        tune_hyperparams=tune_params
    )

    logger.info(f"✅ Training completed. AUC: {auc:.4f}")

    if auc < 0.52:
        logger.warning(f"⚠️ AUC {auc:.4f} is barely better than random (0.5)")

    logger.info(f"\n{'='*60}")
    logger.info(f"TEST 3: Get prediction")
    logger.info(f"{'='*60}")

    prediction = get_ml_prediction_v2(ticker, df, None, None)

    logger.info(f"🤖 ML Prediction:")
    logger.info(f"   Ticker: {prediction.ticker}")
    logger.info(f"   Direction: {prediction.direction}")
    logger.info(f"   Confidence: {prediction.confidence:.1%}")
    logger.info(f"   Up Probability: {prediction.up_probability:.1%}")
    logger.info(f"   Features Used: {prediction.features_used}")
    logger.info(f"   Model Type: {prediction.model_type}")

    logger.info(f"\n{'='*60}")
    logger.info(f"TEST 4: Test ML Advisor Tool")
    logger.info(f"{'='*60}")

    from src.agents.agent_tools import get_ml_signal

    result = get_ml_signal(ticker)

    logger.info(f"🔧 ML Advisor Tool Result:")
    for key, value in result.items():
        logger.info(f"   {key}: {value}")

    logger.info(f"\n{'='*60}")
    logger.info(f"✅ ALL TESTS PASSED")
    logger.info(f"{'='*60}")

    return True


def test_with_fundamental_and_sentiment():
    """Test với fundamental + sentiment data."""
    from src.agents.ml_predictor_v2 import get_ml_prediction_v2
    from src.services.fundamental_service import get_fundamental_service
    from src.agents.tools import compute_sentiment_analysis
    import pandas as pd

    ticker = "FPT"

    logger.info(f"\n{'='*60}")
    logger.info(f"TEST 5: Full integration (Price + Fundamental + Sentiment)")
    logger.info(f"{'='*60}")

    # Get price data
    price_file = Path(f"data/prices/{ticker}.parquet")
    df = pd.read_parquet(price_file)

    # Get fundamental data
    try:
        service = get_fundamental_service()
        metrics = service.compute_financial_metrics(ticker, period="quarter", force_refresh=False)
        if metrics and "error" not in metrics:
            ratios = metrics.get("ratios", {})
            fundamental_data = {
                'pe': ratios.get('pe', None) if ratios else None,
                'pb': ratios.get('pb', None) if ratios else None,
                'roe': ratios.get('roe', None) if ratios else None,
                'roa': ratios.get('roa', None) if ratios else None,
                'eps_growth': ratios.get('eps_growth_yoy', None) if ratios else None,
            }
            logger.info(f"✅ Fundamental data: {fundamental_data}")
        else:
            fundamental_data = None
            logger.warning(f"⚠️ No fundamental data")
    except Exception as e:
        fundamental_data = None
        logger.warning(f"⚠️ Could not fetch fundamental: {e}")

    # Get sentiment data
    try:
        sentiment_result, _ = compute_sentiment_analysis(ticker)
        if sentiment_result:
            news_sentiment = sentiment_result.weighted_sentiment
            logger.info(f"✅ Sentiment score: {news_sentiment:.3f}")
        else:
            news_sentiment = None
            logger.warning(f"⚠️ No sentiment data")
    except Exception as e:
        news_sentiment = None
        logger.warning(f"⚠️ Could not fetch sentiment: {e}")

    # Get ML prediction with all features
    prediction = get_ml_prediction_v2(ticker, df, fundamental_data, news_sentiment)

    logger.info(f"\n🎯 FULL PREDICTION:")
    logger.info(f"   Direction: {prediction.direction}")
    logger.info(f"   Confidence: {prediction.confidence:.1%}")
    logger.info(f"   Up Probability: {prediction.up_probability:.1%}")

    logger.info(f"\n✅ Full integration test completed")

    return True


if __name__ == "__main__":
    try:
        # Run basic tests
        success = test_ml_predictor()

        if not success:
            logger.error("❌ Basic tests failed")
            sys.exit(1)

        # Run full integration test
        test_with_fundamental_and_sentiment()

        logger.info(f"\n🎉 ALL TESTS PASSED!")

    except KeyboardInterrupt:
        logger.info("\n⚠️ Test interrupted by user")
        sys.exit(1)
    except Exception as e:
        logger.error(f"\n❌ Test failed with error: {e}", exc_info=True)
        sys.exit(1)
