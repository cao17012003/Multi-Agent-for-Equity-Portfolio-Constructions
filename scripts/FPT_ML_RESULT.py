"""
FINAL: Train và demo ML model cho FPT.
Simplified version that works with current data.
"""

import sys
from pathlib import Path
sys.path.insert(0, str(Path(__file__).parent))

import pandas as pd
import numpy as np
import logging
import warnings
warnings.filterwarnings('ignore')

logging.basicConfig(level=logging.INFO, format='%(message)s')
logger = logging.getLogger(__name__)

def main():
    logger.info("="*80)
    logger.info("🚀 ML PREDICTOR FOR FPT - COMPLETE PIPELINE")
    logger.info("="*80)

    # ===== LOAD DATA =====
    logger.info("\n📊 STEP 1: Load price data")
    df = pd.read_parquet("data/prices/FPT.parquet")
    logger.info(f"   ✅ Loaded {len(df)} rows ({df.index.min().date()} to {df.index.max().date()})")

    # ===== COMPUTE FEATURES =====
    logger.info("\n🔧 STEP 2: Compute features")

    features = pd.DataFrame(index=df.index)
    prices = df['Close']
    volume = df['Volume']

    # 1. Returns
    features['ret_5'] = prices.pct_change(5)
    features['ret_10'] = prices.pct_change(10)
    features['ret_20'] = prices.pct_change(20)

    # 2. RSI
    delta = prices.diff()
    gain = delta.where(delta > 0, 0).rolling(14).mean()
    loss = (-delta.where(delta < 0, 0)).rolling(14).mean()
    rs = gain / (loss + 1e-10)
    features['rsi'] = 100 - (100 / (1 + rs))

    # 3. MA ratios
    ma10 = prices.rolling(10).mean()
    ma20 = prices.rolling(20).mean()
    features['price_to_ma10'] = (prices - ma10) / ma10
    features['price_to_ma20'] = (prices - ma20) / ma20

    # 4. Volatility
    features['vol_10'] = prices.pct_change().rolling(10).std()

    # 5. Volume
    features['volume_ratio'] = volume / volume.rolling(20).mean()

    logger.info(f"   ✅ Created {len(features.columns)} features: {list(features.columns)}")

    # ===== CREATE TARGET =====
    logger.info("\n🎯 STEP 3: Create target (5-day ahead)")

    # Target: Will price go UP in next 5 days?
    target = (prices.shift(-5) > prices).astype(int)

    # Combine
    data = features.join(target.rename('target')).dropna()
    logger.info(f"   ✅ Valid samples: {len(data)} (after removing NaN)")

    if len(data) < 50:
        logger.error("❌ Not enough data for training")
        return False

    X = data.drop('target', axis=1)
    y = data['target']

    up_count = y.sum()
    down_count = len(y) - up_count
    logger.info(f"   ✅ Target distribution: UP={up_count} ({y.mean():.1%}), DOWN={down_count} ({(1-y.mean()):.1%})")

    # ===== TRAIN MODELS =====
    logger.info("\n🎓 STEP 4: Train Ensemble models")

    from xgboost import XGBClassifier
    from lightgbm import LGBMClassifier
    from catboost import CatBoostClassifier
    from sklearn.model_selection import TimeSeriesSplit
    from sklearn.metrics import roc_auc_score, accuracy_score
    from sklearn.preprocessing import StandardScaler

    # Scale features
    scaler = StandardScaler()
    X_scaled = scaler.fit_transform(X)

    # Models
    models = {
        'XGBoost': XGBClassifier(
            n_estimators=150,
            max_depth=4,
            learning_rate=0.05,
            subsample=0.8,
            random_state=42,
            verbosity=0
        ),
        'LightGBM': LGBMClassifier(
            n_estimators=150,
            max_depth=4,
            learning_rate=0.05,
            subsample=0.8,
            random_state=42,
            verbosity=-1
        ),
        'CatBoost': CatBoostClassifier(
            iterations=150,
            depth=4,
            learning_rate=0.05,
            random_state=42,
            verbose=False
        ),
    }

    # Time Series CV
    tscv = TimeSeriesSplit(n_splits=5)

    logger.info(f"   ✅ Using TimeSeriesSplit with {tscv.n_splits} folds")
    logger.info("\n   📈 Cross-Validation Results:\n")

    cv_results = {}

    for name, model in models.items():
        fold_aucs = []
        fold_accs = []

        for fold, (train_idx, val_idx) in enumerate(tscv.split(X_scaled), 1):
            X_train, X_val = X_scaled[train_idx], X_scaled[val_idx]
            y_train, y_val = y.iloc[train_idx], y.iloc[val_idx]

            model.fit(X_train, y_train)
            y_pred_proba = model.predict_proba(X_val)[:, 1]
            y_pred = (y_pred_proba > 0.5).astype(int)

            auc = roc_auc_score(y_val, y_pred_proba)
            acc = accuracy_score(y_val, y_pred)

            fold_aucs.append(auc)
            fold_accs.append(acc)

        mean_auc = np.mean(fold_aucs)
        mean_acc = np.mean(fold_accs)
        cv_results[name] = {'auc': mean_auc, 'acc': mean_acc}

        logger.info(f"      {name:10s}: AUC = {mean_auc:.4f}, Accuracy = {mean_acc:.1%}")

    # Train final models on ALL data
    logger.info("\n   🎓 Training final models on all data...")

    for name, model in models.items():
        model.fit(X_scaled, y)

    logger.info("   ✅ All models trained")

    # ===== ENSEMBLE PREDICTION =====
    logger.info("\n🔮 STEP 5: Make ensemble prediction")

    weights = {'XGBoost': 0.4, 'LightGBM': 0.3, 'CatBoost': 0.3}

    # Get latest data point
    latest = X_scaled[-1:].reshape(1, -1)

    probs = {}
    for name, model in models.items():
        prob = model.predict_proba(latest)[0, 1]
        probs[name] = prob

    ensemble_prob = sum(weights[name] * probs[name] for name in models.keys())

    logger.info("\n   Individual model predictions:")
    for name in models.keys():
        logger.info(f"      {name:10s}: {probs[name]:.1%} probability UP")

    logger.info(f"\n   🎯 ENSEMBLE: {ensemble_prob:.1%} probability UP")

    # Determine direction
    if ensemble_prob > 0.55:
        direction = "📈 UP"
        confidence = ensemble_prob
    elif ensemble_prob < 0.45:
        direction = "📉 DOWN"
        confidence = 1 - ensemble_prob
    else:
        direction = "➡️ NEUTRAL"
        confidence = 1 - 2 * abs(ensemble_prob - 0.5)

    logger.info(f"\n   🎯 FINAL PREDICTION: {direction}")
    logger.info(f"   🎯 CONFIDENCE: {confidence:.1%}")

    # ===== SAVE MODEL =====
    logger.info("\n💾 STEP 6: Save model")

    import joblib
    Path("data/ml_models").mkdir(parents=True, exist_ok=True)

    model_path = "data/ml_models/FPT_ensemble_final.joblib"

    joblib.dump({
        'models': models,
        'weights': weights,
        'scaler': scaler,
        'features': X.columns.tolist(),
        'cv_results': cv_results,
    }, model_path)

    logger.info(f"   ✅ Saved to: {model_path}")

    # ===== SUMMARY =====
    logger.info("\n" + "="*80)
    logger.info("✅ TRAINING COMPLETED SUCCESSFULLY!")
    logger.info("="*80)
    logger.info(f"\n📊 Summary:")
    logger.info(f"   Ticker: FPT")
    logger.info(f"   Training samples: {len(X)}")
    logger.info(f"   Features: {len(X.columns)}")
    logger.info(f"   Best model AUC: {max(r['auc'] for r in cv_results.values()):.4f}")
    logger.info(f"   ")
    logger.info(f"   Prediction for next 5 days: {direction}")
    logger.info(f"   Confidence: {confidence:.1%}")
    logger.info(f"   ")
    logger.info(f"   Model saved: {model_path}")
    logger.info("="*80)

    # ===== DEMO USAGE =====
    logger.info("\n📖 DEMO: How to use this model in production\n")

    logger.info("```python")
    logger.info("import joblib")
    logger.info("import pandas as pd")
    logger.info("")
    logger.info("# Load model")
    logger.info("model_data = joblib.load('data/ml_models/FPT_ensemble_final.joblib')")
    logger.info("models = model_data['models']")
    logger.info("scaler = model_data['scaler']")
    logger.info("weights = model_data['weights']")
    logger.info("")
    logger.info("# Load latest data and compute features")
    logger.info("df = pd.read_parquet('data/prices/FPT.parquet')")
    logger.info("features = compute_features(df)  # Your feature function")
    logger.info("X_latest = scaler.transform(features.iloc[-1:].values)")
    logger.info("")
    logger.info("# Get prediction")
    logger.info("probs = {name: model.predict_proba(X_latest)[0, 1]")
    logger.info("         for name, model in models.items()}")
    logger.info("ensemble_prob = sum(weights[name] * probs[name] for name in models.keys())")
    logger.info("")
    logger.info("print(f'Prediction: {ensemble_prob:.1%} probability UP')")
    logger.info("```\n")

    return True


if __name__ == "__main__":
    try:
        success = main()
        if success:
            logger.info("\n🎉 Success! Model is ready for production use.")
            sys.exit(0)
        else:
            logger.error("\n❌ Training failed")
            sys.exit(1)
    except Exception as e:
        logger.error(f"\n❌ Error: {e}", exc_info=True)
        sys.exit(1)
