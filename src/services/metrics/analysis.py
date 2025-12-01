from __future__ import annotations

import logging
from typing import Dict, List, Optional, Tuple

import numpy as np
import pandas as pd
from typing import Any

def compute_yoy_dict(series: Dict[int, float]) -> Dict[str, float]:
    yoy: Dict[str, float] = {}
    years = sorted(series.keys())
    for i in range(1, len(years)):
        prev, curr = years[i-1], years[i]
        prev_val, curr_val = series.get(prev), series.get(curr)
        if prev_val is None or prev_val == 0 or curr_val is None:
            continue
        yoy[f"{curr}_yoy"] = ((curr_val - prev_val) / abs(prev_val)) * 100
    return yoy

def calculate_yoy_growth(series: Dict[int, float]) -> Optional[float]:
    """Calculate most recent YoY growth."""
    if not series:
        return None
    years = sorted(series.keys(), reverse=True)
    if len(years) < 2:
        return None
    curr, prev = years[0], years[1]
    curr_val, prev_val = series[curr], series[prev]
    if prev_val == 0:
        return None
    return ((curr_val - prev_val) / abs(prev_val)) * 100

def calculate_growth_metrics(
    revenue_series: Dict[int, float],
    profit_series: Dict[int, float],
    period: str = "annual"
) -> Dict[str, Any]:
    """Tính toán các chỉ số tăng trưởng."""
    # Calculate YoY
    rev_yoy = calculate_yoy_growth(revenue_series)
    profit_yoy = calculate_yoy_growth(profit_series)
    
    # Calculate CAGR (3 years)
    rev_cagr_3y = compute_cagr(revenue_series)
    
    # Multi-year growth dicts
    multi_year_rev = compute_yoy_dict(revenue_series)
    multi_year_prof = compute_yoy_dict(profit_series)
    
    # Trend
    rev_trend = trend_label(revenue_series)
    prof_trend = trend_label(profit_series)
    
    return {
        "revenue_yoy": rev_yoy,
        "profit_yoy": profit_yoy,
        "revenue_cagr_3y": rev_cagr_3y,
        "multi_year_revenue_growth": multi_year_rev,
        "multi_year_profit_growth": multi_year_prof,
        "revenue_trend": rev_trend,
        "profit_trend": prof_trend
    }

def compute_cagr(series: Dict[int, float]) -> Optional[float]:
    years = sorted(series.keys())
    if len(years) < 2:
        return None
    first, last = years[0], years[-1]
    start, end = series.get(first), series.get(last)
    periods = len(years) - 1
    if start is None or end is None or start == 0 or periods <= 0:
        return None
    try:
        return (end / start) ** (1 / periods) - 1
    except Exception:
        return None

def trend_label(series: Dict[int, float]) -> Optional[str]:
    years = sorted(series.keys())
    if len(years) < 2:
        return None
    values = [series[y] for y in years if series.get(y) is not None]
    if len(values) < 2:
        return None
    x = np.arange(len(values))
    try:
        slope, _ = np.polyfit(x, values, 1)
        if slope > 0:
            return "Up"
        elif slope < 0:
            return "Down"
        else:
            return "Flat"
    except Exception:
        return None

def normalize_score(value: float, low: float, high: float, invert: bool = False) -> float:
    """
    Chuẩn hóa giá trị về thang 0-100. Nếu invert=True, giá trị thấp tốt hơn.
    """
    if value is None or np.isnan(value):
        return 50.0
    # clamp
    if invert:
        value = max(min(value, high), low)
        score = 100 * (high - value) / (high - low) if high != low else 50.0
    else:
        value = max(min(value, high), low)
        score = 100 * (value - low) / (high - low) if high != low else 50.0
    return float(score)

def detect_trend(
    df: pd.DataFrame,
    metric_column: str,
    periods: int = 4
) -> Optional[str]:
    """
    Phát hiện xu hướng: accelerating, stable, deteriorating.
    """
    if df is None or df.empty or len(df) < periods:
        return None

    # Find actual column name
    actual_col = None
    for col in df.columns:
        if metric_column.lower() in str(col).lower():
            actual_col = col
            break
    
    if not actual_col:
        return None

    try:
        # Get recent values (reverse order in vnstock usually: new -> old)
        # We need chronological order for polyfit
        series = df[actual_col].head(periods).iloc[::-1]
        values = pd.to_numeric(series, errors='coerce').dropna().values
        
        if len(values) < 2:
            return None

        # Calculate growth rates
        growth_rates = []
        for i in range(1, len(values)):
            if values[i-1] != 0:
                growth = ((values[i] - values[i-1]) / abs(values[i-1])) * 100
                growth_rates.append(growth)
        
        if not growth_rates:
            return None

        avg_growth = np.mean(growth_rates)
        
        if len(growth_rates) < 2:
             # Simple check if only 1 period
             if avg_growth > 10: return "accelerating"
             elif avg_growth < 0: return "deteriorating"
             else: return "stable"

        # Trend of growth rate (acceleration)
        growth_trend = np.polyfit(range(len(growth_rates)), growth_rates, 1)[0]

        # Accelerating: Growth rate is increasing
        if growth_trend > 2 and avg_growth > 5:
            return "accelerating"
        # Deteriorating: Growth rate is decreasing or negative
        elif growth_trend < -2 or avg_growth < -5:
            return "deteriorating"
        # Stable: Growth rate is relatively constant
        else:
            return "stable"

    except Exception as e:
        logger.warning(f"Error detecting trend for {metric_column}: {e}")
        return None

def detect_multi_year_trend(yearly_values: Dict[int, float]) -> Optional[str]:
    """Detect trend from multi-year data."""
    if len(yearly_values) < 3:
        return None

    sorted_years = sorted(yearly_values.keys())
    values = [yearly_values[y] for y in sorted_years]

    # Calculate consecutive growth rates
    growth_rates = []
    for i in range(1, len(values)):
        if values[i-1] != 0:
            growth = ((values[i] - values[i-1]) / abs(values[i-1])) * 100
            growth_rates.append(growth)

    if len(growth_rates) < 2:
        return None

    avg_growth = np.mean(growth_rates)
    growth_trend = growth_rates[-1] - growth_rates[0]  # First to last change

    if avg_growth > 10 and growth_trend > 0:
        return "accelerating"
    elif avg_growth > 5:
        return "stable"
    elif avg_growth < 0:
        return "deteriorating"
    else:
        return "stable"

def calculate_growth_score(metrics: FinancialMetrics) -> Optional[float]:
    """Calculate overall growth score (0-100)."""
    scores = []

    # Revenue growth scores
    for key, growth in metrics.multi_year_revenue_growth.items():
        if key.endswith("_yoy"):
            if growth >= 20:
                scores.append(100)
            elif growth >= 15:
                scores.append(80)
            elif growth >= 10:
                scores.append(60)
            elif growth >= 5:
                scores.append(40)
            elif growth >= 0:
                scores.append(20)
            else:
                scores.append(0)
        elif key == "cagr":
            # CAGR normalize to 0-100
            scores.append(normalize_score(growth, -20, 40))

    return round(np.mean(scores), 1) if scores else None

def calculate_health_score(metrics: FinancialMetrics) -> Optional[float]:
    """Calculate financial health score (0-100)."""
    scores = []
    
    # Leverage
    if metrics.debt_equity is not None:
        # D/E < 0.5 is great (100), > 2.0 is bad (0)
        scores.append(normalize_score(metrics.debt_equity, 0.5, 2.0, invert=True))
    
    if metrics.interest_coverage is not None:
        # IC > 5 is great (100), < 1 is bad (0)
        scores.append(normalize_score(metrics.interest_coverage, 1.0, 5.0))

    # Liquidity
    if metrics.current_ratio is not None:
        # CR > 2 is great (100), < 1 is bad (0)
        scores.append(normalize_score(metrics.current_ratio, 1.0, 2.0))
    
    # Profitability quality
    if metrics.ocf_net_income_ratio is not None:
        # Ratio > 1 is great (100), < 0 is bad (0)
        scores.append(normalize_score(metrics.ocf_net_income_ratio, 0.0, 1.2))

    return round(np.mean(scores), 1) if scores else None

def assess_data_quality(metrics: FinancialMetrics) -> Tuple[float, List[str], List[str]]:
    """
    Đánh giá chất lượng dữ liệu.
    Returns: (completeness_score, missing_fields, warnings)
    """
    missing = []
    warnings = []
    
    # Critical metrics for Fundamental Agent
    critical_fields = [
        "roe", "roa", "debt_equity", "current_ratio",
        "revenue_yoy", "profit_yoy"
    ]
    
    # Optional but recommended
    recommended_fields = [
        "pe_ratio", "pb_ratio", "gross_margin", "net_margin",
        "ocf_net_income_ratio", "fcf"
    ]

    # Check critical
    critical_missing = 0
    for field in critical_fields:
        val = getattr(metrics, field, None)
        if val is None:
            missing.append(field)
            critical_missing += 1
    
    # Check recommended
    rec_missing = 0
    for field in recommended_fields:
        val = getattr(metrics, field, None)
        if val is None:
            missing.append(field)
            rec_missing += 1

    # Calculate score
    total_fields = len(critical_fields) + len(recommended_fields)
    total_missing = critical_missing + rec_missing
    completeness = 1.0 - (total_missing / total_fields)

    # Generate warnings
    if critical_missing > 0:
        warnings.append(f"CRITICAL: Thiếu {critical_missing}/{len(critical_fields)} chỉ số quan trọng. Khuyến nghị: HOLD hoặc giảm confidence xuống <0.5")
    
    if rec_missing > 3:
        warnings.append(f"WARNING: Thiếu {rec_missing}/{len(recommended_fields)} chỉ số cần thiết. Khuyến nghị: Giảm confidence 10-20%")

    if metrics.ocf_net_income_ratio is None:
        warnings.append("Thiếu OCF/Net Income ratio - không thể đánh giá chất lượng lợi nhuận")
    
    if metrics.fcf is None:
        warnings.append("Thiếu FCF - không thể đánh giá khả năng tạo tiền tự do")

    if metrics.revenue_yoy is None and metrics.profit_yoy is None:
        warnings.append("Thiếu dữ liệu growth - không thể đánh giá xu hướng tăng trưởng")

    return completeness, missing, warnings
