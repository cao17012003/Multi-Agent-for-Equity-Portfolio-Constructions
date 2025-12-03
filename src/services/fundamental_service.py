"""
Fundamental Analysis Service - Version 2 (Using Adapter Pattern)
================================================================

This is the refactored version using Adapter Pattern to eliminate SPOF.

Key improvements over v1:
- Uses FundamentalAdapterChain for all vnstock API calls
- Automatic retry with exponential backoff
- Automatic fallback between VCI and TCBS sources
- Circuit breaker protection
- 150+ lines of code reduction
- Health monitoring built-in

Kiến trúc Hybrid theo AlphaAgents (BlackRock):
- Tool 1: Fundamental Report Pull Tool (vnstock API via Adapters) → Số liệu tài chính realtime
- Tool 2: Financial Report RAG Tool (Qdrant) → Phân tích định tính từ PDF

Migration: This file will replace fundamental_service.py after testing.
"""

from __future__ import annotations

import json
import logging
import time
from dataclasses import dataclass, asdict
from datetime import datetime, timedelta
from pathlib import Path
from typing import Any, Dict, List, Optional, Tuple

import pandas as pd

# Import new adapter infrastructure
from src.adapters import AdapterFactory

from src.settings import (
    RAW_REPORTS_DIR,
    get_fundamental_config,
    WATCHLIST,
)
from src.services.metrics_calculator import MetricsCalculator, FinancialMetrics

logger = logging.getLogger(__name__)

# Mapping cho report types
FINANCE_METHODS = {
    "balance_sheet": "balance_sheet",
    "income_statement": "income_statement",
    "cash_flow": "cash_flow",
    "ratio": "ratio",
}


@dataclass
class ReportMeta:
    """Metadata của báo cáo đã fetch."""
    ticker: str
    statement: str
    period: str
    source: str
    fetched_at: str
    path: str
    rows: int
    extra: Dict[str, Any]


class FundamentalService:
    """
    Service tích hợp cho phân tích cơ bản (Version 2 with Adapters).

    Kết hợp:
    - Adapter Pattern: Lấy số liệu tài chính với automatic fallback & retry
    - Qdrant RAG: Query báo cáo PDF đã được index
    """

    def __init__(self, storage_dir: Optional[Path] = None) -> None:
        """
        Khởi tạo Fundamental Service.

        Args:
            storage_dir: Thư mục lưu cache báo cáo (default: data/raw_reports)
        """
        cfg = get_fundamental_config()
        report_cfg = cfg.get("report_pull", {})

        # Report pull config
        self.retry = int(report_cfg.get("retry", 3))  # Not used anymore (adapters handle retry)
        self.refresh_days = int(report_cfg.get("refresh_days", 7))
        self.lang = report_cfg.get("lang", "vi")
        self.watchlist = cfg.get("watchlist", WATCHLIST)
        self.storage_dir = storage_dir or RAW_REPORTS_DIR
        self.default_years = cfg.get("years", [2022, 2023, 2024, 2025])

        # Ensure storage directory exists
        self.storage_dir.mkdir(parents=True, exist_ok=True)

        # Initialize adapter chain (singleton)
        self.fund_chain = AdapterFactory.get_fundamental_chain()
        logger.info("✅ FundamentalService initialized with AdapterChain")

        # RAG Pipeline (lazy init)
        self._rag_collection = None
        self._qdrant_client = None

        # Index file for cached reports
        self._index_file = self.storage_dir / "report_index.json"

    # ------------------------------------------------------------------ #
    # Helper Methods
    # ------------------------------------------------------------------ #

    def _ticker_dir(self, ticker: str) -> Path:
        """Get or create directory for ticker"""
        ticker_dir = self.storage_dir / ticker.upper()
        ticker_dir.mkdir(parents=True, exist_ok=True)
        return ticker_dir

    def _normalize_dataframe(self, df: pd.DataFrame) -> pd.DataFrame:
        """Normalize DataFrame from vnstock"""
        if df is None:
            return df

        df = df.copy()

        # Normalize column names
        df.columns = [str(col).strip() for col in df.columns]

        # Handle MultiIndex
        if isinstance(df.index, pd.MultiIndex):
            df = df.reset_index()

        return df

    def _map_period(self, period: str) -> str:
        """Map period format (quarterly -> quarter for vnstock)"""
        mapping = {"quarterly": "quarter", "annual": "year"}
        return mapping.get(period.lower(), period)

    def _should_refresh(self, ticker: str, period: str) -> bool:
        """Check if cached data should be refreshed"""
        index = self._load_index(ticker)

        if not index or "reports" not in index:
            return True

        # Check if any report is stale
        for report in index.get("reports", []):
            if report.get("period") != period:
                continue

            fetched_at = report.get("fetched_at", "")
            try:
                fetched_date = datetime.fromisoformat(fetched_at.replace("Z", "+00:00"))
                age_days = (datetime.now(fetched_date.tzinfo) - fetched_date).days

                if age_days < self.refresh_days:
                    return False  # Fresh enough
            except (ValueError, TypeError):
                pass

        return True

    def _load_index(self, ticker: str) -> Dict[str, Any]:
        """Load report index for ticker"""
        index_file = self._ticker_dir(ticker) / f"{ticker.upper()}_index.json"

        if not index_file.exists():
            return {}

        try:
            with open(index_file, "r", encoding="utf-8") as f:
                return json.load(f)
        except Exception as e:
            logger.warning(f"Failed to load index for {ticker}: {e}")
            return {}

    def _save_index(self, ticker: str, reports: List[ReportMeta]) -> None:
        """Save report index for ticker"""
        index_file = self._ticker_dir(ticker) / f"{ticker.upper()}_index.json"

        index_data = {
            "ticker": ticker.upper(),
            "last_updated": datetime.utcnow().isoformat() + "Z",
            "reports": [asdict(r) for r in reports],
        }

        try:
            with open(index_file, "w", encoding="utf-8") as f:
                json.dump(index_data, f, indent=2, ensure_ascii=False)

            logger.info(f"💾 Saved index for {ticker} ({len(reports)} reports)")
        except Exception as e:
            logger.error(f"Failed to save index for {ticker}: {e}")

    # ------------------------------------------------------------------ #
    # Core Data Fetching (Using Adapters)
    # ------------------------------------------------------------------ #

    def _fetch_from_adapters(
        self,
        ticker: str,
        period: str,
        report_types: Optional[List[str]] = None,
    ) -> List[ReportMeta]:
        """
        Fetch data using Adapter Pattern (NEW IMPLEMENTATION).

        This replaces 80+ lines of manual vnstock API calls with automatic
        retry, fallback, and circuit breaker protection.

        Args:
            ticker: Stock symbol
            period: "quarterly" or "annual"
            report_types: List of report types to fetch

        Returns:
            List of ReportMeta for successfully fetched reports
        """
        statements = report_types or list(FINANCE_METHODS.keys())
        vn_period = self._map_period(period)
        results: List[ReportMeta] = []

        logger.info(
            f"📊 Fetching {len(statements)} reports for {ticker} via AdapterChain "
            f"(automatic VCI→TCBS fallback)"
        )

        for statement in statements:
            try:
                # Use adapter chain (automatic retry + fallback)
                if statement == "balance_sheet":
                    df = self.fund_chain.get_balance_sheet(
                        ticker=ticker.upper(),
                        period=vn_period,
                        lang=self.lang
                    )
                    source_name = "balance_sheet"

                elif statement == "income_statement":
                    df = self.fund_chain.get_income_statement(
                        ticker=ticker.upper(),
                        period=vn_period,
                        lang=self.lang
                    )
                    source_name = "income_statement"

                elif statement == "cash_flow":
                    df = self.fund_chain.get_cash_flow(
                        ticker=ticker.upper(),
                        period=vn_period,
                        lang=self.lang
                    )
                    source_name = "cash_flow"

                elif statement == "ratio":
                    df = self.fund_chain.get_ratios(
                        ticker=ticker.upper(),
                        period=vn_period
                    )
                    source_name = "ratio"

                else:
                    logger.warning(f"Unknown statement type: {statement}")
                    continue

                # Check if data was fetched successfully
                if df is None or df.empty:
                    logger.warning(
                        f"⚠️ No data returned for {ticker}/{statement} "
                        f"(all adapters failed)"
                    )
                    continue

                # Normalize and save
                df = self._normalize_dataframe(df)

                # Save to parquet
                df_path = (
                    self._ticker_dir(ticker) /
                    f"{ticker.upper()}_{statement}_adapter_{vn_period}.parquet"
                )
                df.to_parquet(df_path)

                # Create metadata
                results.append(
                    ReportMeta(
                        ticker=ticker.upper(),
                        statement=statement,
                        period=period,
                        source=f"adapter::{source_name}",
                        fetched_at=datetime.utcnow().isoformat() + "Z",
                        path=str(df_path.relative_to(self.storage_dir.parent)),
                        rows=int(len(df)),
                        extra={"columns": list(df.columns)},
                    )
                )

                logger.info(
                    f"✅ Fetched {statement} for {ticker}: {len(df)} rows"
                )

            except Exception as exc:
                logger.error(
                    f"❌ Error fetching {ticker}/{statement} via adapters: {exc}"
                )
                continue

        return results

    # ------------------------------------------------------------------ #
    # Public API - Tool 1: Financial Reports (via Adapters)
    # ------------------------------------------------------------------ #

    def get_financial_reports(
        self,
        ticker: str,
        period: str = "quarterly",
        report_types: Optional[List[str]] = None,
        force_refresh: bool = False,
    ) -> Dict[str, Any]:
        """
        [TOOL 1] Lấy số liệu tài chính via Adapter Pattern.

        This is the main entry point - uses adapters for automatic
        retry, fallback, and circuit breaker protection.

        Args:
            ticker: Mã cổ phiếu (VD: FPT, CMG)
            period: "quarterly" hoặc "annual"
            report_types: Loại báo cáo cần lấy (balance_sheet, income_statement, cash_flow, ratio)
            force_refresh: True để tải lại từ API

        Returns:
            Dict với metadata các báo cáo đã fetch

        Example:
            >>> service = FundamentalService()
            >>> reports = service.get_financial_reports("FPT", period="annual")
            >>> print(reports['reports'][0]['rows'])
            15
        """
        ticker = ticker.upper()

        # Check cache
        if not force_refresh and not self._should_refresh(ticker, period):
            logger.info(f"📂 Using cached reports for {ticker}")
            return self._load_index(ticker)

        # Fetch from adapters (automatic retry + fallback)
        records: List[ReportMeta] = []

        try:
            start_time = time.time()

            # Fetch via adapter chain
            records = self._fetch_from_adapters(ticker, period, report_types)

            elapsed = time.time() - start_time

            if records:
                # Save index
                self._save_index(ticker, records)

                logger.info(
                    f"✅ Fetched {len(records)} reports for {ticker} "
                    f"in {elapsed:.1f}s via AdapterChain"
                )

                return {
                    "ticker": ticker,
                    "period": period,
                    "reports": [asdict(r) for r in records],
                    "last_updated": datetime.utcnow().isoformat() + "Z",
                    "source": "adapter_chain",
                }
            else:
                logger.error(f"❌ No reports fetched for {ticker}")
                return {
                    "ticker": ticker,
                    "period": period,
                    "reports": [],
                    "error": "All adapters failed to fetch data",
                    "last_updated": datetime.utcnow().isoformat() + "Z",
                }

        except Exception as exc:
            logger.exception(f"Error in get_financial_reports for {ticker}")
            return {
                "ticker": ticker,
                "period": period,
                "reports": [],
                "error": str(exc),
                "last_updated": datetime.utcnow().isoformat() + "Z",
            }

    # ------------------------------------------------------------------ #
    # Public API - Tool 2: RAG Query
    # ------------------------------------------------------------------ #

    def query_financial_reports_rag(
        self,
        query: str,
        ticker: Optional[str] = None,
        top_k: int = 5,
    ) -> Dict[str, Any]:
        """
        [TOOL 2] Query báo cáo tài chính PDF qua Qdrant RAG.

        Args:
            query: Câu hỏi cần trả lời (VD: "Tình hình tài chính FPT năm 2024?")
            ticker: Lọc theo mã cổ phiếu (optional)
            top_k: Số lượng chunks trả về

        Returns:
            Dict với results và metadata
        """
        if self._qdrant_client is None:
            try:
                from qdrant_client import QdrantClient
                self._qdrant_client = QdrantClient(host="localhost", port=6333)
                self._rag_collection = "financial_reports"
            except Exception as e:
                logger.error(f"Failed to init Qdrant: {e}")
                return {
                    "query": query,
                    "results": [],
                    "error": "Qdrant not available",
                }

        try:
            # TODO: Implement RAG query logic
            # This is placeholder - actual implementation depends on Qdrant setup
            logger.warning("RAG query not fully implemented yet")

            return {
                "query": query,
                "ticker": ticker,
                "results": [],
                "message": "RAG feature coming soon",
            }

        except Exception as exc:
            logger.exception(f"Error in RAG query: {exc}")
            return {
                "query": query,
                "results": [],
                "error": str(exc),
            }

    # ------------------------------------------------------------------ #
    # Analysis Methods (Using MetricsCalculator)
    # ------------------------------------------------------------------ #

    def analyze_fundamental(
        self,
        ticker: str,
        years: Optional[List[int]] = None,
    ) -> Dict[str, Any]:
        """
        Phân tích cơ bản tổng hợp cho một mã cổ phiếu.

        Args:
            ticker: Mã cổ phiếu
            years: Danh sách năm cần phân tích (default: 2022-2025)

        Returns:
            Dict chứa kết quả phân tích đa năm
        """
        ticker = ticker.upper()
        years = years or self.default_years

        logger.info(f"🔍 Analyzing fundamentals for {ticker} ({len(years)} years)")

        try:
            # Fetch annual reports
            reports_data = self.get_financial_reports(
                ticker=ticker,
                period="annual",
                force_refresh=False
            )

            if not reports_data.get("reports"):
                return {
                    "ticker": ticker,
                    "error": "No financial reports available",
                    "analysis": None,
                }

            # Load dataframes
            reports_map = {}
            for report in reports_data.get("reports", []):
                statement = report["statement"]
                path = Path(report["path"])

                if not path.exists():
                    path = self.storage_dir.parent / path

                if path.exists():
                    try:
                        df = pd.read_parquet(path)
                        reports_map[statement] = df
                    except Exception as e:
                        logger.warning(f"Failed to load {statement}: {e}")

            # Calculate metrics
            calculator = MetricsCalculator()

            try:
                metrics = calculator.calculate_multi_year_metrics(
                    balance_sheet=reports_map.get("balance_sheet"),
                    income_statement=reports_map.get("income_statement"),
                    cash_flow=reports_map.get("cash_flow"),
                    ratio=reports_map.get("ratio"),
                    years=years,
                )

                return {
                    "ticker": ticker,
                    "years": years,
                    "metrics": asdict(metrics) if metrics else None,
                    "reports_available": list(reports_map.keys()),
                    "analysis_date": datetime.utcnow().isoformat() + "Z",
                }

            except Exception as e:
                logger.error(f"Metrics calculation error for {ticker}: {e}")
                return {
                    "ticker": ticker,
                    "error": f"Metrics calculation failed: {str(e)}",
                    "reports_available": list(reports_map.keys()),
                }

        except Exception as exc:
            logger.exception(f"Error analyzing {ticker}")
            return {
                "ticker": ticker,
                "error": str(exc),
                "analysis": None,
            }

    # ------------------------------------------------------------------ #
    # Health Monitoring (NEW)
    # ------------------------------------------------------------------ #

    def get_adapter_health(self) -> Dict[str, Any]:
        """
        Get health status of fundamental adapters.

        Returns:
            Dict with health metrics

        Example:
            >>> service = FundamentalService()
            >>> health = service.get_adapter_health()
            >>> print(health['fundamental_chain']['vnstock_finance_VCI']['success_rate'])
            95.5
        """
        full_health = AdapterFactory.get_health_report()
        return full_health.get("fundamental_chain", {})

    def log_adapter_health(self):
        """Log current adapter health status"""
        health = self.get_adapter_health()

        logger.info("=" * 60)
        logger.info("Fundamental Adapter Health Report")
        logger.info("=" * 60)

        for adapter_name, metrics in health.items():
            logger.info(f"\n{adapter_name}:")
            logger.info(f"  Status: {metrics['status']}")
            logger.info(f"  Success Rate: {metrics['success_rate']:.1f}%")
            logger.info(f"  Avg Latency: {metrics['avg_latency_ms']:.1f}ms")
            logger.info(f"  Total Requests: {metrics['total_requests']}")

            if metrics['consecutive_failures'] > 0:
                logger.warning(
                    f"  ⚠️ Consecutive Failures: {metrics['consecutive_failures']}"
                )

            if metrics['last_error']:
                logger.error(f"  Last Error: {metrics['last_error'][:100]}...")
