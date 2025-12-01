"""
AutoGen FunctionTools cho các Agents.

Định nghĩa các tools theo chuẩn AutoGen 0.4+ FunctionTool.
Tools trả về Dict để LLM xử lý trực tiếp (không JSON string).

Author: AlphaAgents R&D Team
"""

from __future__ import annotations

import logging
from typing import Any, Dict

from autogen_core.tools import FunctionTool

logger = logging.getLogger(__name__)


# ============================================================================ #
# SENTIMENT AGENT TOOLS
# ============================================================================ #

def get_sentiment_data(ticker: str) -> Dict[str, Any]:
    """
    Lấy dữ liệu sentiment từ tin tức cho mã cổ phiếu.

    Args:
        ticker: Mã cổ phiếu (VD: FPT, CMG, VTP)

    Returns:
        Dict chứa phân tích sentiment
    """
    from src.agents.tools import compute_sentiment_analysis

    result, reliability = compute_sentiment_analysis(ticker)

    if result is None:
        return {
            "ticker": ticker,
            "error": "Không có dữ liệu tin tức",
            "reliability": 0.0
        }

    return {
        "ticker": result.ticker,
        "news_count": result.news_count,
        "avg_sentiment": result.avg_sentiment,
        "weighted_sentiment": result.weighted_sentiment,
        "confidence": result.confidence,
        "recent_trend": result.recent_trend,
        "key_events": result.key_events,
        "reliability": reliability,
    }


# ============================================================================ #
# VALUATION AGENT TOOLS
# ============================================================================ #

def get_price_stats(ticker: str, lookback_days: int = 252) -> Dict[str, Any]:
    """
    Lấy thống kê giá và các chỉ số định giá cho mã cổ phiếu.

    Args:
        ticker: Mã cổ phiếu (VD: FPT, CMG, VTP)
        lookback_days: Số ngày lookback (mặc định 252 = 1 năm)

    Returns:
        Dict chứa thống kê giá và risk metrics
    """
    from src.agents.tools import compute_price_stats

    result, reliability = compute_price_stats(ticker, lookback_days)

    if result is None:
        return {
            "ticker": ticker,
            "error": "Không có dữ liệu giá",
            "reliability": 0.0
        }

    return {
        "ticker": result.ticker,
        "current_price": result.current_price,
        "ann_return": result.ann_return,
        "ann_vol": result.ann_vol,
        "sharpe": result.sharpe,
        "max_drawdown": result.max_drawdown,
        "avg_volume": result.avg_volume,
        "last_updated": result.last_updated,
        "reliability": reliability,
    }


# ============================================================================ #
# FUNDAMENTAL AGENT TOOLS
# ============================================================================ #

def get_financial_reports(ticker: str, period: str = "annual") -> Dict[str, Any]:
    """
    Lấy báo cáo tài chính từ vnstock API với tất cả chỉ số đã tính toán.

    MULTI-YEAR: Trả về metrics 4 năm (2022-2025) theo kiến trúc 3+1.

    Args:
        ticker: Mã cổ phiếu (VD: FPT, CMG, VTP)
        period: Kỳ báo cáo ("quarterly" hoặc "annual") - mặc định annual cho trend analysis

    Returns:
        Dict chứa:
        - raw_data: Metadata báo cáo
        - metrics: Multi-year metrics với growth trends
    """
    try:
        from src.services.fundamental_service import get_fundamental_service
        service = get_fundamental_service()

        # Get both raw data and computed metrics
        raw_data = service.get_financial_reports(ticker, period)
        metrics = service.compute_financial_metrics(ticker, period)

        return {
            "ticker": ticker,
            "period": period,
            "years_covered": [2022, 2023, 2024, 2025],
            "raw_data": raw_data,
            "metrics": metrics,
        }
    except Exception as e:
        logger.error(f"Error getting financial reports: {e}")
        return {"ticker": ticker, "error": str(e)}


def query_rag_reports(ticker: str, question: str, top_k: int = 18) -> Dict[str, Any]:
    """
    Query báo cáo PDF từ Qdrant Vector Database (RAG) - MULTI-YEAR.

    Args:
        ticker: Mã cổ phiếu (VD: FPT, CMG, VTP)
        question: Câu hỏi dạng topic-based tiếng Việt
        top_k: Số chunks trả về (mặc định 18 cho multi-year)

    Returns:
        Dict chứa contexts từ RAG với data nhiều năm
    """
    try:
        from src.services.fundamental_service import get_fundamental_service
        service = get_fundamental_service()

        # Use multi-year query nếu RAG pipeline available
        if service.rag_pipeline:
            return service.rag_pipeline.query_multi_year(
                ticker=ticker,
                years=None,  # dùng default config (có thể bao gồm năm mới)
                top_k_per_year=5,
                min_score=0.20,
            )
        return service.query_reports(ticker, question, top_k=top_k)
    except Exception as e:
        logger.error(f"Error querying RAG: {e}")
        return {"ticker": ticker, "question": question, "error": str(e), "contexts": []}


def analyze_fundamental(ticker: str, question: str) -> Dict[str, Any]:
    """
    Phân tích cơ bản tổng hợp MULTI-YEAR (vnstock + RAG) - Kiến trúc 3+1.

    Args:
        ticker: Mã cổ phiếu (VD: FPT, CMG, VTP)
        question: Câu hỏi dạng topic-based tiếng Việt

    Returns:
        Dict chứa:
        - financial_metrics: Multi-year metrics (4 năm)
        - rag_data: Contexts từ PDF nhiều năm
        - analysis_summary: Tóm tắt với scores và trends
    """
    try:
        from src.services.fundamental_service import get_fundamental_service
        service = get_fundamental_service()
        return service.analyze_ticker(
            ticker=ticker,
            question=question,
            period="annual",  # Default annual cho trend analysis
            use_rag=True,
            years=None,  # dùng default config (có thể mở rộng năm)
        )
    except Exception as e:
        logger.error(f"Error analyzing fundamental: {e}")
        return {"ticker": ticker, "question": question, "error": str(e)}


# ============================================================================ #
# FUNCTION TOOL INSTANCES
# ============================================================================ #

# Sentiment Agent Tools
sentiment_tool = FunctionTool(
    get_sentiment_data,
    description="Lấy dữ liệu sentiment từ tin tức cho mã cổ phiếu Việt Nam"
)

# Valuation Agent Tools
price_stats_tool = FunctionTool(
    get_price_stats,
    description="Lấy thống kê giá và risk metrics cho mã cổ phiếu Việt Nam"
)

# Fundamental Agent Tools
financial_reports_tool = FunctionTool(
    get_financial_reports,
    description="Lấy báo cáo tài chính (balance sheet, income statement, cash flow, ratios) từ vnstock API"
)

rag_query_tool = FunctionTool(
    query_rag_reports,
    description="Query báo cáo PDF (BCTC, BCTN) từ Qdrant Vector Database"
)

fundamental_analysis_tool = FunctionTool(
    analyze_fundamental,
    description="Phân tích cơ bản tổng hợp kết hợp vnstock API và RAG"
)


# ============================================================================ #
# TOOL COLLECTIONS BY AGENT
# ============================================================================ #

SENTIMENT_AGENT_TOOLS = [sentiment_tool]

VALUATION_AGENT_TOOLS = [price_stats_tool]

FUNDAMENTAL_AGENT_TOOLS = [
    financial_reports_tool,
    rag_query_tool,
    fundamental_analysis_tool,
]

# All tools
ALL_TOOLS = SENTIMENT_AGENT_TOOLS + VALUATION_AGENT_TOOLS + FUNDAMENTAL_AGENT_TOOLS


__all__ = [
    # Functions
    "get_sentiment_data",
    "get_price_stats",
    "get_financial_reports",
    "query_rag_reports",
    "analyze_fundamental",
    # Tool instances
    "sentiment_tool",
    "price_stats_tool",
    "financial_reports_tool",
    "rag_query_tool",
    "fundamental_analysis_tool",
    # Tool collections
    "SENTIMENT_AGENT_TOOLS",
    "VALUATION_AGENT_TOOLS",
    "FUNDAMENTAL_AGENT_TOOLS",
    "ALL_TOOLS",
]
