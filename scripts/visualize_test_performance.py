"""
Visualize V3 Improved model performance on TEST SET.

This script:
1. Loads trained V3 Improved model for a ticker
2. Uses data up to T-100 to predict next 100 days
3. Compares prediction vs actual prices (TEST SET)
4. Plots:
   - Actual prices (test set)
   - Predicted prices
   - Confidence bands
   - Error metrics (RMSE, MAPE)

Author: AlphaAgents R&D
Date: 2025-12-18
"""

import sys
from pathlib import Path

# Add project root to path
project_root = Path(__file__).parent.parent
sys.path.insert(0, str(project_root))

import numpy as np
import pandas as pd
import matplotlib.pyplot as plt
import matplotlib.dates as mdates
from datetime import timedelta

from src.agents.ml_predictor_threelayer_v3_improved import ThreeLayerPriceForecastV3Improved
from src.settings import PRICES_DIR

# Configuration
TICKER = "FPT"  # Change this to test other tickers
HORIZON = 100
MODEL_PATH = f"data/ml_models/{TICKER}_threelayer_v3_improved_100d.joblib"
OUTPUT_DIR = Path("outputs/model_performance")
OUTPUT_DIR.mkdir(parents=True, exist_ok=True)


def load_stock_data(ticker: str):
    """Load stock price data from parquet file."""
    price_file = PRICES_DIR / f"{ticker}.parquet"
    if not price_file.exists():
        raise FileNotFoundError(f"Price data not found: {price_file}")
    df = pd.read_parquet(price_file)
    return df


def load_vnindex():
    """Load VNINDEX data from parquet file."""
    vnindex_file = PRICES_DIR / "VNINDEX.parquet"
    if not vnindex_file.exists():
        raise FileNotFoundError(f"VNINDEX data not found: {vnindex_file}")
    df = pd.read_parquet(vnindex_file)
    return df


def visualize_test_performance(ticker: str):
    """
    Visualize model performance on TEST SET.

    Args:
        ticker: Stock ticker symbol
    """
    print("=" * 80)
    print(f"VISUALIZING TEST PERFORMANCE FOR {ticker}")
    print("=" * 80)

    # 1. Load data
    print(f"\n📊 Loading data for {ticker}...")
    df = load_stock_data(ticker)
    vnindex_df = load_vnindex()

    if len(df) < HORIZON + 100:
        raise ValueError(f"Not enough data: {len(df)} < {HORIZON + 100} required")

    print(f"   Total data: {len(df)} days")

    # 2. Load trained model
    print(f"\n🤖 Loading trained model: {MODEL_PATH}")
    predictor = ThreeLayerPriceForecastV3Improved.load(ticker=ticker)

    if not predictor.is_trained:
        raise ValueError(f"Model not trained! Train first with train_all_v3_improved.py")

    # 3. Split data: Train up to T-100, Test last 100 days
    print(f"\n✂️ Splitting data:")
    df_train = df.iloc[:-HORIZON].copy()
    df_test = df.iloc[-HORIZON:].copy()

    print(f"   Training period: {df_train.index[0].date()} to {df_train.index[-1].date()}")
    print(f"   Test period: {df_test.index[0].date()} to {df_test.index[-1].date()}")
    print(f"   Training days: {len(df_train)}")
    print(f"   Test days: {len(df_test)}")

    # 4. Make prediction on test set
    print(f"\n🔮 Predicting {HORIZON} days from {df_train.index[-1].date()}...")
    current_price = df_train['Close'].iloc[-1]
    print(f"   Starting price: {current_price:.2f}")

    # Use the trained model to predict
    forecast = predictor.predict(df_train, vnindex_df, horizon=HORIZON)

    # 5. Extract actual prices from test set
    actual_prices = df_test['Close'].values
    predicted_prices = forecast.price_trajectory
    upper_band = forecast.upper_band
    lower_band = forecast.lower_band

    # 6. Compute error metrics
    from sklearn.metrics import mean_squared_error, mean_absolute_percentage_error, mean_absolute_error

    rmse = np.sqrt(mean_squared_error(actual_prices, predicted_prices))
    mae = mean_absolute_error(actual_prices, predicted_prices)
    mape = mean_absolute_percentage_error(actual_prices, predicted_prices) * 100

    # Directional accuracy (% days where prediction direction matches actual)
    actual_direction = np.diff(actual_prices) > 0
    pred_direction = np.diff(predicted_prices) > 0
    directional_accuracy = np.mean(actual_direction == pred_direction) * 100

    print("\n📈 TEST SET PERFORMANCE METRICS:")
    print(f"   RMSE: {rmse:.4f} VND")
    print(f"   MAE: {mae:.4f} VND")
    print(f"   MAPE: {mape:.2f}%")
    print(f"   Directional Accuracy: {directional_accuracy:.2f}%")
    print(f"   Final Actual Price: {actual_prices[-1]:.2f} VND")
    print(f"   Final Predicted Price: {predicted_prices[-1]:.2f} VND")
    print(f"   Prediction Error: {abs(predicted_prices[-1] - actual_prices[-1]):.2f} VND ({abs(predicted_prices[-1]/actual_prices[-1] - 1)*100:.2f}%)")

    # 7. Create visualization
    print(f"\n🎨 Creating visualization...")

    # Generate date range for test period
    test_dates = df_test.index

    # Create figure with 2 subplots
    fig, (ax1, ax2) = plt.subplots(2, 1, figsize=(16, 12))

    # --- SUBPLOT 1: Price Comparison ---
    ax1.plot(test_dates, actual_prices, 'o-', color='darkblue', linewidth=2,
             markersize=3, label='Actual Price (Test Set)', alpha=0.8)
    ax1.plot(test_dates, predicted_prices, 's-', color='red', linewidth=2,
             markersize=3, label='Predicted Price (V3 Improved)', alpha=0.8)
    ax1.fill_between(test_dates, lower_band, upper_band, alpha=0.2, color='orange',
                     label='Confidence Band (±1 std)')

    # Add start price marker
    ax1.axhline(y=current_price, color='green', linestyle='--', linewidth=1.5,
               label=f'Starting Price: {current_price:.2f}')

    # Formatting
    ax1.set_title(f'{ticker} - V3 Improved Model: Predicted vs Actual (Test Set)\n'
                  f'Test Period: {test_dates[0].date()} to {test_dates[-1].date()} ({HORIZON} days)\n'
                  f'MAPE: {mape:.2f}% | RMSE: {rmse:.2f} VND | Directional Acc: {directional_accuracy:.1f}%',
                  fontsize=14, fontweight='bold')
    ax1.set_xlabel('Date', fontsize=12)
    ax1.set_ylabel('Price (VND)', fontsize=12)
    ax1.legend(loc='best', fontsize=10)
    ax1.grid(True, alpha=0.3)

    # Format x-axis dates
    ax1.xaxis.set_major_formatter(mdates.DateFormatter('%Y-%m-%d'))
    ax1.xaxis.set_major_locator(mdates.DayLocator(interval=10))
    plt.setp(ax1.xaxis.get_majorticklabels(), rotation=45, ha='right')

    # --- SUBPLOT 2: Prediction Error Over Time ---
    errors = predicted_prices - actual_prices
    error_pct = (predicted_prices / actual_prices - 1) * 100

    ax2.plot(test_dates, errors, 'o-', color='purple', linewidth=2, markersize=3,
            label='Prediction Error (VND)')
    ax2.axhline(y=0, color='black', linestyle='-', linewidth=1)
    ax2.fill_between(test_dates, 0, errors, alpha=0.3, color='purple')

    # Add MAE reference lines
    ax2.axhline(y=mae, color='red', linestyle='--', linewidth=1, alpha=0.5,
               label=f'MAE: ±{mae:.2f} VND')
    ax2.axhline(y=-mae, color='red', linestyle='--', linewidth=1, alpha=0.5)

    ax2.set_title(f'Prediction Error Over Time\n'
                  f'Positive = Overestimation | Negative = Underestimation',
                  fontsize=14, fontweight='bold')
    ax2.set_xlabel('Date', fontsize=12)
    ax2.set_ylabel('Error (VND)', fontsize=12)
    ax2.legend(loc='best', fontsize=10)
    ax2.grid(True, alpha=0.3)

    # Format x-axis dates
    ax2.xaxis.set_major_formatter(mdates.DateFormatter('%Y-%m-%d'))
    ax2.xaxis.set_major_locator(mdates.DayLocator(interval=10))
    plt.setp(ax2.xaxis.get_majorticklabels(), rotation=45, ha='right')

    # Add secondary y-axis for percentage error
    ax2_right = ax2.twinx()
    ax2_right.plot(test_dates, error_pct, 'o-', color='orange', linewidth=1.5,
                   markersize=2, alpha=0.5, label='Error %')
    ax2_right.set_ylabel('Error (%)', fontsize=12, color='orange')
    ax2_right.tick_params(axis='y', labelcolor='orange')

    plt.tight_layout()

    # Save figure
    output_path = OUTPUT_DIR / f"{ticker}_test_performance.png"
    plt.savefig(output_path, dpi=150, bbox_inches='tight')
    print(f"   ✅ Saved to: {output_path}")

    # 8. Create summary report
    print(f"\n📄 Creating summary report...")

    summary = f"""
{'=' * 80}
V3 IMPROVED MODEL - TEST SET PERFORMANCE REPORT
{'=' * 80}

TICKER: {ticker}
MODEL: ThreeLayer V3 Improved (100-day forecast)
HORIZON: {HORIZON} days

TRAINING INFORMATION:
- Training period: {df_train.index[0].date()} to {df_train.index[-1].date()}
- Training days: {len(df_train)}
- Adaptive lookback: {forecast.adaptive_lookback} days
- Training MAPE: {forecast.mape * 100:.2f}%
- Market regime: {forecast.regime.upper()}

TEST SET INFORMATION:
- Test period: {test_dates[0].date()} to {test_dates[-1].date()}
- Test days: {HORIZON}
- Starting price: {current_price:.2f} VND
- Ending actual price: {actual_prices[-1]:.2f} VND
- Actual change: {(actual_prices[-1]/current_price - 1)*100:.2f}%

PREDICTION RESULTS:
- Predicted final price: {predicted_prices[-1]:.2f} VND
- Predicted change: {(predicted_prices[-1]/current_price - 1)*100:.2f}%
- Prediction error: {abs(predicted_prices[-1] - actual_prices[-1]):.2f} VND ({abs(predicted_prices[-1]/actual_prices[-1] - 1)*100:.2f}%)

PERFORMANCE METRICS:
- RMSE: {rmse:.4f} VND
- MAE: {mae:.4f} VND
- MAPE: {mape:.2f}%
- Directional Accuracy: {directional_accuracy:.2f}%

INTERPRETATION:
"""

    # Add interpretation based on metrics
    if mape < 10:
        summary += "✅ EXCELLENT: MAPE < 10% - Model is highly accurate\n"
    elif mape < 15:
        summary += "✅ GOOD: MAPE 10-15% - Model performance is acceptable\n"
    elif mape < 20:
        summary += "⚠️ FAIR: MAPE 15-20% - Model needs improvement\n"
    else:
        summary += "❌ POOR: MAPE > 20% - Model performance is insufficient\n"

    if directional_accuracy > 60:
        summary += f"✅ GOOD DIRECTION: {directional_accuracy:.1f}% of daily directions predicted correctly\n"
    else:
        summary += f"⚠️ WEAK DIRECTION: Only {directional_accuracy:.1f}% of daily directions predicted correctly\n"

    # Check if actual price falls within confidence bands
    within_bands = np.sum((actual_prices >= lower_band) & (actual_prices <= upper_band))
    coverage = within_bands / HORIZON * 100
    summary += f"\n📊 CONFIDENCE BAND COVERAGE: {coverage:.1f}% of actual prices fall within predicted bands\n"

    if coverage > 80:
        summary += "✅ EXCELLENT: Confidence bands are well-calibrated\n"
    elif coverage > 60:
        summary += "✅ GOOD: Confidence bands capture most variation\n"
    else:
        summary += "⚠️ WARNING: Confidence bands may be too narrow\n"

    summary += f"\n{'=' * 80}\n"
    summary += f"Visualization saved to: {output_path}\n"
    summary += f"{'=' * 80}\n"

    # Save summary report
    report_path = OUTPUT_DIR / f"{ticker}_test_performance_report.txt"
    with open(report_path, 'w', encoding='utf-8') as f:
        f.write(summary)

    print(summary)
    print(f"   ✅ Report saved to: {report_path}")

    # 9. Show plot
    plt.show()

    print("\n✅ Visualization complete!")

    return {
        'rmse': rmse,
        'mae': mae,
        'mape': mape,
        'directional_accuracy': directional_accuracy,
        'coverage': coverage
    }


if __name__ == "__main__":
    # Check if ticker provided as command line argument
    if len(sys.argv) > 1:
        TICKER = sys.argv[1].upper()

    try:
        metrics = visualize_test_performance(TICKER)
    except FileNotFoundError:
        print(f"\n❌ Error: Model file not found for {TICKER}")
        print(f"   Please train the model first using: python scripts/train_all_v3_improved.py")
    except Exception as e:
        print(f"\n❌ Error: {str(e)}")
        import traceback
        traceback.print_exc()
