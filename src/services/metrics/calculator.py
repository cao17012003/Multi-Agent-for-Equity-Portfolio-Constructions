from __future__ import annotations

import logging
from typing import Any, Dict, List, Optional

import pandas as pd

from src.services.metrics.models import FinancialMetrics
from src.services.metrics.utils import series_from_df
from src.services.metrics.formulas import (
    parse_ratio_dataframe,
    calculate_ocf_net_income_ratio,
    calculate_fcf,
    calculate_interest_coverage
)
from src.services.metrics.analysis import (
    compute_yoy_dict,
    compute_cagr,
    trend_label,
    detect_trend,
    detect_multi_year_trend,
    calculate_growth_metrics,
    calculate_growth_score,
    calculate_health_score,
    assess_data_quality
)

logger = logging.getLogger(__name__)

class MetricsCalculator:
    """
    Calculator cho các chỉ số tài chính.

    Workflow:
    1. Parse vnstock ratio DataFrame → extract ROE, P/E, etc.
    2. Calculate missing metrics từ balance_sheet, income_statement, cash_flow
    3. Calculate growth metrics (YoY, QoQ)
    4. Detect trends và data quality issues
    """

    def __init__(self):
        """Initialize calculator."""
        self.logger = logger

    def parse_ratio_dataframe(
        self,
        ratio_df: pd.DataFrame,
        ticker: str,
        period: str = "quarterly"
    ) -> Dict[str, Optional[float]]:
        """Wrapper for parse_ratio_dataframe."""
        return parse_ratio_dataframe(ratio_df, ticker, period)

    def calculate_ocf_net_income_ratio(
        self,
        cash_flow_df: pd.DataFrame,
        income_statement_df: pd.DataFrame
    ) -> Optional[float]:
        """Wrapper for calculate_ocf_net_income_ratio."""
        return calculate_ocf_net_income_ratio(cash_flow_df, income_statement_df)

    def calculate_fcf(self, cash_flow_df: pd.DataFrame) -> Optional[float]:
        """Wrapper for calculate_fcf."""
        return calculate_fcf(cash_flow_df)

    def calculate_interest_coverage(self, income_statement_df: pd.DataFrame) -> Optional[float]:
        """Wrapper for calculate_interest_coverage."""
        return calculate_interest_coverage(income_statement_df)

    def compute_all_metrics(
        self,
        ticker: str,
        ratio_df: Optional[pd.DataFrame] = None,
        balance_sheet_df: Optional[pd.DataFrame] = None,
        income_statement_df: Optional[pd.DataFrame] = None,
        cash_flow_df: Optional[pd.DataFrame] = None,
        period: str = "quarterly"
    ) -> FinancialMetrics:
        """
        Tính toán tất cả các chỉ số tài chính từ các DataFrame.

        Args:
            ticker: Mã cổ phiếu
            ratio_df: DataFrame từ vnstock Finance.ratio()
            balance_sheet_df: DataFrame từ vnstock Finance.balance_sheet()
            income_statement_df: DataFrame từ vnstock Finance.income_statement()
            cash_flow_df: DataFrame từ vnstock Finance.cash_flow()
            period: Kỳ báo cáo

        Returns:
            FinancialMetrics object
        """
        metrics = FinancialMetrics(ticker=ticker, period=period)

        # 1. Parse Ratio DataFrame (Core metrics)
        if ratio_df is not None:
            parsed = parse_ratio_dataframe(ratio_df, ticker, period)
            for k, v in parsed.items():
                if hasattr(metrics, k):
                    setattr(metrics, k, v)

        # 2. Calculate derived metrics
        metrics.ocf_net_income_ratio = calculate_ocf_net_income_ratio(cash_flow_df, income_statement_df)
        metrics.fcf = calculate_fcf(cash_flow_df)
        metrics.interest_coverage = calculate_interest_coverage(income_statement_df)

        # 3. Calculate Growth (YoY/QoQ) - Simple logic for single period
        # Note: For full multi-year growth, we use compute_multi_year_metrics
        # Here we just try to get latest growth if available in dataframes
        # (Simplified for now as Fundamental Agent relies more on multi-year)

        # 4. Populate multi-year series (if DataFrames contain history)
        try:
            # Revenue & Profit from Income Statement
            if income_statement_df is not None:
                # Common column names for Revenue/Profit
                rev_cols = ["Doanh thu thuần", "Net Revenue", "revenue", "net_revenue"]
                profit_cols = ["Lợi nhuận sau thuế của Cổ đông công ty mẹ", "Net Profit", "net_profit", "profit_after_tax"]
                
                rev_series = series_from_df(income_statement_df, rev_cols)
                profit_series = series_from_df(income_statement_df, profit_cols)
                
                if rev_series:
                    metrics.multi_year_revenue = rev_series
                if profit_series:
                    metrics.multi_year_profit = profit_series

            # ROE/ROA from Ratio
            if ratio_df is not None:
                roe_cols = ["ROE (%)", "ROE"]
                roa_cols = ["ROA (%)", "ROA"]
                
                roe_series = series_from_df(ratio_df, roe_cols)
                roa_series = series_from_df(ratio_df, roa_cols)
                
                if roe_series:
                    metrics.multi_year_roe = roe_series
                if roa_series:
                    metrics.multi_year_roa = roa_series

        except Exception as e:
            self.logger.warning(f"Populate multi-year series failed: {e}")

        # 4b. Calculate Growth Metrics from Series
        if metrics.multi_year_revenue or metrics.multi_year_profit:
            try:
                growth_res = calculate_growth_metrics(
                    revenue_series=metrics.multi_year_revenue,
                    profit_series=metrics.multi_year_profit,
                    period=period
                )
                metrics.revenue_yoy = growth_res.get("revenue_yoy")
                metrics.profit_yoy = growth_res.get("profit_yoy")
                metrics.multi_year_revenue_growth = growth_res.get("multi_year_revenue_growth", {})
                metrics.multi_year_profit_growth = growth_res.get("multi_year_profit_growth", {})
                
                # Update trends if calculated
                if growth_res.get("revenue_trend"):
                    metrics.revenue_trend = growth_res.get("revenue_trend")
                if growth_res.get("profit_trend"):
                    metrics.profit_trend = growth_res.get("profit_trend")
                    
                # Calculate scores
                metrics.overall_growth_score = calculate_growth_score(metrics)
                metrics.financial_health_score = calculate_health_score(metrics)
                
            except Exception as e:
                self.logger.warning(f"Calculate growth metrics failed: {e}")

        # 5. Detect trends fallback
        if income_statement_df is not None and not income_statement_df.empty:
            metrics.revenue_trend = metrics.revenue_trend or detect_trend(income_statement_df, "revenue")
            metrics.profit_trend = metrics.profit_trend or detect_trend(income_statement_df, "net_profit")

        # 6. Assess data quality
        metrics.data_completeness, metrics.missing_fields, metrics.warnings = (
            assess_data_quality(metrics)
        )

        return metrics

    def compute_multi_year_metrics(
        self,
        ticker: str,
        yearly_data: Dict[int, Dict[str, pd.DataFrame]],
        period: str = "annual"
    ) -> FinancialMetrics:
        """
        Tính toán metrics từ dữ liệu NHIỀU NĂM (kiến trúc 3+1).

        Args:
            ticker: Mã cổ phiếu
            yearly_data: Dict với key = năm, value = Dict DataFrames
                {2022: {"ratio": df, "income": df, ...}, 2023: {...}, ...}
            period: "annual" hoặc "quarterly"

        Returns:
            FinancialMetrics với multi-year data và scores
        """
        metrics = FinancialMetrics(ticker=ticker, period=period)
        years = sorted(yearly_data.keys())
        metrics.years_covered = years

        # Fill multi-year data
        for year in years:
            data = yearly_data[year]
            
            # Compute for single year
            single_year_metrics = self.compute_all_metrics(
                ticker=ticker,
                ratio_df=data.get("ratio"),
                balance_sheet_df=data.get("balance_sheet"),
                income_statement_df=data.get("income_statement"),
                cash_flow_df=data.get("cash_flow"),
                period=period
            )

            # Aggregate
            if single_year_metrics.multi_year_revenue:
                metrics.multi_year_revenue.update(single_year_metrics.multi_year_revenue)
            if single_year_metrics.multi_year_profit:
                metrics.multi_year_profit.update(single_year_metrics.multi_year_profit)
            
            # Store single point metrics into multi-year dicts
            if single_year_metrics.roe is not None:
                metrics.multi_year_roe[year] = single_year_metrics.roe
            if single_year_metrics.roa is not None:
                metrics.multi_year_roa[year] = single_year_metrics.roa
            if single_year_metrics.debt_equity is not None:
                metrics.multi_year_debt_equity[year] = single_year_metrics.debt_equity
            if single_year_metrics.fcf is not None:
                metrics.multi_year_fcf[year] = single_year_metrics.fcf
            if single_year_metrics.gross_margin is not None:
                metrics.multi_year_gross_margin[year] = single_year_metrics.gross_margin

        # Set latest metrics
        if years:
            latest_year = years[-1]
            latest_data = yearly_data[latest_year]
            latest_metrics = self.compute_all_metrics(
                ticker=ticker,
                ratio_df=latest_data.get("ratio"),
                balance_sheet_df=latest_data.get("balance_sheet"),
                income_statement_df=latest_data.get("income_statement"),
                cash_flow_df=latest_data.get("cash_flow"),
                period=period
            )
            # Copy latest values
            for field in latest_metrics.__dataclass_fields__:
                if field not in ["multi_year_revenue", "multi_year_profit", "multi_year_roe", 
                               "multi_year_roa", "multi_year_debt_equity", "multi_year_fcf", 
                               "multi_year_gross_margin", "multi_year_growth", "years_covered"]:
                    setattr(metrics, field, getattr(latest_metrics, field))

        # Compute Growth & Trends
        metrics.multi_year_revenue_growth = compute_yoy_dict(metrics.multi_year_revenue)
        metrics.multi_year_profit_growth = compute_yoy_dict(metrics.multi_year_profit)
        
        # Add CAGR
        rev_cagr = compute_cagr(metrics.multi_year_revenue)
        profit_cagr = compute_cagr(metrics.multi_year_profit)
        if rev_cagr is not None:
            metrics.multi_year_revenue_growth["cagr"] = rev_cagr * 100
        if profit_cagr is not None:
            metrics.multi_year_profit_growth["cagr"] = profit_cagr * 100

        # Latest YoY
        latest_growth_key = f"{years[-1]}_yoy" if years else ""
        metrics.revenue_yoy = metrics.multi_year_revenue_growth.get(latest_growth_key)
        metrics.profit_yoy = metrics.multi_year_profit_growth.get(latest_growth_key)

        # Calculate scores
        metrics.overall_growth_score = calculate_growth_score(metrics)
        metrics.financial_health_score = calculate_health_score(metrics)

        # Detect trends
        metrics.revenue_trend = detect_multi_year_trend(metrics.multi_year_revenue)
        metrics.profit_trend = detect_multi_year_trend(metrics.multi_year_profit)

        # Data quality
        metrics.data_completeness, metrics.missing_fields, metrics.warnings = (
            assess_data_quality(metrics)
        )

        return metrics

    def compute_from_unified(
        self,
        ticker: str,
        unified_data: Dict[int, Dict[str, Any]],
        period: str = "annual",
    ) -> FinancialMetrics:
        """
        Tính metrics từ unified dataset (API > PDF).

        Args:
            ticker: mã cổ phiếu
            unified_data: Dict {year: {...}} đã merge
            period: kỳ báo cáo
        """
        metrics = FinancialMetrics(ticker=ticker, period=period)
        years = sorted(unified_data.keys())
        metrics.years_covered = years

        # Fill multi-year data
        revenue_series: Dict[int, float] = {}
        profit_series: Dict[int, float] = {}
        roe_series: Dict[int, float] = {}
        roa_series: Dict[int, float] = {}
        debt_equity_series: Dict[int, float] = {}
        fcf_series: Dict[int, float] = {}
        gross_margin_series: Dict[int, float] = {}
        current_ratio_series: Dict[int, float] = {}
        quick_ratio_series: Dict[int, float] = {}

        for y, payload in unified_data.items():
            fin = payload.get("financials", {})
            ratios = payload.get("ratios", {})
            lev = payload.get("leverage", {})
            if fin.get("revenue") is not None:
                revenue_series[y] = fin["revenue"]
            if fin.get("profit") is not None:
                profit_series[y] = fin["profit"]
            if fin.get("fcf") is not None:
                fcf_series[y] = fin["fcf"]
            if ratios.get("roe") is not None:
                roe_series[y] = ratios["roe"]
            if ratios.get("roa") is not None:
                roa_series[y] = ratios["roa"]
            if ratios.get("gross_margin") is not None:
                gross_margin_series[y] = ratios["gross_margin"]
            if lev.get("debt_equity") is not None:
                debt_equity_series[y] = lev["debt_equity"]
            if lev.get("current_ratio") is not None:
                current_ratio_series[y] = lev["current_ratio"]
            if lev.get("quick_ratio") is not None:
                quick_ratio_series[y] = lev["quick_ratio"]

        metrics.multi_year_revenue = revenue_series
        metrics.multi_year_profit = profit_series
        metrics.multi_year_roe = roe_series
        metrics.multi_year_roa = roa_series
        metrics.multi_year_debt_equity = debt_equity_series
        metrics.multi_year_fcf = fcf_series
        metrics.multi_year_gross_margin = gross_margin_series
        metrics.multi_year_growth = {
            "revenue_growth": compute_yoy_dict(revenue_series),
            "profit_growth": compute_yoy_dict(profit_series),
        }

        # Latest year fill
        if years:
            latest_year = years[-1]
            metrics.roe = roe_series.get(latest_year)
            metrics.roa = roa_series.get(latest_year)
            metrics.debt_equity = debt_equity_series.get(latest_year)
            metrics.current_ratio = current_ratio_series.get(latest_year)
            metrics.quick_ratio = quick_ratio_series.get(latest_year)
            metrics.gross_margin = gross_margin_series.get(latest_year)
            metrics.fcf = fcf_series.get(latest_year)
            metrics.revenue_yoy = metrics.multi_year_growth["revenue_growth"].get(f"{latest_year}_yoy")
            metrics.profit_yoy = metrics.multi_year_growth["profit_growth"].get(f"{latest_year}_yoy")

        # Trend & CAGR
        revenue_cagr = compute_cagr(revenue_series)
        profit_cagr = compute_cagr(profit_series)
        metrics.revenue_trend = trend_label(revenue_series)
        metrics.profit_trend = trend_label(profit_series)

        # Override scores if meaningful
        metrics.overall_growth_score = None
        metrics.financial_health_score = None

        # Data quality
        metrics.data_completeness, metrics.missing_fields, metrics.warnings = (
            assess_data_quality(metrics)
        )

        # Attach CAGR if computed (store in growth dict using multi_year_growth)
        if revenue_cagr is not None:
            metrics.multi_year_growth["revenue_growth"]["cagr"] = revenue_cagr * 100
        if profit_cagr is not None:
            metrics.multi_year_growth["profit_growth"]["cagr"] = profit_cagr * 100

        return metrics
