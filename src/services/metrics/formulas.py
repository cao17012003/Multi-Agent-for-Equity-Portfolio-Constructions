from __future__ import annotations

import logging
from typing import Dict, List, Optional

import pandas as pd

from src.services.metrics.utils import find_col_fuzzy

logger = logging.getLogger(__name__)

def parse_ratio_dataframe(
    ratio_df: pd.DataFrame,
    ticker: str,
    period: str = "quarterly"
) -> Dict[str, Optional[float]]:
    """
    Parse vnstock ratio DataFrame để extract các chỉ số.
    """
    if ratio_df is None or ratio_df.empty:
        logger.warning(f"Empty ratio DataFrame for {ticker}")
        return {}

    # Get latest period (first row usually)
    latest = ratio_df.iloc[0] if len(ratio_df) > 0 else None
    if latest is None:
        return {}

    # Use fuzzy finder with expanded keywords including Vietnamese headers
    return {
        "roe": find_col_fuzzy(latest, ["ROE (%)", "ROE", "return_on_equity", "returnOnEquity"]),
        "roa": find_col_fuzzy(latest, ["ROA (%)", "ROA", "return_on_assets", "returnOnAssets"]),
        "pe_ratio": find_col_fuzzy(latest, ["P/E", "PE", "p_e", "priceToEarning", "price_to_earning"]),
        "pb_ratio": find_col_fuzzy(latest, ["P/B", "PB", "p_b", "priceToBook", "price_to_book"]),
        "debt_equity": find_col_fuzzy(latest, ["Debt/Equity", "debt_equity", "debtToEquity", "de_ratio"]),
        "current_ratio": find_col_fuzzy(latest, ["Current Ratio", "current_ratio", "currentRatio"]),
        "quick_ratio": find_col_fuzzy(latest, ["Quick Ratio", "quick_ratio", "quickRatio"]),
        "gross_margin": find_col_fuzzy(latest, ["Gross Profit Margin (%)", "gross_margin", "grossMargin"]),
        "operating_margin": find_col_fuzzy(latest, ["EBIT Margin (%)", "operating_margin", "operatingMargin"]),
        "net_margin": find_col_fuzzy(latest, ["Net Profit Margin (%)", "net_margin", "netMargin"]),
    }

def calculate_ocf_net_income_ratio(
    cash_flow_df: pd.DataFrame,
    income_statement_df: pd.DataFrame
) -> Optional[float]:
    """
    Tính OCF/Net Income ratio - chỉ số chất lượng lợi nhuận.
    """
    if cash_flow_df is None or cash_flow_df.empty:
        return None
    if income_statement_df is None or income_statement_df.empty:
        return None

    try:
        # Get latest period
        cf_latest = cash_flow_df.iloc[0]
        is_latest = income_statement_df.iloc[0]

        # Try to find OCF (Operating Cash Flow)
        ocf = find_col_fuzzy(cf_latest, [
            "Lưu chuyển tiền thuần từ HĐKD", "Lưu chuyển tiền thuần từ hoạt động kinh doanh",
            "operating_cash_flow", "operatingCashFlow", "cash_from_operations", "ocf"
        ])

        # Try to find Net Income
        net_income = find_col_fuzzy(is_latest, [
            "Lợi nhuận sau thuế của Cổ đông công ty mẹ", "Lợi nhuận sau thuế", "Lợi nhuận thuần",
            "net_income", "netIncome", "profit_after_tax", "net_profit"
        ])

        if ocf is not None and net_income is not None and net_income != 0:
            return ocf / net_income

    except Exception as e:
        logger.warning(f"Error calculating OCF/Net Income ratio: {e}")

    return None

def calculate_fcf(cash_flow_df: pd.DataFrame) -> Optional[float]:
    """
    Tính Free Cash Flow = Operating Cash Flow - CapEx.
    """
    if cash_flow_df is None or cash_flow_df.empty:
        return None

    try:
        cf_latest = cash_flow_df.iloc[0]

        # Get OCF
        ocf = find_col_fuzzy(cf_latest, [
            "Lưu chuyển tiền thuần từ HĐKD", "Lưu chuyển tiền thuần từ hoạt động kinh doanh",
            "operating_cash_flow", "operatingCashFlow", "cash_from_operations", "ocf"
        ])

        # Get CapEx (usually negative in cash flow statement)
        capex = find_col_fuzzy(cf_latest, [
            "Tiền chi mua sắm, xây dựng TSCĐ", "Mua sắm TSCĐ",
            "capex", "capital_expenditure", "capitalExpenditure", "purchase_of_ppe"
        ])

        if ocf is not None and capex is not None:
            # CapEx is usually negative, so FCF = OCF + CapEx (or OCF - abs(CapEx))
            return ocf + capex if capex < 0 else ocf - capex

    except Exception as e:
        logger.warning(f"Error calculating FCF: {e}")

    return None

def calculate_interest_coverage(income_statement_df: pd.DataFrame) -> Optional[float]:
    """
    Tính Interest Coverage Ratio = EBIT / Interest Expense.
    """
    if income_statement_df is None or income_statement_df.empty:
        return None

    try:
        is_latest = income_statement_df.iloc[0]

        # Get EBIT
        ebit = find_col_fuzzy(is_latest, [
            "Lợi nhuận thuần từ hoạt động kinh doanh", "Lợi nhuận từ hoạt động kinh doanh",
            "ebit", "EBIT", "operating_profit", "operatingProfit"
        ])

        # Get Interest Expense
        interest = find_col_fuzzy(is_latest, [
            "Chi phí lãi vay", "Chi phí tiền lãi vay",
            "interest_expense", "interestExpense", "financial_expense", "financialExpense"
        ])

        if ebit is not None and interest is not None and interest != 0:
            return ebit / abs(interest)  # Interest is usually negative

    except Exception as e:
        logger.warning(f"Error calculating Interest Coverage: {e}")

    return None
