"""
Train ML model cho FPT với full validation và demo prediction.

Usage:
    export DYLD_LIBRARY_PATH="/opt/homebrew/opt/libomp/lib:$DYLD_LIBRARY_PATH"
    source venv_import/bin/activate
    python train_fpt_model.py
"""

import sys
import logging
from pathlib import Path
import pandas as pd
import numpy as np

# Add src to path
sys.path.insert(0, str(Path(__file__).parent))

logging.basicConfig(
    level=logging.INFO,
    format='%(asctime)s - %(levelname)s - %(message)s'
)

logger = logging.getLogger(__name__)


def main():
    """Train và test ML model cho FPT."""

    logger.info("="*80)
    logger.info("🚀 TRAINING ML MODEL CHO FPT")
    logger.info("="*80)

    # ===== STEP 1: Load Data =====
    logger.info("\n📊 STEP 1: Load price data")

    ticker = "FPT"
    price_file = Path(f"data/prices/{ticker}.parquet")

    if not price_file.exists():
        logger.error(f"❌ File not found: {price_file}")
        return False

    df = pd.read_parquet(price_file)
    logger.info(f"✅ Loaded {len(df)} rows from {df.index.min()} to {df.index.max()}")
    logger.info(f"   Columns: {list(df.columns)}")

    # ===== STEP 2: Compute Features =====
    logger.info("\n🔧 STEP 2: Compute features (Technical only first)")

    from src.agents.ml_predictor_v2 import compute_features_v2, compute_target

    # Compute technical features only first
    features = compute_features_v2(df, fundamental_data=None, news_sentiment=None)
    target = compute_target(df, horizon=5)

    logger.info(f"   Features shape: {features.shape}")
    logger.info(f"   Target shape: {target.shape}")
    logger.info(f"   Features with NaN: {features.isnull().sum().sum()}")

    # Align and drop NaN
    data = features.join(target.rename('target')).dropna()
    logger.info(f"   After dropna: {len(data)} rows")

    if len(data) < 100:
        logger.error(f"❌ Not enough data after dropna: {len(data)} rows")
        logger.info("\n🔍 Debugging NaN issues:")
        for col in features.columns:
            nan_count = features[col].isnull().sum()
            if nan_count > 0:
                logger.info(f"   {col}: {nan_count} NaNs ({nan_count/len(features)*100:.1f}%)")
        return False

    X = data.drop('target', axis=1)
    y = data['target']

    logger.info(f"✅ Ready to train: X={X.shape}, y={y.shape}")
    logger.info(f"   Target distribution: UP={y.sum()} ({y.mean():.1%}), DOWN={(~y.astype(bool)).sum()} ({(1-y.mean()):.1%})")

    # ===== STEP 3: Train Ensemble Model =====
    logger.info("\n🎯 STEP 3: Train Ensemble model (XGBoost + LightGBM + CatBoost)")

    try:
        from xgboost import XGBClassifier
        from lightgbm import LGBMClassifier
        from catboost import CatBoostClassifier
        from sklearn.model_selection import TimeSeriesSplit
        from sklearn.metrics import roc_auc_score, accuracy_score
        from sklearn.preprocessing import StandardScaler
        from sklearn.feature_selection import SelectKBest, f_classif
    except ImportError as e:
        logger.error(f"❌ Missing library: {e}")
        return False

    # Scale features
    scaler = StandardScaler()
    X_scaled = pd.DataFrame(
        scaler.fit_transform(X),
        index=X.index,
        columns=X.columns
    )

    # Feature selection (top 20)
    k_features = min(20, len(X.columns))
    selector = SelectKBest(score_func=f_classif, k=k_features)
    X_selected = selector.fit_transform(X_scaled, y)

    selected_mask = selector.get_support()
    selected_features = [f for f, s in zip(X.columns, selected_mask) if s]

    X_scaled = pd.DataFrame(X_selected, index=X_scaled.index, columns=selected_features)

    logger.info(f"   Selected {len(selected_features)} features:")
    for i, feat in enumerate(selected_features[:10], 1):
        logger.info(f"      {i}. {feat}")
    if len(selected_features) > 10:
        logger.info(f"      ... and {len(selected_features)-10} more")

    # Define models
    models = {
        'xgb': XGBClassifier(
            n_estimators=200,
            max_depth=5,
            learning_rate=0.05,
            subsample=0.8,
            colsample_bytree=0.8,
            random_state=42,
            verbosity=0,
        ),
        'lgb': LGBMClassifier(
            n_estimators=200,
            max_depth=5,
            learning_rate=0.05,
            subsample=0.8,
            colsample_bytree=0.8,
            random_state=42,
            verbosity=-1,
        ),
        'cat': CatBoostClassifier(
            iterations=200,
            depth=5,
            learning_rate=0.05,
            random_state=42,
            verbose=False,
        ),
    }

    # Time Series Cross-Validation
    tscv = TimeSeriesSplit(n_splits=5)

    cv_scores = {name: [] for name in models.keys()}
    cv_scores['ensemble'] = []

    model_weights = {'xgb': 0.4, 'lgb': 0.3, 'cat': 0.3}

    logger.info("\n📈 Cross-Validation Results (5 folds):")

    for fold, (train_idx, val_idx) in enumerate(tscv.split(X_scaled), 1):
        X_train = X_scaled.iloc[train_idx]
        X_val = X_scaled.iloc[val_idx]
        y_train = y.iloc[train_idx]
        y_val = y.iloc[val_idx]

        # Train each model
        fold_probs = {}
        for name, model in models.items():
            model.fit(X_train, y_train)
            probs = model.predict_proba(X_val)[:, 1]
            fold_probs[name] = probs

            # Individual model score
            auc = roc_auc_score(y_val, probs)
            acc = accuracy_score(y_val, (probs > 0.5).astype(int))
            cv_scores[name].append(auc)

        # Ensemble prediction
        ensemble_probs = sum(
            model_weights[name] * fold_probs[name]
            for name in models.keys()
        )
        ensemble_auc = roc_auc_score(y_val, ensemble_probs)
        ensemble_acc = accuracy_score(y_val, (ensemble_probs > 0.5).astype(int))
        cv_scores['ensemble'].append(ensemble_auc)

        logger.info(f"   Fold {fold}: Ensemble AUC={ensemble_auc:.4f}, Accuracy={ensemble_acc:.1%}")

    # Print summary
    logger.info("\n📊 CV Summary:")
    for name in ['xgb', 'lgb', 'cat', 'ensemble']:
        mean_auc = np.mean(cv_scores[name])
        std_auc = np.std(cv_scores[name])
        logger.info(f"   {name.upper():10s}: AUC = {mean_auc:.4f} ± {std_auc:.4f}")

    # ===== STEP 4: Train Final Models =====
    logger.info("\n🎓 STEP 4: Train final models on all data")

    for name, model in models.items():
        model.fit(X_scaled, y)
        logger.info(f"   ✅ {name.upper()} trained")

    # ===== STEP 5: Save Models =====
    logger.info("\n💾 STEP 5: Save models")

    import joblib

    model_dir = Path("data/ml_models")
    model_dir.mkdir(parents=True, exist_ok=True)

    model_path = model_dir / f"{ticker}_ensemble_v2.joblib"

    joblib.dump({
        'models': models,
        'model_weights': model_weights,
        'feature_names': X.columns.tolist(),
        'scaler': scaler,
        'selector': selector,
        'selected_features': selected_features,
    }, model_path)

    logger.info(f"   ✅ Saved to: {model_path}")

    # ===== STEP 6: Test Prediction =====
    logger.info("\n🔮 STEP 6: Test prediction trên latest data")

    # Get latest row
    latest = X_scaled.iloc[-1:]

    # Get predictions from each model
    probs = {}
    for name, model in models.items():
        probs[name] = model.predict_proba(latest)[0, 1]

    # Ensemble prediction
    up_prob = sum(model_weights[name] * probs[name] for name in models.keys())

    # Determine direction
    if up_prob > 0.55:
        direction = "UP"
        confidence = up_prob
    elif up_prob < 0.45:
        direction = "DOWN"
        confidence = 1 - up_prob
    else:
        direction = "NEUTRAL"
        confidence = 1 - 2 * abs(up_prob - 0.5)

    logger.info(f"\n🎯 PREDICTION FOR NEXT 5 DAYS:")
    logger.info(f"   Direction: {direction}")
    logger.info(f"   Confidence: {confidence:.1%}")
    logger.info(f"   Up Probability: {up_prob:.1%}")
    logger.info(f"   ")
    logger.info(f"   Individual models:")
    for name in ['xgb', 'lgb', 'cat']:
        logger.info(f"      {name.upper()}: {probs[name]:.1%}")

    # ===== STEP 7: Feature Importance =====
    logger.info("\n📊 STEP 7: Feature importance (Top 10)")

    try:
        # Get feature importance from XGBoost
        xgb_importances = models['xgb'].feature_importances_
        feature_importance = list(zip(selected_features, xgb_importances))
        feature_importance.sort(key=lambda x: -x[1])

        for i, (feat, imp) in enumerate(feature_importance[:10], 1):
            logger.info(f"   {i:2d}. {feat:20s}: {imp:.4f}")
    except Exception as e:
        logger.warning(f"   Could not compute feature importance: {e}")

    # ===== FINAL SUMMARY =====
    logger.info("\n" + "="*80)
    logger.info("✅ TRAINING COMPLETED SUCCESSFULLY!")
    logger.info("="*80)
    logger.info(f"Ticker: {ticker}")
    logger.info(f"Training samples: {len(X_scaled)}")
    logger.info(f"Features used: {len(selected_features)}")
    logger.info(f"Ensemble AUC: {np.mean(cv_scores['ensemble']):.4f}")
    logger.info(f"Prediction: {direction} ({confidence:.1%} confidence)")
    logger.info(f"Model saved: {model_path}")
    logger.info("="*80)

    return True


if __name__ == "__main__":
    try:
        success = main()
        if success:
            logger.info("\n🎉 Success! Model is ready to use.")
            sys.exit(0)
        else:
            logger.error("\n❌ Training failed.")
            sys.exit(1)
    except KeyboardInterrupt:
        logger.info("\n⚠️  Interrupted by user")
        sys.exit(1)
    except Exception as e:
        logger.error(f"\n❌ Error: {e}", exc_info=True)
        sys.exit(1)
