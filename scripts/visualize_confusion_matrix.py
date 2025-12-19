#!/usr/bin/env python3
"""
Generate Confusion Matrix for Hybrid SVR + XGBoost Model
========================================================
"""
import warnings
warnings.filterwarnings('ignore')
import numpy as np
import pandas as pd
import matplotlib.pyplot as plt
import seaborn as sns
import sys
sys.path.insert(0, '/Users/phamnguyen/Documents/autogen-alphaagents')

from pathlib import Path
from sklearn.metrics import confusion_matrix, accuracy_score, f1_score, recall_score, precision_score, roc_auc_score, roc_curve
from sklearn.preprocessing import StandardScaler
from sklearn.svm import SVR
from xgboost import XGBClassifier

def log(msg): print(msg, flush=True)

log('='*70)
log('📊 GENERATING CONFUSION MATRIX FOR HYBRID SVR + XGBoost')
log('='*70)

from src.agents.ml_predictor_universal import compute_advanced_features, SECTOR_MAP, SECTOR_TO_ID
from src.settings import PRICES_DIR, WATCHLIST

OUTPUT_DIR = Path('/Users/phamnguyen/Documents/autogen-alphaagents/outputs/ml_charts')
OUTPUT_DIR.mkdir(parents=True, exist_ok=True)

def compute_targets(df, horizon=5):
    future_return = df['Close'].pct_change(horizon).shift(-horizon)
    rolling_vol = df['Close'].pct_change().rolling(20).std()
    threshold = rolling_vol * np.sqrt(horizon) * 0.5
    threshold = threshold.fillna(threshold.median()).clip(lower=0.008)
    
    reg_target = future_return
    cls_target = pd.Series(index=df.index, dtype=float)
    cls_target[future_return > threshold] = 1.0
    cls_target[future_return < -threshold] = 0.0
    
    return reg_target, cls_target

vnindex_df = pd.read_parquet(PRICES_DIR / 'VNINDEX.parquet')

VN30_TICKERS = [
    "ACB", "BCM", "BID", "BVH", "CTG", "FPT", "GAS", "GVR", "HDB", "HPG",
    "MBB", "MSN", "MWG", "NVL", "PDR", "PLX", "POW", "SAB", "SSB", "SSI",
    "STB", "TCB", "TPB", "VCB", "VHM", "VIC", "VJC", "VNM", "VPB", "VRE"
]
ALL_TICKERS = list(set(WATCHLIST + [t for t in VN30_TICKERS if (PRICES_DIR / f'{t}.parquet').exists()]))

log(f'📊 Loading data from {len(ALL_TICKERS)} tickers...')

all_features = []
for ticker in ALL_TICKERS:
    try:
        df = pd.read_parquet(PRICES_DIR / f'{ticker}.parquet')
        if len(df) < 200:
            continue
        features = compute_advanced_features(df, vnindex_df)
        features['ticker_id'] = hash(ticker) % 100
        features['sector_id'] = SECTOR_TO_ID.get(SECTOR_MAP.get(ticker, ''), -1)
        reg_t, cls_t = compute_targets(df)
        features['_reg_target'] = reg_t
        features['_cls_target'] = cls_t
        all_features.append(features)
    except:
        pass

pooled = pd.concat(all_features, axis=0)
X_all = pooled.drop(['_reg_target', '_cls_target'], axis=1).replace([np.inf, -np.inf], np.nan).fillna(0)
y_reg = pooled['_reg_target']
y_cls = pooled['_cls_target']

valid_mask = ~y_cls.isna() & ~y_reg.isna()
X = X_all[valid_mask]
y_reg = y_reg[valid_mask]
y_cls = y_cls[valid_mask]

split_idx = int(len(X) * 0.8)
X_train, X_test = X.iloc[:split_idx], X.iloc[split_idx:]
y_reg_train, y_reg_test = y_reg.iloc[:split_idx], y_reg.iloc[split_idx:]
y_cls_train, y_cls_test = y_cls.iloc[:split_idx], y_cls.iloc[split_idx:]

scaler = StandardScaler()
X_train_scaled = scaler.fit_transform(X_train)
X_test_scaled = scaler.transform(X_test)

log('🔧 Training models...')

# SVR
sample_size = min(2000, len(X_train_scaled))
idx = np.random.choice(len(X_train_scaled), sample_size, replace=False)
svr = SVR(kernel='rbf', C=10, gamma='scale', epsilon=0.01)
svr.fit(X_train_scaled[idx], y_reg_train.iloc[idx].values)
svr_pred_test = svr.predict(X_test_scaled)

# XGBoost
xgb = XGBClassifier(n_estimators=300, max_depth=6, learning_rate=0.05, random_state=42, verbosity=0)
xgb.fit(X_train_scaled, y_cls_train)
xgb_proba = xgb.predict_proba(X_test_scaled)[:, 1]

# Hybrid
svr_scaled = (svr_pred_test - svr_pred_test.min()) / (svr_pred_test.max() - svr_pred_test.min() + 1e-10)
hybrid_proba = 0.7 * xgb_proba + 0.3 * svr_scaled

# Optimal threshold
best_thresh = 0.47
y_pred = (hybrid_proba >= best_thresh).astype(int)

log('📊 Generating confusion matrix charts...')

# ============ CONFUSION MATRIX CHART ============
fig, axes = plt.subplots(1, 2, figsize=(14, 5))

# Chart 1: Confusion Matrix Heatmap
cm = confusion_matrix(y_cls_test, y_pred)
ax1 = axes[0]
sns.heatmap(cm, annot=True, fmt='d', cmap='Blues', ax=ax1,
            xticklabels=['DOWN', 'UP'], yticklabels=['DOWN', 'UP'],
            annot_kws={'size': 16, 'weight': 'bold'})
ax1.set_xlabel('Predicted', fontsize=12, fontweight='bold')
ax1.set_ylabel('Actual', fontsize=12, fontweight='bold')
ax1.set_title('Confusion Matrix\nHybrid SVR + XGBoost', fontsize=14, fontweight='bold')

# Add percentages
total = cm.sum()
for i in range(2):
    for j in range(2):
        pct = cm[i, j] / total * 100
        ax1.text(j + 0.5, i + 0.7, f'({pct:.1f}%)', ha='center', va='center', fontsize=10, color='gray')

# Chart 2: Normalized Confusion Matrix
cm_norm = cm.astype('float') / cm.sum(axis=1)[:, np.newaxis]
ax2 = axes[1]
sns.heatmap(cm_norm, annot=True, fmt='.2%', cmap='Greens', ax=ax2,
            xticklabels=['DOWN', 'UP'], yticklabels=['DOWN', 'UP'],
            annot_kws={'size': 14, 'weight': 'bold'})
ax2.set_xlabel('Predicted', fontsize=12, fontweight='bold')
ax2.set_ylabel('Actual', fontsize=12, fontweight='bold')
ax2.set_title('Normalized Confusion Matrix\n(Recall per Class)', fontsize=14, fontweight='bold')

plt.tight_layout()
plt.savefig(OUTPUT_DIR / 'confusion_matrix_hybrid.png', dpi=150, bbox_inches='tight', facecolor='white')
log(f'   ✅ Saved: {OUTPUT_DIR / "confusion_matrix_hybrid.png"}')

# ============ ROC CURVE ============
fig, ax = plt.subplots(figsize=(8, 6))

fpr, tpr, thresholds = roc_curve(y_cls_test, hybrid_proba)
auc = roc_auc_score(y_cls_test, hybrid_proba)

ax.plot(fpr, tpr, color='#3498db', lw=3, label=f'Hybrid SVR+XGB (AUC = {auc:.3f})')
ax.plot([0, 1], [0, 1], color='gray', lw=2, linestyle='--', label='Random (AUC = 0.500)')
ax.fill_between(fpr, tpr, alpha=0.3, color='#3498db')

# Mark optimal threshold point
optimal_idx = np.argmax(tpr - fpr)
ax.scatter(fpr[optimal_idx], tpr[optimal_idx], color='red', s=100, zorder=5, label=f'Optimal (thresh={thresholds[optimal_idx]:.2f})')

ax.set_xlabel('False Positive Rate', fontsize=12, fontweight='bold')
ax.set_ylabel('True Positive Rate', fontsize=12, fontweight='bold')
ax.set_title('ROC Curve - Hybrid SVR + XGBoost', fontsize=14, fontweight='bold')
ax.legend(loc='lower right')
ax.grid(True, alpha=0.3)

plt.tight_layout()
plt.savefig(OUTPUT_DIR / 'roc_curve_hybrid.png', dpi=150, bbox_inches='tight', facecolor='white')
log(f'   ✅ Saved: {OUTPUT_DIR / "roc_curve_hybrid.png"}')

# ============ DETAILED METRICS BOX ============
fig, ax = plt.subplots(figsize=(10, 6))
ax.axis('off')

acc = accuracy_score(y_cls_test, y_pred)
f1 = f1_score(y_cls_test, y_pred, average='macro')
prec_down = precision_score(y_cls_test, y_pred, pos_label=0)
prec_up = precision_score(y_cls_test, y_pred, pos_label=1)
rec_down = recall_score(y_cls_test, y_pred, pos_label=0)
rec_up = recall_score(y_cls_test, y_pred, pos_label=1)

# Confusion matrix values
tn, fp, fn, tp = cm.ravel()

text = f"""
╔══════════════════════════════════════════════════════════════╗
║           HYBRID SVR + XGBoost MODEL PERFORMANCE             ║
╠══════════════════════════════════════════════════════════════╣
║                                                              ║
║   CONFUSION MATRIX:                                          ║
║   ┌────────────┬─────────────┬─────────────┐                ║
║   │            │ Pred DOWN   │  Pred UP    │                ║
║   ├────────────┼─────────────┼─────────────┤                ║
║   │ Actual DOWN│    {tn:4d}     │    {fp:4d}     │                ║
║   │ Actual UP  │    {fn:4d}     │    {tp:4d}     │                ║
║   └────────────┴─────────────┴─────────────┘                ║
║                                                              ║
║   OVERALL METRICS:                                           ║
║   • Accuracy:     {acc:.3f}                                       ║
║   • AUC:          {auc:.3f}                                       ║
║   • F1 Macro:     {f1:.3f}                                       ║
║                                                              ║
║   DOWN CLASS:          UP CLASS:                             ║
║   • Precision: {prec_down:.3f}     • Precision: {prec_up:.3f}                 ║
║   • Recall:    {rec_down:.3f}     • Recall:    {rec_up:.3f}                 ║
║                                                              ║
║   TRADING WIN RATES:                                         ║
║   • UP signals:   {tp}/{tp+fp} = {tp/(tp+fp)*100:.1f}%                            ║
║   • DOWN signals: {tn}/{tn+fn} = {tn/(tn+fn)*100:.1f}%                            ║
║                                                              ║
╚══════════════════════════════════════════════════════════════╝
"""

ax.text(0.5, 0.5, text, transform=ax.transAxes, fontsize=11, fontfamily='monospace',
        verticalalignment='center', horizontalalignment='center',
        bbox=dict(boxstyle='round', facecolor='#f8f9fa', edgecolor='#3498db', linewidth=2))

plt.savefig(OUTPUT_DIR / 'model_metrics_summary.png', dpi=150, bbox_inches='tight', facecolor='white')
log(f'   ✅ Saved: {OUTPUT_DIR / "model_metrics_summary.png"}')

log('\n' + '='*70)
log('✨ All charts saved!')
log('='*70)
