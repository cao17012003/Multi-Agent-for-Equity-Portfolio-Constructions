"""
Test script cho get_price_forecast_100d tool.

Script này test tool mới get_price_forecast_100d() để verify:
- Tool có chạy được không
- Output format đúng không
- Các trường bắt buộc có đủ không
- Auto-training có hoạt động không

Author: AlphaAgents R&D Team
Date: 2025-12-17
"""

import logging
from pathlib import Path
import sys
import json

# Add project root to path
project_root = Path(__file__).parent.parent
sys.path.insert(0, str(project_root))

from src.agents.agent_tools import get_price_forecast_100d

# Configure logging
logging.basicConfig(
    level=logging.INFO,
    format='%(asctime)s - %(name)s - %(levelname)s - %(message)s'
)
logger = logging.getLogger(__name__)

def test_single_ticker(ticker: str):
    """Test tool với một ticker."""

    print("\n" + "="*80)
    print(f"🧪 TESTING get_price_forecast_100d() FOR {ticker}")
    print("="*80)

    try:
        # Call tool
        print(f"\n1️⃣ Calling get_price_forecast_100d('{ticker}')...")
        result = get_price_forecast_100d(ticker)

        # Check if forecast available
        if not result.get('forecast_available', False):
            print(f"\n❌ Forecast not available for {ticker}")
            if 'error' in result:
                print(f"   Error: {result['error']}")
            return False

        # Verify required fields
        print(f"\n2️⃣ Verifying required fields...")
        required_fields = [
            'ticker',
            'forecast_available',
            'horizon_days',
            'current_price',
            'forecast_price_100d',
            'expected_change_pct',
            'direction',
            'confidence',
            'regime',
            'training_metrics',
            'price_milestones',
            'uncertainty',
            'interpretation'
        ]

        missing_fields = [f for f in required_fields if f not in result]
        if missing_fields:
            print(f"❌ Missing fields: {', '.join(missing_fields)}")
            return False

        print("✅ All required fields present")

        # Display results
        print(f"\n3️⃣ Forecast Results:")
        print("-" * 80)
        print(f"Ticker:           {result['ticker']}")
        print(f"Current Price:    {result['current_price']:.2f}")
        print(f"Forecast (100d):  {result['forecast_price_100d']:.2f}")
        print(f"Expected Change:  {result['expected_change_pct']:+.2f}%")
        print(f"Direction:        {result['direction']}")
        print(f"Confidence:       {result['confidence']:.3f}")
        print(f"Regime:           {result['regime']}")
        print()
        print(f"Training Metrics:")
        print(f"  RMSE:           {result['training_metrics']['rmse']:.2f}")
        print(f"  MAPE:           {result['training_metrics']['mape']:.1f}%")
        print(f"  Adaptive LB:    {result['training_metrics']['adaptive_lookback']} days")
        print()
        print(f"Price Milestones:")
        print(f"  Day 20:         {result['price_milestones']['day_20']:.2f}")
        print(f"  Day 50:         {result['price_milestones']['day_50']:.2f}")
        print(f"  Day 100:        {result['price_milestones']['day_100']:.2f}")
        print()
        print(f"Uncertainty Bands:")
        print(f"  Upper:          {result['uncertainty']['upper_100d']:.2f}")
        print(f"  Lower:          {result['uncertainty']['lower_100d']:.2f}")
        print(f"  Range:          {result['uncertainty']['range_pct']:.1f}%")
        print()
        print(f"Interpretation:")
        print(f"  {result['interpretation']}")
        print("-" * 80)

        # Validate data types
        print(f"\n4️⃣ Validating data types...")
        assert isinstance(result['current_price'], (int, float)), "current_price must be numeric"
        assert isinstance(result['forecast_price_100d'], (int, float)), "forecast_price_100d must be numeric"
        assert isinstance(result['expected_change_pct'], (int, float)), "expected_change_pct must be numeric"
        assert isinstance(result['confidence'], float), "confidence must be float"
        assert 0 <= result['confidence'] <= 1, "confidence must be 0-1"
        assert result['direction'] in ['STRONG_UP', 'UP', 'NEUTRAL', 'DOWN', 'STRONG_DOWN'], "Invalid direction"
        print("✅ All data types valid")

        # Save result to file for inspection
        output_file = project_root / f"outputs/test_forecast_{ticker}.json"
        output_file.parent.mkdir(exist_ok=True)
        with open(output_file, 'w', encoding='utf-8') as f:
            json.dump(result, f, indent=2, ensure_ascii=False)
        print(f"\n5️⃣ Result saved to: {output_file}")

        print(f"\n✅ TEST PASSED for {ticker}")
        print("="*80)
        return True

    except Exception as e:
        print(f"\n❌ TEST FAILED for {ticker}")
        print(f"   Error: {e}")
        import traceback
        traceback.print_exc()
        print("="*80)
        return False


def main():
    """Main test function."""

    print("\n" + "="*80)
    print("🧪 TESTING PRICE FORECAST 100D TOOL")
    print("="*80)
    print("This script will:")
    print("1. Test get_price_forecast_100d() tool")
    print("2. Verify output format and required fields")
    print("3. Check data types and value ranges")
    print("4. Save results for inspection")
    print("="*80)

    # Test với FPT (ticker chính)
    test_ticker = "FPT"
    success = test_single_ticker(test_ticker)

    if success:
        print("\n" + "="*80)
        print("✅ ALL TESTS PASSED")
        print("="*80)
        print("\nNext steps:")
        print("1. Review saved result: outputs/test_forecast_FPT.json")
        print("2. If satisfied, train all models: python scripts/train_all_v3_improved.py")
        print("3. Test with Valuation Agent in debate system")
        print("="*80 + "\n")
        return 0
    else:
        print("\n" + "="*80)
        print("❌ TESTS FAILED")
        print("="*80)
        print("\nPlease fix errors before proceeding.")
        print("="*80 + "\n")
        return 1


if __name__ == "__main__":
    sys.exit(main())
