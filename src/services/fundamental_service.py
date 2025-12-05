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
from src.rag.rag_pipeline import RAGPipeline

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
        self.metrics_calculator = MetricsCalculator()
        logger.info("✅ FundamentalService initialized with AdapterChain")

        # RAG Pipeline (lazy init)
        self.rag_pipeline = RAGPipeline()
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

        self._save_index(ticker, records)
        return self._load_index(ticker)

    def compute_financial_metrics(
        self,
        ticker: str,
        period: str = "quarterly",
        force_refresh: bool = False,
    ) -> Dict[str, Any]:
        """
        [ENHANCED TOOL 1] Tính toán tất cả chỉ số tài chính từ vnstock data.

        Trả về:
        - Tất cả chỉ số từ vnstock ratio() (ROE, P/E, P/B, etc.)
        - Chỉ số tính toán thêm (OCF/Net Income, FCF, Interest Coverage)
        - Growth metrics (YoY, QoQ)
        - Trend analysis (accelerating, stable, deteriorating)
        - Data quality assessment

        Args:
            ticker: Mã cổ phiếu
            period: "quarterly" hoặc "annual"
            force_refresh: True để tải lại từ API

        Returns:
            Dict với tất cả metrics đã tính toán
        """
        ticker = ticker.upper()

        # 1. Ensure data is fetched
        self.get_financial_reports(ticker, period, force_refresh=force_refresh)

        # 2. Load DataFrames from parquet files
        ticker_dir = self._ticker_dir(ticker)
        dataframes = {}

        for statement_type in ["ratio", "balance_sheet", "income_statement", "cash_flow"]:
            # Try to find parquet file
            pattern = f"{ticker}_{statement_type}_*.parquet"
            files = list(ticker_dir.glob(pattern))

            if files:
                # Get most recent file
                latest_file = max(files, key=lambda p: p.stat().st_mtime)
                try:
                    df = pd.read_parquet(latest_file)
                    dataframes[statement_type] = df
                    logger.debug(f"  ✅ Loaded {statement_type}: {len(df)} rows, {len(df.columns)} columns")
                except Exception as e:
                    logger.warning(f"  ⚠️ Error loading {statement_type}: {e}")
                    dataframes[statement_type] = None
            else:
                logger.warning(f"  ⚠️ No parquet file found for {ticker} {statement_type}")
                dataframes[statement_type] = None

        # 3. Compute metrics using MetricsCalculator
        metrics = self.metrics_calculator.compute_all_metrics(
            ticker=ticker,
            ratio_df=dataframes.get("ratio"),
            balance_sheet_df=dataframes.get("balance_sheet"),
            income_statement_df=dataframes.get("income_statement"),
            cash_flow_df=dataframes.get("cash_flow"),
            period=period,
        )

        # 4. Return as dict
        return metrics.to_dict()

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
        question: str = None,
        years: Optional[List[int]] = None,
        period: str = "annual",
        use_rag: bool = True,
    ) -> Dict[str, Any]:
        """
        Phân tích cơ bản tổng hợp cho một mã cổ phiếu.

        Args:
            ticker: Mã cổ phiếu
            question: Câu hỏi từ user (để RAG tìm kiếm)
            years: Danh sách năm cần phân tích (default: 2022-2025)
            period: "annual" hoặc "quarterly"
            use_rag: Có sử dụng RAG để đọc báo cáo không

        Returns:
            Dict chứa kết quả phân tích đa năm
        """
        ticker = ticker.upper()
        years = years or self.default_years
        result = {}  # Initialize result dictionary

        # Pipeline logging
        logger.info(f"📊 FundamentalAgent analyzing {ticker}")
        logger.info(f"   Question: '{str(question)[:100]}...' (period={period}, use_rag={use_rag})")

        # Validate ticker
        if ticker not in self.watchlist:
            logger.warning(f"❌ {ticker} not in whitelist: {self.watchlist}")
            return {
                "ticker": ticker,
                "question": question,
                "error": f"Ticker {ticker} không trong watchlist. Chỉ hỗ trợ: {', '.join(self.watchlist)}",
            }

        try:
            # 1. Fetch Financial Data (vnstock)
            logger.info(f"🔄 Fetching vnstock data for {ticker}...")
            vnstock_data = self.get_financial_reports(
                ticker=ticker,
                period=period,
                force_refresh=False
            )
            result["vnstock_data"] = vnstock_data
            reports_count = len(vnstock_data.get("reports", []))
            logger.info(f"✅ vnstock: {reports_count} reports fetched")
            
            # 2. Compute Metrics
            logger.info(f"🧮 Computing financial metrics...")
            financial_metrics = self.compute_financial_metrics(
                ticker=ticker,
                period=period,
                force_refresh=False,
            )
            result["financial_metrics"] = financial_metrics

            if "error" in financial_metrics:
                logger.error(f"❌ Metrics computation failed: {financial_metrics['error']}")
            else:
                logger.info(f"✅ Metrics computed successfully")

            # 3. RAG Analysis (Optional)
            if use_rag and question:
                try:
                    logger.info(f"🔍 Querying RAG for: '{question[:80]}...'")
                    # Use multi-year query để lấy dữ liệu từ tất cả các năm
                    rag_result = self.rag_pipeline.query_multi_year(
                        ticker=ticker,
                        question=question,  # Pass user question for dynamic expansion
                        years=years,
                    )
                    result["rag_data"] = rag_result
                    
                    # Log RAG results
                    total_found = rag_result.get("total_found", 0)
                    year_stats = rag_result.get("year_stats", {})
                    generated_queries = rag_result.get("generated_queries", [])
                    logger.info(f"✅ RAG found {total_found} chunks")
                    logger.info(f"   Year distribution: {year_stats}")
                    if generated_queries:
                        logger.info(f"   Generated queries: {generated_queries[:3]}...")
                    
                except Exception as e:
                    logger.error(f"❌ RAG error for {ticker}: {e}")
                    result["rag_data"] = {"error": str(e)}
            else:
                result["rag_data"] = {"message": "RAG skipped (no question or use_rag=False)"}

            # 4. Final Result Assembly
            # Load dataframes for availability check
            reports_map = {}
            for report in vnstock_data.get("reports", []):
                statement = report["statement"]
                path = Path(report["path"])

                if not path.exists():
                    path = self.storage_dir.parent / path

                if path.exists():
                    reports_map[statement] = str(path)

            return {
                "ticker": ticker,
                "years": years,
                "vnstock_data": vnstock_data,
                "financial_metrics": financial_metrics,
                "rag_data": result.get("rag_data"),
                "reports_available": list(reports_map.keys()),
                "analysis_date": datetime.utcnow().isoformat() + "Z",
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
