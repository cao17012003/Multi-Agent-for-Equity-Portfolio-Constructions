from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any, Dict, List, Optional

@dataclass
class FinancialMetrics:
    """Container cho các chỉ số tài chính đã tính toán - MULTI-YEAR."""
    ticker: str
    period: str  # quarterly or annual
    years_covered: List[int] = field(default_factory=list)  # [2022, 2023, 2024, 2025]

    # Chỉ số từ vnstock ratio() - LATEST VALUE
    roe: Optional[float] = None
    roa: Optional[float] = None
    pe_ratio: Optional[float] = None
    pb_ratio: Optional[float] = None
    debt_equity: Optional[float] = None
    current_ratio: Optional[float] = None
    quick_ratio: Optional[float] = None
    gross_margin: Optional[float] = None
    operating_margin: Optional[float] = None
    net_margin: Optional[float] = None

    # Chỉ số tính toán thêm
    ocf_net_income_ratio: Optional[float] = None
    fcf: Optional[float] = None
    interest_coverage: Optional[float] = None

    # Growth metrics (YoY, QoQ)
    revenue_yoy: Optional[float] = None
    revenue_qoq: Optional[float] = None
    profit_yoy: Optional[float] = None
    profit_qoq: Optional[float] = None
    ocf_yoy: Optional[float] = None

    # Trend analysis
    revenue_trend: Optional[str] = None  # accelerating, stable, deteriorating
    profit_trend: Optional[str] = None

    # MULTI-YEAR DATA (4 năm: 2022-2025)
    multi_year_revenue: Dict[int, float] = field(default_factory=dict)  # {2022: xxx, 2023: xxx, ...}
    multi_year_profit: Dict[int, float] = field(default_factory=dict)
    multi_year_roe: Dict[int, float] = field(default_factory=dict)
    multi_year_roa: Dict[int, float] = field(default_factory=dict)
    multi_year_debt_equity: Dict[int, float] = field(default_factory=dict)
    multi_year_fcf: Dict[int, float] = field(default_factory=dict)
    multi_year_gross_margin: Dict[int, float] = field(default_factory=dict)

    # MULTI-YEAR GROWTH (YoY cho từng năm)
    multi_year_revenue_growth: Dict[str, float] = field(default_factory=dict)  # {"2023_yoy": 15%, "2024_yoy": 20%}
    multi_year_profit_growth: Dict[str, float] = field(default_factory=dict)

    # TREND SCORING
    overall_growth_score: Optional[float] = None  # 0-100, dựa trên multi-year growth
    financial_health_score: Optional[float] = None  # 0-100, dựa trên leverage/liquidity

    # Data quality
    data_completeness: float = 0.0  # 0.0-1.0
    missing_fields: List[str] = field(default_factory=list)
    warnings: List[str] = field(default_factory=list)

    def to_dict(self) -> Dict[str, Any]:
        """Convert to dictionary for JSON serialization - MULTI-YEAR format."""
        return {
            "ticker": self.ticker,
            "period": self.period,
            "years_covered": self.years_covered,
            "latest_metrics": {
                "profitability": {
                    "roe": self.roe,
                    "roa": self.roa,
                    "gross_margin": self.gross_margin,
                    "operating_margin": self.operating_margin,
                    "net_margin": self.net_margin,
                },
                "valuation": {
                    "pe_ratio": self.pe_ratio,
                    "pb_ratio": self.pb_ratio,
                },
                "leverage": {
                    "debt_equity": self.debt_equity,
                    "interest_coverage": self.interest_coverage,
                },
                "liquidity": {
                    "current_ratio": self.current_ratio,
                    "quick_ratio": self.quick_ratio,
                },
                "cash_flow": {
                    "ocf_net_income_ratio": self.ocf_net_income_ratio,
                    "fcf": self.fcf,
                },
            },
            "growth": {
                "revenue_yoy": self.revenue_yoy,
                "revenue_qoq": self.revenue_qoq,
                "profit_yoy": self.profit_yoy,
                "profit_qoq": self.profit_qoq,
                "ocf_yoy": self.ocf_yoy,
                "revenue_trend": self.revenue_trend,
                "profit_trend": self.profit_trend,
            },
            "multi_year_data": {
                "revenue": self.multi_year_revenue,
                "profit": self.multi_year_profit,
                "roe": self.multi_year_roe,
                "roa": self.multi_year_roa,
                "debt_equity": self.multi_year_debt_equity,
                "fcf": self.multi_year_fcf,
                "gross_margin": self.multi_year_gross_margin,
            },
            "multi_year_growth": {
                "revenue_growth": self.multi_year_revenue_growth,
                "profit_growth": self.multi_year_profit_growth,
            },
            "scores": {
                "overall_growth_score": self.overall_growth_score,
                "financial_health_score": self.financial_health_score,
            },
            "data_quality": {
                "completeness": self.data_completeness,
                "missing_fields": self.missing_fields,
                "warnings": self.warnings,
            }
        }
