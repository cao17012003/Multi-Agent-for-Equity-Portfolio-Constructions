"""
Simple training script for FPT - Technical features only.
"""

import sys
from pathlib import Path
sys.path.insert(0, str(Path(__file__).parent))

import pandas as pd
import numpy as np
import logging

logging.basicConfig(level=logging.INFO, format='%(levelname)s - %(message)s')
logger = logging.getLogger(__name__)

def main():
    # Load data
    df = pd.read_parquet("data/prices/FPT.parquet")
    logger.info(f"✅ Loaded {len(df)} rows")

    # Compute SIMPLE technical features (avoid too many NaNs)
    features = pd.DataFrame(index=df.index)
    prices = df['Close']
    volume = df['Volume']

    # Returns (most important)
    features['ret_5'] = prices.pct_change(5)
    features['ret_10'] = prices.pct_change(10)
    features['ret_20'] = prices.pct_change(20)

    # RSI
    delta = prices.diff()
    gain = delta.where(delta > 0, 0).rolling(14).mean()
    loss = (-delta.where(delta < 0, 0)).rolling(14).mean()
    rs = gain / (loss + 1e-10)
    features['rsi'] = 100 - (100 / (1 + rs))

    # Moving averages
    ma10 = prices.rolling(10).mean()
    ma20 = prices.rolling(20).mean()
    features['price_to_ma10'] = prices / ma10
    features['price_to_ma20'] = prices / ma20

    # Volatility
    features['vol_10'] = prices.pct_change().rolling(10).std()
    features['vol_20'] = prices.pct_change().rolling(20).std()

    # Volume
    features['volume_ratio'] = volume / volume.rolling(20).mean()

    # Target: 5-day ahead return
    target = (prices.shift(-5) > prices).astype(int)

    # Combine and drop NaN
    data = features.join(target.rename('target')).dropna()
    logger.info(f"✅ After dropna: {len(data)} samples")

    if len(data) < 50:
        logger.error("❌ Not enough data")
        return False

    X = data.drop('target', axis=1)
    y = data['target']

    logger.info(f"✅ X shape: {X.shape}, y distribution: UP={y.sum()}/{len(y)} ({y.mean():.1%})")

    # Train models
    from xgboost import XGBClassifier
    from lightgbm import LGBMClassifier
    from catboost import CatBoostClassifier
    from sklearn.model_selection import TimeSeriesSplit, cross_val_score
    from sklearn.preprocessing import StandardScaler

    # Scale
    scaler = StandardScaler()
    X_scaled = scaler.fit_transform(X)

    models = {
        'XGBoost': XGBClassifier(n_estimators=100, max_depth=3, learning_rate=0.1, random_state=42, verbosity=0),
        'LightGBM': LGBMClassifier(n_estimators=100, max_depth=3, learning_rate=0.1, random_state=42, verbosity=-1),
        'CatBoost': CatBoostClassifier(iterations=100, depth=3, learning_rate=0.1, random_state=42, verbose=False),
    }

    logger.info("\n📊 Training and evaluating models (3-fold CV):\n")

    tscv = TimeSeriesSplit(n_splits=3)
    results = {}

    for name, model in models.items():
        scores = cross_val_score(model, X_scaled, y, cv=tscv, scoring='roc_auc')
        results[name] = scores
        logger.info(f"   {name:10s}: AUC = {scores.mean():.4f} ± {scores.std():.4f}")

    # Train final models
    logger.info("\n🎓 Training final models on all data...")
    for name, model in models.items():
        model.fit(X_scaled, y)

    # Ensemble prediction
    weights = {'XGBoost': 0.4, 'LightGBM': 0.3, 'CatBoost': 0.3}
    latest = X_scaled[-1:].reshape(1, -1)

    probs = {}
    for name, model in models.items():
        prob = model.predict_proba(latest)[0, 1]
        probs[name] = prob

    ensemble_prob = sum(weights[name] * probs[name] for name in models.keys())

    logger.info("\n🔮 PREDICTION FOR NEXT 5 DAYS:\n")
    for name in models.keys():
        logger.info(f"   {name:10s}: {probs[name]:.1%} UP")
    logger.info(f"   {'ENSEMBLE':10s}: {ensemble_prob:.1%} UP")

    direction = "UP" if ensemble_prob > 0.55 else "DOWN" if ensemble_prob < 0.45 else "NEUTRAL"
    confidence = max(ensemble_prob, 1 - ensemble_prob)

    logger.info(f"\n🎯 FINAL: {direction} (confidence: {confidence:.1%})")

    # Save model
    import joblib
    Path("data/ml_models").mkdir(parents=True, exist_ok=True)

    joblib.dump({
        'models': models,
        'weights': weights,
        'scaler': scaler,
        'features': X.columns.tolist(),
    }, "data/ml_models/FPT_simple.joblib")

    logger.info(f"\n✅ Model saved to data/ml_models/FPT_simple.joblib")

    return True


if __name__ == "__main__":
    try:
        success = main()
        sys.exit(0 if success else 1)
    except Exception as e:
        logger.error(f"❌ Error: {e}", exc_info=True)
        sys.exit(1)
