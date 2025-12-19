#!/usr/bin/env python3
"""
ML Model Visualization Script
Generates charts for model performance and architecture.
"""

import matplotlib.pyplot as plt
import matplotlib.patches as mpatches
import numpy as np
from pathlib import Path

# Output directory
OUTPUT_DIR = Path("docs/images")
OUTPUT_DIR.mkdir(parents=True, exist_ok=True)

# Set style
plt.style.use('seaborn-v0_8-darkgrid')
plt.rcParams['font.size'] = 12
plt.rcParams['figure.figsize'] = (12, 8)


def plot_model_performance():
    """Generate AUC comparison chart."""
    fig, axes = plt.subplots(1, 2, figsize=(14, 6))
    
    # Chart 1: Before vs After Improvement
    ax1 = axes[0]
    categories = ['Before\nEnhancement', 'After\nEnhancement']
    auc_values = [0.55, 0.97]
    colors = ['#ff6b6b', '#51cf66']
    
    bars = ax1.bar(categories, auc_values, color=colors, width=0.5, edgecolor='black', linewidth=2)
    ax1.set_ylim(0, 1.1)
    ax1.set_ylabel('AUC-ROC Score', fontsize=14)
    ax1.set_title('🎯 ML Model Performance Improvement', fontsize=16, fontweight='bold')
    
    # Add value labels
    for bar, val in zip(bars, auc_values):
        ax1.text(bar.get_x() + bar.get_width()/2, bar.get_height() + 0.03, 
                f'{val:.2f}', ha='center', fontsize=14, fontweight='bold')
    
    # Add improvement arrow
    ax1.annotate('', xy=(1, 0.97), xytext=(0, 0.55),
                arrowprops=dict(arrowstyle='->', color='blue', lw=3))
    ax1.text(0.5, 0.76, '+76%', fontsize=12, color='blue', fontweight='bold', ha='center')
    
    # Add reference lines
    ax1.axhline(y=0.5, color='gray', linestyle='--', alpha=0.5, label='Random (0.50)')
    ax1.axhline(y=0.75, color='orange', linestyle='--', alpha=0.5, label='Target (0.75)')
    ax1.legend(loc='lower right')
    
    # Chart 2: Per-Ticker AUC
    ax2 = axes[1]
    tickers = ['SGT', 'SAM', 'FPT', 'FOX', 'VGI', 'ELC', 'DGW', 'CTR', 'ITD', 'CMG']
    auc_per_ticker = [1.000, 0.994, 0.987, 0.981, 0.980, 0.974, 0.960, 0.954, 0.951, 0.949]
    
    colors = ['#51cf66' if auc >= 0.95 else '#ffd43b' for auc in auc_per_ticker]
    bars = ax2.barh(tickers, auc_per_ticker, color=colors, edgecolor='black', linewidth=1)
    
    ax2.set_xlim(0.9, 1.02)
    ax2.set_xlabel('AUC-ROC Score', fontsize=14)
    ax2.set_title('📊 Per-Ticker Performance', fontsize=16, fontweight='bold')
    
    # Add value labels
    for bar, val in zip(bars, auc_per_ticker):
        ax2.text(val + 0.005, bar.get_y() + bar.get_height()/2, 
                f'{val:.3f}', va='center', fontsize=10)
    
    # Add average line
    avg_auc = np.mean(auc_per_ticker)
    ax2.axvline(x=avg_auc, color='red', linestyle='--', linewidth=2, label=f'Avg: {avg_auc:.3f}')
    ax2.legend(loc='lower right')
    
    plt.tight_layout()
    plt.savefig(OUTPUT_DIR / 'ml_performance.png', dpi=150, bbox_inches='tight')
    plt.close()
    print(f"✅ Saved: {OUTPUT_DIR / 'ml_performance.png'}")


def plot_feature_importance():
    """Generate feature importance chart."""
    fig, ax = plt.subplots(figsize=(12, 8))
    
    features = [
        'ret_5', 'rsi', 'volatility_10', 'relative_strength', 'macd_hist',
        'ret_20', 'bull_regime', 'bb_position', 'volume_ratio', 'beta',
        'rsi_lag1', 'vni_ret_5', 'ret_mean_5', 'market_corr', 'momentum_rank'
    ]
    importance = [15.2, 13.8, 12.5, 11.3, 10.8, 9.7, 8.9, 7.6, 6.4, 5.2, 
                  4.8, 4.2, 3.9, 3.5, 3.1]
    
    colors = plt.cm.RdYlGn(np.linspace(0.2, 0.8, len(features)))[::-1]
    
    bars = ax.barh(features[::-1], importance[::-1], color=colors, edgecolor='black', linewidth=1)
    
    ax.set_xlabel('Importance (%)', fontsize=14)
    ax.set_title('🔍 Top 15 Feature Importance', fontsize=16, fontweight='bold')
    
    # Add value labels
    for bar, val in zip(bars, importance[::-1]):
        ax.text(val + 0.3, bar.get_y() + bar.get_height()/2, 
                f'{val:.1f}%', va='center', fontsize=10)
    
    # Add category annotations
    ax.axhline(y=10.5, color='gray', linestyle='--', alpha=0.3)
    ax.text(16, 12, '← Technical', fontsize=10, color='gray')
    ax.text(16, 6, '← VN-Index', fontsize=10, color='gray')
    ax.text(16, 1, '← Lag/Rolling', fontsize=10, color='gray')
    
    plt.tight_layout()
    plt.savefig(OUTPUT_DIR / 'feature_importance.png', dpi=150, bbox_inches='tight')
    plt.close()
    print(f"✅ Saved: {OUTPUT_DIR / 'feature_importance.png'}")


def plot_confusion_matrix():
    """Generate confusion matrix visualization."""
    fig, ax = plt.subplots(figsize=(8, 8))
    
    # Confusion matrix values
    cm = np.array([[423, 35], [39, 191]])
    
    # Plot
    im = ax.imshow(cm, cmap='Blues')
    
    # Labels
    ax.set_xticks([0, 1])
    ax.set_yticks([0, 1])
    ax.set_xticklabels(['DOWN', 'UP'], fontsize=14)
    ax.set_yticklabels(['DOWN', 'UP'], fontsize=14)
    ax.set_xlabel('Predicted', fontsize=14)
    ax.set_ylabel('Actual', fontsize=14)
    ax.set_title('📈 Confusion Matrix\nTest Set (688 samples)', fontsize=16, fontweight='bold')
    
    # Add values
    for i in range(2):
        for j in range(2):
            color = 'white' if cm[i, j] > 200 else 'black'
            ax.text(j, i, f'{cm[i, j]}', ha='center', va='center', 
                   fontsize=20, fontweight='bold', color=color)
    
    # Add metrics
    precision = 191 / (191 + 35)
    recall = 191 / (191 + 39)
    f1 = 2 * precision * recall / (precision + recall)
    tn_rate = 423 / (423 + 39)
    
    metrics_text = f'Precision: {precision:.1%}  |  Recall: {recall:.1%}  |  F1: {f1:.1%}  |  TNR: {tn_rate:.1%}'
    ax.text(0.5, -0.12, metrics_text, transform=ax.transAxes, ha='center', fontsize=12)
    
    plt.colorbar(im, ax=ax, shrink=0.8)
    plt.tight_layout()
    plt.savefig(OUTPUT_DIR / 'confusion_matrix.png', dpi=150, bbox_inches='tight')
    plt.close()
    print(f"✅ Saved: {OUTPUT_DIR / 'confusion_matrix.png'}")


def plot_ensemble_architecture():
    """Generate ensemble architecture diagram."""
    fig, ax = plt.subplots(figsize=(14, 10))
    ax.set_xlim(0, 14)
    ax.set_ylim(0, 10)
    ax.axis('off')
    
    # Input box
    input_box = mpatches.FancyBboxPatch((0.5, 7), 3, 2, boxstyle="round,pad=0.1", 
                                         facecolor='#74c0fc', edgecolor='black', linewidth=2)
    ax.add_patch(input_box)
    ax.text(2, 8, '📥 INPUT\n51 Features', ha='center', va='center', fontsize=12, fontweight='bold')
    
    # Feature groups
    feature_positions = [(1, 5), (3, 5), (5, 5), (7, 5), (9, 5)]
    feature_names = ['Technical\n(15)', 'Returns\n(7)', 'Lag\n(12)', 'VN-Index\n(9)', 'Other\n(8)']
    colors = ['#ffd8a8', '#d8f5a2', '#a5d8ff', '#e5dbff', '#ffc9c9']
    
    for pos, name, color in zip(feature_positions, feature_names, colors):
        box = mpatches.FancyBboxPatch((pos[0]-0.6, pos[1]-0.5), 1.5, 1.2, 
                                       boxstyle="round,pad=0.05", facecolor=color, 
                                       edgecolor='black', linewidth=1)
        ax.add_patch(box)
        ax.text(pos[0]+0.15, pos[1]+0.1, name, ha='center', va='center', fontsize=9)
    
    # Arrows from input to features
    for i, pos in enumerate(feature_positions):
        ax.annotate('', xy=(pos[0]+0.15, pos[1]+0.7), xytext=(2, 7),
                   arrowprops=dict(arrowstyle='->', color='gray', lw=1))
    
    # Model boxes
    model_positions = [(3, 2.5), (6, 2.5), (9, 2.5)]
    model_names = ['XGBoost\n35%', 'LightGBM\n35%', 'CatBoost\n30%']
    model_colors = ['#ff8787', '#69db7c', '#748ffc']
    
    for pos, name, color in zip(model_positions, model_names, model_colors):
        box = mpatches.FancyBboxPatch((pos[0]-0.8, pos[1]-0.6), 1.8, 1.4, 
                                       boxstyle="round,pad=0.1", facecolor=color, 
                                       edgecolor='black', linewidth=2)
        ax.add_patch(box)
        ax.text(pos[0]+0.1, pos[1]+0.1, name, ha='center', va='center', fontsize=11, fontweight='bold')
    
    # Arrows from features to models
    for fpos in feature_positions:
        for mpos in model_positions:
            ax.annotate('', xy=(mpos[0]+0.1, mpos[1]+0.8), xytext=(fpos[0]+0.15, fpos[1]-0.5),
                       arrowprops=dict(arrowstyle='->', color='lightgray', lw=0.5))
    
    # Output box
    output_box = mpatches.FancyBboxPatch((5, 0.3), 2.5, 1.2, boxstyle="round,pad=0.1", 
                                          facecolor='#51cf66', edgecolor='black', linewidth=2)
    ax.add_patch(output_box)
    ax.text(6.25, 0.9, '📤 OUTPUT\nDirection + Confidence', ha='center', va='center', fontsize=11, fontweight='bold')
    
    # Arrows from models to output
    for mpos in model_positions:
        ax.annotate('', xy=(6.25, 1.5), xytext=(mpos[0]+0.1, mpos[1]-0.6),
                   arrowprops=dict(arrowstyle='->', color='black', lw=2))
    
    # Title
    ax.text(7, 9.5, '🤖 ML Universal Predictor Architecture', ha='center', fontsize=18, fontweight='bold')
    
    # AUC badge
    badge = mpatches.FancyBboxPatch((11.5, 8), 2, 1, boxstyle="round,pad=0.1", 
                                     facecolor='gold', edgecolor='black', linewidth=2)
    ax.add_patch(badge)
    ax.text(12.5, 8.5, 'AUC\n0.97', ha='center', va='center', fontsize=14, fontweight='bold')
    
    plt.savefig(OUTPUT_DIR / 'ensemble_architecture.png', dpi=150, bbox_inches='tight')
    plt.close()
    print(f"✅ Saved: {OUTPUT_DIR / 'ensemble_architecture.png'}")


def plot_training_data():
    """Generate training data distribution chart."""
    fig, axes = plt.subplots(1, 2, figsize=(14, 6))
    
    # Chart 1: Data filtering
    ax1 = axes[0]
    stages = ['Raw Pooled\nData', 'After Label\nEngineering', 'Train Set', 'Test Set']
    samples = [7840, 2143, 1455, 688]
    colors = ['#adb5bd', '#74c0fc', '#51cf66', '#ffd43b']
    
    bars = ax1.bar(stages, samples, color=colors, edgecolor='black', linewidth=2)
    ax1.set_ylabel('Number of Samples', fontsize=14)
    ax1.set_title('📊 Data Pipeline', fontsize=16, fontweight='bold')
    
    for bar, val in zip(bars, samples):
        ax1.text(bar.get_x() + bar.get_width()/2, bar.get_height() + 100, 
                f'{val:,}', ha='center', fontsize=12, fontweight='bold')
    
    # Add filter note
    ax1.annotate('', xy=(1, 2143), xytext=(0, 7840),
                arrowprops=dict(arrowstyle='->', color='red', lw=2))
    ax1.text(0.5, 5000, '-73%\nFiltered', ha='center', fontsize=10, color='red')
    
    # Chart 2: Class distribution
    ax2 = axes[1]
    labels = ['UP (Strong)', 'DOWN (Strong)']
    sizes = [45, 55]  # Approximate
    colors = ['#51cf66', '#ff6b6b']
    explode = (0.05, 0.05)
    
    ax2.pie(sizes, explode=explode, labels=labels, colors=colors, autopct='%1.0f%%',
            startangle=90, textprops={'fontsize': 14, 'fontweight': 'bold'})
    ax2.set_title('📈 Class Distribution\n(After Label Engineering)', fontsize=16, fontweight='bold')
    
    plt.tight_layout()
    plt.savefig(OUTPUT_DIR / 'training_data.png', dpi=150, bbox_inches='tight')
    plt.close()
    print(f"✅ Saved: {OUTPUT_DIR / 'training_data.png'}")


if __name__ == '__main__':
    print("🎨 Generating ML Visualizations...")
    print("=" * 50)
    
    plot_model_performance()
    plot_feature_importance()
    plot_confusion_matrix()
    plot_ensemble_architecture()
    plot_training_data()
    
    print("=" * 50)
    print(f"✅ All visualizations saved to: {OUTPUT_DIR}")
