"""
Fundamental Analysis Service - Tích hợp vnstock API và Qdrant RAG.

Kiến trúc Hybrid theo AlphaAgents (BlackRock):
- Tool 1: Fundamental Report Pull Tool (vnstock API) → Số liệu tài chính realtime
- Tool 2: Financial Report RAG Tool (Qdrant) → Phân tích định tính từ PDF

Author: AlphaAgents R&D Team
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

from src.settings import (
    RAW_REPORTS_DIR,
    get_fundamental_config,
    WATCHLIST,
)
from src.services.metrics_calculator import MetricsCalculator, FinancialMetrics

logger = logging.getLogger(__name__)

# vnstock import với fallback
try:
    from vnstock import Finance
    VNSTOCK_AVAILABLE = True
except ImportError:
    try:
        from vnstock3 import Finance
        VNSTOCK_AVAILABLE = True
    except ImportError:
        Finance = None
        VNSTOCK_AVAILABLE = False
        logger.warning("vnstock not available. Install: pip install vnstock3")

# Mapping cho vnstock API
FINANCE_METHODS = {
    "balance_sheet": "balance_sheet",
    "income_statement": "income_statement",
    "cash_flow": "cash_flow",
    "ratio": "ratio",
}
VNSTOCK_PERIOD = {"quarterly": "quarter", "annual": "year"}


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
    Service tích hợp cho phân tích cơ bản.
    
    Kết hợp:
    - vnstock API: Lấy số liệu tài chính (balance sheet, income statement, cash flow, ratios)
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
        self.retry = int(report_cfg.get("retry", 3))
        self.refresh_days = int(report_cfg.get("refresh_days", 7))
        self.preferred_sources = report_cfg.get("preferred_sources", ["vnstock"])
        self.vnstock_sources = report_cfg.get("vnstock_sources", ["VCI", "TCBS"])
        self.lang = report_cfg.get("lang", "vi")
        self.watchlist = cfg.get("watchlist", WATCHLIST)
        self.storage_dir = storage_dir or RAW_REPORTS_DIR
        self.default_years = cfg.get("years", [2022, 2023, 2024, 2025])
        
        # Ensure storage directory exists
        self.storage_dir.mkdir(parents=True, exist_ok=True)

        # RAG Pipeline (lazy init)
        self._rag_pipeline = None

        # Metrics Calculator
        self.metrics_calculator = MetricsCalculator()

        logger.info(f"FundamentalService initialized. Storage: {self.storage_dir}")

    @property
    def rag_pipeline(self):
        """Lazy load RAG Pipeline."""
        if self._rag_pipeline is None:
            try:
                from src.rag.rag_pipeline import RAGPipeline
                self._rag_pipeline = RAGPipeline()
            except Exception as e:
                logger.warning(f"RAGPipeline not available: {e}")
                self._rag_pipeline = None
        return self._rag_pipeline

    # ------------------------------------------------------------------ #
    # Private Methods - Storage
    # ------------------------------------------------------------------ #

    def _ticker_dir(self, ticker: str) -> Path:
        """Lấy thư mục lưu trữ cho ticker."""
        base = self.storage_dir / ticker.upper()
        base.mkdir(parents=True, exist_ok=True)
        return base

    def _index_path(self, ticker: str) -> Path:
        """Đường dẫn file index."""
        return self._ticker_dir(ticker) / "report_index.json"

    def _load_index(self, ticker: str) -> Dict[str, Any]:
        """Load index từ file."""
        idx_path = self._index_path(ticker)
        if idx_path.exists():
            try:
                return json.loads(idx_path.read_text(encoding="utf-8"))
            except json.JSONDecodeError:
                pass
        return {"reports": []}

    def _save_index(self, ticker: str, records: List[ReportMeta]) -> None:
        """Lưu index vào file."""
        payload = {
            "ticker": ticker.upper(),
            "updated_at": datetime.utcnow().isoformat() + "Z",
            "reports": [asdict(item) for item in records],
        }
        self._index_path(ticker).write_text(
            json.dumps(payload, ensure_ascii=False, indent=2), 
            encoding="utf-8"
        )

    def _should_refresh(self, ticker: str, period: str = "quarterly") -> bool:
        """Kiểm tra có cần refresh cache không."""
        idx = self._load_index(ticker)
        # Cache trống → luôn refresh để tránh kẹt trạng thái không dữ liệu
        if not idx.get("reports"):
            return True
        updated_at = idx.get("updated_at")
        if not updated_at:
            return True
        try:
            ts = datetime.fromisoformat(updated_at.replace("Z", ""))
            if datetime.utcnow() - ts > timedelta(days=self.refresh_days):
                return True
        except ValueError:
            return True
        return False

    # ------------------------------------------------------------------ #
    # Data unification helpers
    # ------------------------------------------------------------------ #

    def _select_year_value(self, data: Dict[Any, Any], year: int) -> Optional[Any]:
        """Lấy giá trị theo năm từ dict có key int/str."""
        return data.get(year) if year in data else data.get(str(year))

    # ------------------------------------------------------------------ #
    # Private Methods - vnstock API
    # ------------------------------------------------------------------ #

    def _map_period(self, period: str) -> str:
        """Map period string to vnstock format."""
        return VNSTOCK_PERIOD.get(period.lower(), "quarter")

    def _normalize_dataframe(self, df: pd.DataFrame) -> pd.DataFrame:
        """Chuẩn hóa DataFrame."""
        df = df.copy()
        df.columns = [str(col).strip() for col in df.columns]
        if isinstance(df.index, pd.MultiIndex):
            df = df.reset_index()
        return df

    def _fetch_vnstock_finance(
        self,
        ticker: str,
        period: str,
        report_types: Optional[List[str]] = None,
    ) -> List[ReportMeta]:
        """Fetch dữ liệu từ vnstock API."""
        if not VNSTOCK_AVAILABLE:
            logger.warning("vnstock not available, skipping API fetch")
            return []

        statements = report_types or list(FINANCE_METHODS.keys())
        vn_period = self._map_period(period)
        results: List[ReportMeta] = []

        for provider in self.vnstock_sources:
            try:
                finance = Finance(symbol=ticker.upper(), source=provider)
            except Exception as exc:
                logger.warning(f"Cannot init Finance for {ticker} ({provider}): {exc}")
                continue

            provider_records: List[ReportMeta] = []
            for statement in statements:
                method_name = FINANCE_METHODS.get(statement)
                if not method_name or not hasattr(finance, method_name):
                    continue

                try:
                    fn = getattr(finance, method_name)
                    kwargs: Dict[str, Any] = {"period": vn_period}

                    if method_name in {"income_statement", "balance_sheet", "cash_flow"}:
                        if provider.upper() == "VCI":
                            kwargs["lang"] = self.lang
                            kwargs["dropna"] = False
                    if method_name == "ratio":
                        kwargs["get_all"] = True

                    df = fn(**kwargs)
                    if df is None or df.empty:
                        continue

                    df = self._normalize_dataframe(pd.DataFrame(df))

                    # Save to parquet
                    df_path = self._ticker_dir(ticker) / f"{ticker.upper()}_{statement}_{provider.lower()}_{vn_period}.parquet"
                    df.to_parquet(df_path)

                    provider_records.append(
                        ReportMeta(
                            ticker=ticker.upper(),
                            statement=statement,
                            period=period,
                            source=f"vnstock::{provider}",
                            fetched_at=datetime.utcnow().isoformat() + "Z",
                            path=str(df_path.relative_to(self.storage_dir.parent)),
                            rows=int(len(df)),
                            extra={"columns": list(df.columns)},
                        )
                    )
                except Exception as exc:
                    logger.warning(f"vnstock error {ticker}/{statement} ({provider}): {exc}")
                    continue

            if provider_records:
                results.extend(provider_records)
                break  # Ưu tiên provider đầu tiên có dữ liệu

        return results

    # ------------------------------------------------------------------ #
    # Public API - Tool 1: Financial Reports (vnstock)
    # ------------------------------------------------------------------ #

    def get_financial_reports(
        self,
        ticker: str,
        period: str = "quarterly",
        report_types: Optional[List[str]] = None,
        force_refresh: bool = False,
    ) -> Dict[str, Any]:
        """
        [TOOL 1] Lấy số liệu tài chính từ vnstock API.

        Args:
            ticker: Mã cổ phiếu (VD: FPT, CMG)
            period: "quarterly" hoặc "annual"
            report_types: Loại báo cáo cần lấy (balance_sheet, income_statement, cash_flow, ratio)
            force_refresh: True để tải lại từ API

        Returns:
            Dict với metadata các báo cáo đã fetch
        """
        ticker = ticker.upper()

        # Check cache
        if not force_refresh and not self._should_refresh(ticker, period):
            logger.info(f"Using cached reports for {ticker}")
            return self._load_index(ticker)

        # Fetch from vnstock
        records: List[ReportMeta] = []
        if "vnstock" in self.preferred_sources:
            records.extend(self._fetch_vnstock_finance(ticker, period, report_types))

        if not records:
            # Giữ cache cũ nếu có; tránh ghi đè updated_at khi không fetch được gì
            cached = self._load_index(ticker)
            if cached.get("reports"):
                return cached
            return {
                "ticker": ticker,
                "updated_at": None,
                "reports": [],
                "error": "No data fetched from vnstock; check connectivity/package/install.",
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
                    logger.debug(f"Loaded {statement_type} from {latest_file.name}")
                except Exception as e:
                    logger.warning(f"Error loading {statement_type}: {e}")
                    dataframes[statement_type] = None
            else:
                logger.warning(f"No parquet file found for {ticker} {statement_type}")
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
    # Public API - Tool 2: RAG Query (Qdrant)
    # ------------------------------------------------------------------ #

    def query_reports(
        self,
        ticker: str,
        question: str,
        year: Optional[int] = None,
        report_type: Optional[str] = None,
        top_k: int = 5,
    ) -> Dict[str, Any]:
        """
        [TOOL 2] Query báo cáo PDF từ Qdrant Vector Database.

        Args:
            ticker: Mã cổ phiếu
            question: Câu hỏi hoặc thông tin cần tìm
            year: Năm báo cáo (optional)
            report_type: Loại báo cáo (optional):
                - "financial_statements" (BCTC)
                - "annual_report" (BCTN)
                - "resolution" (Nghị quyết ĐHĐCĐ)
            top_k: Số chunks trả về

        Returns:
            Dict với contexts từ RAG
        """
        if not self.rag_pipeline:
            return {
                "question": question,
                "ticker": ticker.upper(),
                "contexts": [],
                "total_found": 0,
                "error": "RAG Pipeline not available. Check Qdrant connection.",
            }

        return self.rag_pipeline.query(
            ticker=ticker,
            question=question,
            year=year,
            report_type=report_type,
            top_k=top_k,
        )

    def list_available_reports(self, ticker: str) -> Dict[str, Any]:
        """Liệt kê báo cáo có trong Qdrant cho ticker."""
        if not self.rag_pipeline:
            return {"ticker": ticker, "error": "RAG Pipeline not available"}
        return self.rag_pipeline.list_available_reports(ticker)

    # ------------------------------------------------------------------ #
    # Public API - Combined Analysis
    # ------------------------------------------------------------------ #

    def analyze_ticker(
        self,
        ticker: str,
        question: str,
        period: str = "annual",
        use_rag: bool = True,
        force_refresh: bool = False,
        years: List[int] = None,
    ) -> Dict[str, Any]:
        """
        Phân tích tổng hợp MULTI-YEAR cho một mã cổ phiếu (kiến trúc 3+1).

        Kết hợp cả vnstock API và RAG để trả lời câu hỏi với dữ liệu 4 năm.

        Args:
            ticker: Mã cổ phiếu
            question: Câu hỏi cần phân tích
            period: Kỳ báo cáo (quarterly/annual) - mặc định annual cho trend
            use_rag: Có sử dụng RAG không
            force_refresh: Có refresh dữ liệu không
            years: Danh sách năm (default: [2022, 2023, 2024, 2025])

        Returns:
            Dict với multi-year data từ API + RAG
        """
        ticker = ticker.upper()
        if years is None:
            years = self.default_years  # 3+1 strategy

        # Validate ticker
        if ticker not in self.watchlist:
            return {
                "ticker": ticker,
                "question": question,
                "error": f"Ticker {ticker} không trong watchlist. Chỉ hỗ trợ: {', '.join(self.watchlist)}",
            }

        result = {
            "ticker": ticker,
            "question": question,
            "years_analyzed": years,
            "timestamp": datetime.utcnow().isoformat() + "Z",
        }

        # 1. Get vnstock data with computed metrics
        try:
            result["vnstock_data"] = self.get_financial_reports(
                ticker=ticker,
                period=period,
                force_refresh=force_refresh,
            )
            result["financial_metrics"] = self.compute_financial_metrics(
                ticker=ticker,
                period=period,
                force_refresh=False,
            )
        except Exception as e:
            logger.error(f"vnstock error for {ticker}: {e}")
            result["vnstock_data"] = {"error": str(e)}
            result["financial_metrics"] = {"error": str(e)}

        # 2. Get RAG data using MULTI-YEAR query
        if use_rag and self.rag_pipeline:
            try:
                # Use multi-year query để lấy dữ liệu từ tất cả các năm
                rag_result = self.rag_pipeline.query_multi_year(
                    ticker=ticker,
                    question=question,  # Pass user question for dynamic expansion
                    years=years,
                    top_k_per_year=5,
                    min_score=0.20,
                )
                result["rag_data"] = rag_result
                narrative_chunks = rag_result.get("narrative_chunks", [])

                # Since we removed PDF extraction, we rely solely on API for metrics
                # and RAG for narrative insights.
                
                result["data_source"] = "VNSTOCK_PRIMARY"
                result["narrative_insights"] = narrative_chunks

            except Exception as e:
                logger.error(f"RAG error for {ticker}: {e}")
                result["rag_data"] = {"error": str(e)}

        # 5. Add analysis summary
        result["analysis_summary"] = self._generate_analysis_summary(result)

        return result

    def _generate_analysis_summary(self, result: Dict[str, Any]) -> Dict[str, Any]:
        """Generate summary từ dữ liệu đã thu thập."""
        summary = {
            "data_source": result.get("data_source", "UNKNOWN"),
            "years_covered": result.get("years_analyzed", []),
        }

        # Extract key metrics for summary
        metrics = result.get("financial_metrics", {})
        if isinstance(metrics, dict) and "error" not in metrics:
            summary["latest_roe"] = metrics.get("latest_metrics", {}).get("profitability", {}).get("roe")
            summary["latest_debt_equity"] = metrics.get("latest_metrics", {}).get("leverage", {}).get("debt_equity")
            summary["revenue_trend"] = metrics.get("growth", {}).get("revenue_trend")
            summary["profit_trend"] = metrics.get("growth", {}).get("profit_trend")
            summary["growth_score"] = metrics.get("scores", {}).get("overall_growth_score")
            summary["health_score"] = metrics.get("scores", {}).get("financial_health_score")

        # Count RAG contexts
        rag_data = result.get("rag_data", {})
        if isinstance(rag_data, dict):
            summary["rag_chunks_found"] = rag_data.get("total_found", 0)
            summary["rag_year_stats"] = rag_data.get("year_stats", {})

        return summary


# Singleton instance để dùng trong debate.py
_fundamental_service: Optional[FundamentalService] = None


def get_fundamental_service() -> FundamentalService:
    """Lấy singleton instance của FundamentalService."""
    global _fundamental_service
    if _fundamental_service is None:
        _fundamental_service = FundamentalService()
    return _fundamental_service
