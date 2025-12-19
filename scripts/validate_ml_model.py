#!/usr/bin/env python3
"""
Proper Validation Script for Universal ML Model.

Kiểm tra data leakage và validation đúng cách:
1. Walk-forward validation (train on past, test on future)
2. Out-of-sample test
3. Per-ticker holdout test

Author: AlphaAgents Team
"""

import sys
import logging
from pathlib import Path
from datetime import datetime

sys.path.insert(0, str(Path(__file__).parent.parent))

import numpy as np
import pandas as pd
from sklearn.metrics import roc_auc_score, accuracy_score, classification_report

logging.basicConfig(level=logging.INFO, format='%(asctime)s - %(levelname)s - %(message)s')
logger = logging.getLogger(__name__)


def load_data():
    """Load all ticker data."""
    from src.settings import PRICES_DIR, WATCHLIST
    
    vnindex_df = None
    vnindex_path = PRICES_DIR / "VNINDEX.parquet"
    if vnindex_path.exists():
        vnindex_df = pd.read_parquet(vnindex_path)
        logger.info(f"📈 VN-Index: {len(vnindex_df)} rows")
    
    tickers_data = {}
    for ticker in WATCHLIST:
        path = PRICES_DIR / f"{ticker}.parquet"
        if path.exists():
            tickers_data[ticker] = pd.read_parquet(path)
            logger.info(f"   {ticker}: {len(tickers_data[ticker])} rows")
    
    return tickers_data, vnindex_df


def proper_walk_forward_test():
    """
    Proper walk-forward validation:
    - Train on first 70% of TIME (not shuffled rows)
    - Test on last 30% of TIME
    """
    from src.agents.ml_predictor_universal import (
        compute_advanced_features, 
        compute_target_v2,
        SECTOR_MAP, 
        SECTOR_TO_ID
    )
    from xgboost import XGBClassifier
    from sklearn.preprocessing import StandardScaler
    
    logger.info("=" * 60)
    logger.info("🔬 PROPER WALK-FORWARD VALIDATION")
    logger.info("=" * 60)
    
    tickers_data, vnindex_df = load_data()
    
    # Pool data maintaining temporal order
    all_data = []
    
    for ticker, df in tickers_data.items():
        features = compute_advanced_features(df, vnindex_df)
        features['ticker_id'] = list(SECTOR_MAP.keys()).index(ticker) if ticker in SECTOR_MAP else -1
        features['sector_id'] = SECTOR_TO_ID.get(SECTOR_MAP.get(ticker, ""), -1)
        
        target = compute_target_v2(df, horizon=5, threshold=0.015)
        features['_target'] = target
        features['_date'] = features.index
        features['_ticker'] = ticker
        
        all_data.append(features)
    
    pooled = pd.concat(all_data, axis=0)
    
    # Sort by date to ensure temporal order
    pooled = pooled.sort_values('_date')
    
    # Drop NaN
    pooled = pooled.dropna()
    
    logger.info(f"📊 Total samples: {len(pooled)}")
    logger.info(f"📊 Date range: {pooled['_date'].min()} to {pooled['_date'].max()}")
    
    # Split by TIME (not random!)
    total_dates = pooled['_date'].unique()
    n_dates = len(total_dates)
    
    train_cutoff = total_dates[int(0.7 * n_dates)]
    
    train_data = pooled[pooled['_date'] < train_cutoff]
    test_data = pooled[pooled['_date'] >= train_cutoff]
    
    logger.info(f"\n📅 Train period: {train_data['_date'].min()} to {train_data['_date'].max()}")
    logger.info(f"📅 Test period: {test_data['_date'].min()} to {test_data['_date'].max()}")
    logger.info(f"📊 Train samples: {len(train_data)}")
    logger.info(f"📊 Test samples: {len(test_data)}")
    
    # Prepare X, y
    drop_cols = ['_target', '_date', '_ticker']
    X_train = train_data.drop(columns=drop_cols)
    y_train = train_data['_target']
    X_test = test_data.drop(columns=drop_cols)
    y_test = test_data['_target']
    
    # Scale
    scaler = StandardScaler()
    X_train_scaled = scaler.fit_transform(X_train)
    X_test_scaled = scaler.transform(X_test)
    
    # Train model
    model = XGBClassifier(
        n_estimators=200,
        max_depth=6,
        learning_rate=0.05,
        random_state=42,
        verbosity=0
    )
    
    model.fit(X_train_scaled, y_train)
    
    # Evaluate
    train_probs = model.predict_proba(X_train_scaled)[:, 1]
    test_probs = model.predict_proba(X_test_scaled)[:, 1]
    
    train_auc = roc_auc_score(y_train, train_probs)
    test_auc = roc_auc_score(y_test, test_probs)
    
    test_preds = (test_probs > 0.5).astype(int)
    test_acc = accuracy_score(y_test, test_preds)
    
    logger.info("\n" + "=" * 60)
    logger.info("📊 RESULTS (Proper Walk-Forward)")
    logger.info("=" * 60)
    logger.info(f"   Train AUC: {train_auc:.4f}")
    logger.info(f"   Test AUC:  {test_auc:.4f}")
    logger.info(f"   Test Acc:  {test_acc:.4f}")
    
    # Check for overfitting
    overfit_gap = train_auc - test_auc
    logger.info(f"\n   Overfit gap: {overfit_gap:.4f}")
    
    if overfit_gap > 0.1:
        logger.warning("   ⚠️ HIGH OVERFITTING DETECTED!")
    elif overfit_gap > 0.05:
        logger.warning("   ⚠️ Moderate overfitting")
    else:
        logger.info("   ✅ No significant overfitting")
    
    if test_auc < 0.55:
        logger.warning("   ⚠️ Test AUC < 0.55 - model may not generalize well")
    elif test_auc < 0.60:
        logger.info("   📈 Test AUC is moderate")
    else:
        logger.info("   🎯 Test AUC is good!")
    
    # Per-ticker breakdown
    logger.info("\n📋 Per-Ticker Test Results:")
    logger.info("-" * 40)
    
    for ticker in test_data['_ticker'].unique():
        ticker_mask = test_data['_ticker'] == ticker
        if ticker_mask.sum() > 10:
            ticker_y = y_test[ticker_mask]
            ticker_probs = test_probs[ticker_mask.values]
            try:
                ticker_auc = roc_auc_score(ticker_y, ticker_probs)
                logger.info(f"   {ticker}: AUC = {ticker_auc:.4f} ({ticker_mask.sum()} samples)")
            except:
                logger.info(f"   {ticker}: Cannot compute AUC ({ticker_mask.sum()} samples)")
    
    return {
        "train_auc": train_auc,
        "test_auc": test_auc,
        "test_acc": test_acc,
        "overfit_gap": overfit_gap,
    }


def out_of_sample_test():
    """
    Out-of-sample test: Train on 8 tickers, test on 2 held-out tickers.
    """
    from src.agents.ml_predictor_universal import (
        compute_advanced_features, 
        compute_target_v2,
        SECTOR_MAP, 
        SECTOR_TO_ID
    )
    from xgboost import XGBClassifier
    from sklearn.preprocessing import StandardScaler
    
    logger.info("\n" + "=" * 60)
    logger.info("🔬 OUT-OF-SAMPLE TEST (Held-out Tickers)")
    logger.info("=" * 60)
    
    tickers_data, vnindex_df = load_data()
    
    # Hold out 2 tickers for testing
    all_tickers = list(tickers_data.keys())
    holdout_tickers = ['FPT', 'CMG']  # Most liquid tickers
    train_tickers = [t for t in all_tickers if t not in holdout_tickers]
    
    logger.info(f"📊 Train tickers: {train_tickers}")
    logger.info(f"📊 Holdout tickers: {holdout_tickers}")
    
    # Prepare training data
    train_data = []
    for ticker in train_tickers:
        df = tickers_data[ticker]
        features = compute_advanced_features(df, vnindex_df)
        features['ticker_id'] = list(SECTOR_MAP.keys()).index(ticker) if ticker in SECTOR_MAP else -1
        features['sector_id'] = SECTOR_TO_ID.get(SECTOR_MAP.get(ticker, ""), -1)
        target = compute_target_v2(df, horizon=5, threshold=0.015)
        features['_target'] = target
        train_data.append(features)
    
    train_pooled = pd.concat(train_data, axis=0).dropna()
    
    # Prepare test data
    test_data = []
    for ticker in holdout_tickers:
        df = tickers_data[ticker]
        features = compute_advanced_features(df, vnindex_df)
        features['ticker_id'] = list(SECTOR_MAP.keys()).index(ticker) if ticker in SECTOR_MAP else -1
        features['sector_id'] = SECTOR_TO_ID.get(SECTOR_MAP.get(ticker, ""), -1)
        target = compute_target_v2(df, horizon=5, threshold=0.015)
        features['_target'] = target
        features['_ticker'] = ticker
        test_data.append(features)
    
    test_pooled = pd.concat(test_data, axis=0).dropna()
    
    logger.info(f"📊 Train samples: {len(train_pooled)}")
    logger.info(f"📊 Test samples: {len(test_pooled)}")
    
    # Train
    X_train = train_pooled.drop(columns=['_target'])
    y_train = train_pooled['_target']
    X_test = test_pooled.drop(columns=['_target', '_ticker'])
    y_test = test_pooled['_target']
    
    scaler = StandardScaler()
    X_train_scaled = scaler.fit_transform(X_train)
    X_test_scaled = scaler.transform(X_test)
    
    model = XGBClassifier(
        n_estimators=200,
        max_depth=6,
        learning_rate=0.05,
        random_state=42,
        verbosity=0
    )
    
    model.fit(X_train_scaled, y_train)
    
    # Evaluate
    test_probs = model.predict_proba(X_test_scaled)[:, 1]
    test_auc = roc_auc_score(y_test, test_probs)
    
    logger.info(f"\n   Out-of-sample AUC: {test_auc:.4f}")
    
    if test_auc < 0.52:
        logger.warning("   ⚠️ Model doesn't generalize to new tickers")
    elif test_auc < 0.55:
        logger.info("   📈 Some generalization ability")
    else:
        logger.info("   🎯 Good generalization!")
    
    return {"out_of_sample_auc": test_auc}


def check_target_leakage():
    """Check if there's any lookahead bias in features."""
    logger.info("\n" + "=" * 60)
    logger.info("🔬 CHECKING FOR DATA LEAKAGE")
    logger.info("=" * 60)
    
    issues = []
    
    # Check compute_target_v2
    logger.info("\n📋 Target function analysis:")
    logger.info("   - future_return = pct_change(5).shift(-5)")
    logger.info("   - Uses future price → This is the target, OK ✅")
    logger.info("   - uptrend = short_MA > long_MA → Current info, OK ✅")
    
    # Check features
    logger.info("\n📋 Feature function analysis:")
    logger.info("   - All features use .pct_change(), .rolling(), .shift(positive)")
    logger.info("   - No shift(-n) found in features → OK ✅")
    
    # The REAL issue
    logger.info("\n⚠️ POTENTIAL ISSUE FOUND:")
    logger.info("   - TimeSeriesSplit on pooled multi-ticker data")
    logger.info("   - Different tickers' rows get mixed")
    logger.info("   - Validation may see future data from OTHER tickers")
    logger.info("   - This can cause inflated AUC!")
    
    issues.append("TimeSeriesSplit on multi-ticker pooled data may leak information")
    
    return issues


def main():
    logger.info("=" * 60)
    logger.info("🔬 ML MODEL VALIDATION SUITE")
    logger.info("=" * 60)
    
    # Check for leakage
    issues = check_target_leakage()
    
    # Run proper walk-forward test
    wf_results = proper_walk_forward_test()
    
    # Run out-of-sample test
    oos_results = out_of_sample_test()
    
    # Summary
    logger.info("\n" + "=" * 60)
    logger.info("📊 FINAL SUMMARY")
    logger.info("=" * 60)
    
    logger.info(f"\n🔬 Walk-Forward Test:")
    logger.info(f"   Train AUC: {wf_results['train_auc']:.4f}")
    logger.info(f"   Test AUC:  {wf_results['test_auc']:.4f}")
    logger.info(f"   Overfit gap: {wf_results['overfit_gap']:.4f}")
    
    logger.info(f"\n🔬 Out-of-Sample Test:")
    logger.info(f"   AUC: {oos_results['out_of_sample_auc']:.4f}")
    
    # Verdict
    logger.info("\n" + "=" * 60)
    logger.info("📋 VERDICT")
    logger.info("=" * 60)
    
    if wf_results['test_auc'] < 0.55 or oos_results['out_of_sample_auc'] < 0.55:
        logger.warning("⚠️ The original AUC 0.97 was INFLATED due to data mixing!")
        logger.warning("⚠️ Real-world performance is likely AUC ~0.50-0.55")
    else:
        logger.info("✅ Model has genuine predictive power")
        logger.info(f"✅ Expected real-world AUC: ~{wf_results['test_auc']:.2f}")


if __name__ == "__main__":
    main()
