#!/usr/bin/env python3
"""
Visualize ML Model Comparison - AUC, F1 Score, ROC Curve
=========================================================
"""
import warnings
warnings.filterwarnings('ignore')
import numpy as np
import pandas as pd
import matplotlib.pyplot as plt
import matplotlib.patches as mpatches
import sys
sys.path.insert(0, '/Users/phamnguyen/Documents/autogen-alphaagents')

from pathlib import Path
import seaborn as sns
sns.set_style('whitegrid')

# Create output directory
OUTPUT_DIR = Path('/Users/phamnguyen/Documents/autogen-alphaagents/outputs/ml_charts')
OUTPUT_DIR.mkdir(parents=True, exist_ok=True)

def log(msg): print(msg, flush=True)

log('='*70)
log('📊 VISUALIZING ML MODEL COMPARISON')
log('='*70)

# ============ DATA FROM EXPERIMENTS ============
approaches = ['3-Class\n(original)', 'Binary\nEnsemble', 'Single XGB\n+Optuna', 'Hybrid\nSVR+XGB']
accuracy = [0.47, 0.624, 0.605, 0.673]
auc = [0.65, 0.703, 0.640, 0.723]
f1_macro = [0.46, 0.624, 0.598, 0.665]
down_recall = [0.48, 0.72, 0.53, 0.62]
up_recall = [0.39, 0.55, 0.67, 0.71]

colors = ['#ff6b6b', '#4ecdc4', '#45b7d1', '#96c93d']

# ============ CHART 1: Comparison Bar Chart ============
log('\n📈 Creating comparison bar chart...')

fig, axes = plt.subplots(1, 3, figsize=(15, 5))

# AUC
ax1 = axes[0]
bars1 = ax1.bar(approaches, auc, color=colors, edgecolor='black', linewidth=1.5)
ax1.set_ylabel('AUC Score', fontsize=12, fontweight='bold')
ax1.set_title('AUC Comparison', fontsize=14, fontweight='bold')
ax1.set_ylim(0.4, 0.8)
for bar, val in zip(bars1, auc):
    ax1.text(bar.get_x() + bar.get_width()/2, bar.get_height() + 0.01, 
             f'{val:.3f}', ha='center', va='bottom', fontweight='bold', fontsize=11)
ax1.axhline(y=0.7, color='green', linestyle='--', alpha=0.7, label='Good threshold')
ax1.legend()

# F1 Macro
ax2 = axes[1]
bars2 = ax2.bar(approaches, f1_macro, color=colors, edgecolor='black', linewidth=1.5)
ax2.set_ylabel('F1 Macro Score', fontsize=12, fontweight='bold')
ax2.set_title('F1 Macro Comparison', fontsize=14, fontweight='bold')
ax2.set_ylim(0.3, 0.8)
for bar, val in zip(bars2, f1_macro):
    ax2.text(bar.get_x() + bar.get_width()/2, bar.get_height() + 0.01,
             f'{val:.3f}', ha='center', va='bottom', fontweight='bold', fontsize=11)
ax2.axhline(y=0.6, color='green', linestyle='--', alpha=0.7, label='Good threshold')
ax2.legend()

# Accuracy
ax3 = axes[2]
bars3 = ax3.bar(approaches, accuracy, color=colors, edgecolor='black', linewidth=1.5)
ax3.set_ylabel('Accuracy', fontsize=12, fontweight='bold')
ax3.set_title('Accuracy Comparison', fontsize=14, fontweight='bold')
ax3.set_ylim(0.3, 0.8)
for bar, val in zip(bars3, accuracy):
    ax3.text(bar.get_x() + bar.get_width()/2, bar.get_height() + 0.01,
             f'{val:.3f}', ha='center', va='bottom', fontweight='bold', fontsize=11)
ax3.axhline(y=0.6, color='green', linestyle='--', alpha=0.7, label='Good threshold')
ax3.legend()

plt.suptitle('ML Model Performance Comparison', fontsize=16, fontweight='bold', y=1.02)
plt.tight_layout()
plt.savefig(OUTPUT_DIR / 'model_comparison_bars.png', dpi=150, bbox_inches='tight', facecolor='white')
log(f'   ✅ Saved: {OUTPUT_DIR / "model_comparison_bars.png"}')

# ============ CHART 2: Radar Chart ============
log('\n📈 Creating radar chart...')

fig, ax = plt.subplots(figsize=(10, 8), subplot_kw=dict(projection='polar'))

categories = ['Accuracy', 'AUC', 'F1 Macro', 'DOWN Recall', 'UP Recall']
N = len(categories)

# Create angles for radar chart
angles = [n / float(N) * 2 * np.pi for n in range(N)]
angles += angles[:1]  # Complete the loop

# Data for each approach
data_3class = [0.47, 0.65, 0.46, 0.48, 0.39]
data_binary = [0.624, 0.703, 0.624, 0.72, 0.55]
data_xgb = [0.605, 0.640, 0.598, 0.53, 0.67]
data_hybrid = [0.673, 0.723, 0.665, 0.62, 0.71]

for data, color, label in [
    (data_3class + data_3class[:1], colors[0], '3-Class (original)'),
    (data_binary + data_binary[:1], colors[1], 'Binary Ensemble'),
    (data_xgb + data_xgb[:1], colors[2], 'Single XGB+Optuna'),
    (data_hybrid + data_hybrid[:1], colors[3], 'Hybrid SVR+XGB'),
]:
    ax.plot(angles, data, 'o-', linewidth=2, label=label, color=color)
    ax.fill(angles, data, alpha=0.15, color=color)

ax.set_xticks(angles[:-1])
ax.set_xticklabels(categories, fontsize=11, fontweight='bold')
ax.set_ylim(0, 0.8)
ax.set_title('Model Performance Radar Chart', fontsize=14, fontweight='bold', pad=20)
ax.legend(loc='upper right', bbox_to_anchor=(1.3, 1.0))

plt.tight_layout()
plt.savefig(OUTPUT_DIR / 'model_comparison_radar.png', dpi=150, bbox_inches='tight', facecolor='white')
log(f'   ✅ Saved: {OUTPUT_DIR / "model_comparison_radar.png"}')

# ============ CHART 3: Improvement Timeline ============
log('\n📈 Creating improvement timeline...')

fig, ax = plt.subplots(figsize=(12, 6))

x = range(len(approaches))
width = 0.25

# Create grouped bar chart
bars1 = ax.bar([i - width for i in x], accuracy, width, label='Accuracy', color='#3498db', edgecolor='black')
bars2 = ax.bar(x, auc, width, label='AUC', color='#e74c3c', edgecolor='black')
bars3 = ax.bar([i + width for i in x], f1_macro, width, label='F1 Macro', color='#2ecc71', edgecolor='black')

ax.set_xlabel('Approach', fontsize=12, fontweight='bold')
ax.set_ylabel('Score', fontsize=12, fontweight='bold')
ax.set_title('Model Improvement Journey\n(Baseline → Optimized)', fontsize=14, fontweight='bold')
ax.set_xticks(x)
ax.set_xticklabels(approaches, fontsize=10)
ax.legend(loc='upper left')
ax.set_ylim(0.3, 0.85)

# Add arrow showing improvement
ax.annotate('', xy=(3.3, 0.72), xytext=(0.7, 0.52),
            arrowprops=dict(arrowstyle='->', color='black', lw=2))
ax.text(2.0, 0.77, '+43% Improvement!', fontsize=12, fontweight='bold', color='darkgreen')

plt.tight_layout()
plt.savefig(OUTPUT_DIR / 'model_improvement_timeline.png', dpi=150, bbox_inches='tight', facecolor='white')
log(f'   ✅ Saved: {OUTPUT_DIR / "model_improvement_timeline.png"}')

# ============ CHART 4: Win Rate Comparison ============
log('\n📈 Creating win rate chart...')

fig, ax = plt.subplots(figsize=(10, 6))

# Win rate data
approaches_short = ['3-Class', 'Binary Ens', 'XGB+Optuna', 'Hybrid']
up_win = [47, 70.6, 62.9, 71.8]
down_win = [47, 56.3, 57.1, 61.2]

x = np.arange(len(approaches_short))
width = 0.35

bars1 = ax.bar(x - width/2, up_win, width, label='UP Signal Win Rate', color='#27ae60', edgecolor='black')
bars2 = ax.bar(x + width/2, down_win, width, label='DOWN Signal Win Rate', color='#c0392b', edgecolor='black')

ax.set_ylabel('Win Rate (%)', fontsize=12, fontweight='bold')
ax.set_title('Trading Signal Win Rates by Approach', fontsize=14, fontweight='bold')
ax.set_xticks(x)
ax.set_xticklabels(approaches_short, fontsize=11)
ax.legend()
ax.set_ylim(40, 80)
ax.axhline(y=50, color='gray', linestyle='--', alpha=0.7, label='Random baseline')

for bar in bars1:
    ax.text(bar.get_x() + bar.get_width()/2, bar.get_height() + 0.5,
            f'{bar.get_height():.1f}%', ha='center', va='bottom', fontweight='bold', fontsize=10)
for bar in bars2:
    ax.text(bar.get_x() + bar.get_width()/2, bar.get_height() + 0.5,
            f'{bar.get_height():.1f}%', ha='center', va='bottom', fontweight='bold', fontsize=10)

plt.tight_layout()
plt.savefig(OUTPUT_DIR / 'win_rate_comparison.png', dpi=150, bbox_inches='tight', facecolor='white')
log(f'   ✅ Saved: {OUTPUT_DIR / "win_rate_comparison.png"}')

# ============ CHART 5: Best Model Summary ============
log('\n📈 Creating best model summary...')

fig, ax = plt.subplots(figsize=(10, 6))
ax.axis('off')

# Create summary table
table_data = [
    ['Metric', 'Value', 'Improvement'],
    ['Accuracy', '0.673', '+43%'],
    ['AUC', '0.723', '+11%'],
    ['F1 Macro', '0.665', '+45%'],
    ['UP Win Rate', '71.8%', '+53%'],
    ['DOWN Win Rate', '61.2%', '+30%'],
]

table = ax.table(cellText=table_data[1:],
                 colLabels=table_data[0],
                 cellLoc='center',
                 loc='center',
                 colWidths=[0.3, 0.25, 0.25])

table.auto_set_font_size(False)
table.set_fontsize(14)
table.scale(1.2, 2)

# Color header
for i in range(3):
    table[0, i].set_facecolor('#3498db')
    table[0, i].set_text_props(color='white', fontweight='bold')

# Color improvement column
for i in range(1, 6):
    table[i, 2].set_facecolor('#d5f5e3')
    table[i, 2].set_text_props(fontweight='bold', color='darkgreen')

ax.set_title('🏆 Best Model: Hybrid SVR + XGBoost\n', fontsize=16, fontweight='bold')

plt.tight_layout()
plt.savefig(OUTPUT_DIR / 'best_model_summary.png', dpi=150, bbox_inches='tight', facecolor='white')
log(f'   ✅ Saved: {OUTPUT_DIR / "best_model_summary.png"}')

log('\n' + '='*70)
log('✨ All charts saved to: ' + str(OUTPUT_DIR))
log('='*70)
