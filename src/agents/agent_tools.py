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
        ticker: Mã cổ phiếu (VD: FPT, CMG, SAM)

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
        ticker: Mã cổ phiếu (VD: FPT, CMG, SAM)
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
        ticker: Mã cổ phiếu (VD: FPT, CMG, SAM)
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
        ticker: Mã cổ phiếu (VD: FPT, CMG, SAM)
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
                question=question,  # Enable dynamic query expansion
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
        ticker: Mã cổ phiếu (VD: FPT, CMG, SAM)
                ⚠️ CHỈ HỖ TRỢ: FPT, CMG, ELC, DGW, SAM, CTR, VGI, SGT, FOX, ITD
        question: Câu hỏi dạng topic-based tiếng Việt
                  (VD: "phân tích toàn diện các chỉ tiêu tài chính giai đoạn 2022-2025")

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
# SYSTEM HEALTH MONITORING TOOLS (NEW - Phase 3)
# ============================================================================ #

def check_data_adapters_health() -> Dict[str, Any]:
    """
    Kiểm tra health status của tất cả data adapters.

    Tool này giúp agents và moderator monitor trạng thái hệ thống
    để đưa ra quyết định thông minh khi có vấn đề.

    Returns:
        Dict chứa:
        - overall_status: "healthy", "degraded", hoặc "critical"
        - price_adapters: Health metrics cho price data adapters
        - fundamental_adapters: Health metrics cho fundamental data adapters
        - recommendations: Khuyến nghị cho agents

    Example Response:
        {
            "overall_status": "healthy",
            "price_adapters": {
                "vnstock_quote_VCI": {
                    "status": "available",
                    "success_rate": 95.5,
                    "avg_latency_ms": 234.5,
                    "consecutive_failures": 0
                },
                "vnstock_quote_TCBS": {...}
            },
            "fundamental_adapters": {...},
            "recommendations": [
                "All systems operational",
                "Data quality: GOOD"
            ]
        }
    """
    try:
        from src.adapters import AdapterFactory

        # Get comprehensive health report
        health = AdapterFactory.get_health_report()

        # Analyze overall status
        all_adapters = {}
        for chain_name, adapters in health.items():
            all_adapters.update(adapters)

        # Calculate metrics
        total_adapters = len(all_adapters)
        available_count = sum(
            1 for m in all_adapters.values()
            if m.get("status") == "available"
        )
        circuit_open_count = sum(
            1 for m in all_adapters.values()
            if m.get("status") == "circuit_open"
        )
        low_success_rate_count = sum(
            1 for m in all_adapters.values()
            if m.get("success_rate", 100) < 80
        )

        # Determine overall status
        if circuit_open_count == total_adapters:
            overall_status = "critical"
        elif circuit_open_count > 0 or low_success_rate_count > 0:
            overall_status = "degraded"
        else:
            overall_status = "healthy"

        # Generate recommendations
        recommendations = []
        if overall_status == "healthy":
            recommendations.append("All data adapters operational")
            recommendations.append("Data quality: GOOD")
            recommendations.append("Safe to proceed with analysis")
        elif overall_status == "degraded":
            recommendations.append(f"Warning: {low_success_rate_count} adapter(s) degraded")
            recommendations.append("Data quality may be reduced")
            recommendations.append("Consider using alternative sources")
        else:  # critical
            recommendations.append("CRITICAL: All adapters unavailable")
            recommendations.append("Cannot fetch real-time data")
            recommendations.append("Use cached data or abort analysis")

        return {
            "overall_status": overall_status,
            "price_adapters": health.get("price_chain", {}),
            "fundamental_adapters": health.get("fundamental_chain", {}),
            "summary": {
                "total_adapters": total_adapters,
                "available": available_count,
                "circuit_open": circuit_open_count,
                "degraded": low_success_rate_count,
            },
            "recommendations": recommendations,
            "timestamp": health.get("timestamp", "N/A"),
        }

    except Exception as e:
        logger.error(f"Error checking adapter health: {e}")
        return {
            "overall_status": "error",
            "error": str(e),
            "recommendations": [
                "Health check failed",
                "Proceed with caution"
            ]
        }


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

# System Health Monitoring Tools (NEW - Phase 3)
adapter_health_tool = FunctionTool(
    check_data_adapters_health,
    description="Kiểm tra health status của data adapters (price & fundamental). "
                "Giúp moderator và agents đưa ra quyết định thông minh khi có vấn đề với data sources."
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

# System monitoring tools (available to all agents/moderator)
SYSTEM_MONITORING_TOOLS = [adapter_health_tool]

# All tools
ALL_TOOLS = (
    SENTIMENT_AGENT_TOOLS +
    VALUATION_AGENT_TOOLS +
    FUNDAMENTAL_AGENT_TOOLS +
    SYSTEM_MONITORING_TOOLS
)


__all__ = [
    # Functions
    "get_sentiment_data",
    "get_price_stats",
    "get_financial_reports",
    "query_rag_reports",
    "analyze_fundamental",
    "check_data_adapters_health",  # NEW
    # Tool instances
    "sentiment_tool",
    "price_stats_tool",
    "financial_reports_tool",
    "rag_query_tool",
    "fundamental_analysis_tool",
    "adapter_health_tool",  # NEW
    # Tool collections
    "SENTIMENT_AGENT_TOOLS",
    "VALUATION_AGENT_TOOLS",
    "FUNDAMENTAL_AGENT_TOOLS",
    "SYSTEM_MONITORING_TOOLS",  # NEW
    "ALL_TOOLS",
]
