"""
Generate visualization charts for ALL tickers.

This script runs visualize_test_performance.py for all 10 tickers
and creates a comprehensive comparison report.

Author: AlphaAgents R&D
Date: 2025-12-18
"""

import sys
from pathlib import Path

# Add project root to path
project_root = Path(__file__).parent.parent
sys.path.insert(0, str(project_root))

import subprocess
import logging

logging.basicConfig(
    level=logging.INFO,
    format='%(asctime)s - %(levelname)s - %(message)s'
)
logger = logging.getLogger(__name__)

TICKERS = ["FPT", "CMG", "CTR", "DGW", "ELC", "FOX", "VGI", "ITD", "SAM", "SGT"]


def main():
    """Generate visualizations for all tickers."""
    logger.info("=" * 80)
    logger.info("GENERATING VISUALIZATIONS FOR ALL 10 TICKERS")
    logger.info("=" * 80)

    results = {}

    for i, ticker in enumerate(TICKERS, 1):
        logger.info(f"\n[{i}/{len(TICKERS)}] Processing {ticker}...")

        try:
            # Run visualization script
            cmd = [
                "python",
                "scripts/visualize_test_performance.py",
                ticker
            ]

            result = subprocess.run(
                cmd,
                cwd=project_root,
                capture_output=True,
                text=True,
                timeout=120,
                env={"MPLBACKEND": "Agg", **subprocess.os.environ}
            )

            if result.returncode == 0:
                logger.info(f"✅ {ticker}: Visualization created successfully")
                results[ticker] = "success"
            else:
                logger.error(f"❌ {ticker}: Failed with return code {result.returncode}")
                logger.error(f"   Error: {result.stderr[:200]}")
                results[ticker] = "failed"

        except subprocess.TimeoutExpired:
            logger.error(f"❌ {ticker}: Timeout (>120s)")
            results[ticker] = "timeout"
        except Exception as e:
            logger.error(f"❌ {ticker}: {str(e)}")
            results[ticker] = "error"

    # Print summary
    logger.info("\n" + "=" * 80)
    logger.info("VISUALIZATION SUMMARY")
    logger.info("=" * 80)

    successful = [t for t, r in results.items() if r == "success"]
    failed = [t for t, r in results.items() if r != "success"]

    logger.info(f"Success: {len(successful)}/{len(TICKERS)}")
    if successful:
        logger.info(f"  {', '.join(successful)}")
    if failed:
        logger.info(f"Failed: {', '.join(failed)}")

    logger.info("\n📊 All visualizations saved to: outputs/model_performance/")
    logger.info("=" * 80)


if __name__ == "__main__":
    main()
