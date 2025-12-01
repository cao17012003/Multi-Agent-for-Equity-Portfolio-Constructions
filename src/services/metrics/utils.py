from __future__ import annotations

from typing import Dict, List, Optional, Tuple, Union

import pandas as pd

def detect_year_column(df: pd.DataFrame) -> Optional[str]:
    """Tìm cột năm phổ biến."""
    # 1. Exact match candidates (strings)
    candidates = ["Năm", "nam", "year", "Year", "time", "Time", "Thời gian"]
    for cand in candidates:
        if cand in df.columns:
            return cand
            
    # 2. Fuzzy match for stringified tuples (e.g. "('Meta', 'Năm')")
    for col in df.columns:
        col_str = str(col)
        # Check if it looks like a tuple containing year keywords
        lower_col = col_str.lower()
        if "meta" in lower_col and any(k in lower_col for k in ["year", "năm", "time"]):
             return col
        # Or just any column containing "year" or "năm" if it's likely the year column
        # Be careful not to match "Yearly Growth" etc.
        if lower_col in ["year", "năm", "time"]:
            return col
            
    return None

def series_from_df(df: pd.DataFrame, value_candidates: List[str]) -> Dict[int, float]:
    """Extract series {year: value} theo cột năm và cột giá trị ứng viên."""
    if df is None or df.empty:
        return {}
    year_col = detect_year_column(df)
    if not year_col:
        return {}
        
    actual_col = None
    
    # 1. Try exact match first for all candidates
    for cand in value_candidates:
        if cand in df.columns:
            actual_col = cand
            break
            
    # 2. If not found, try fuzzy match
    if not actual_col:
        for cand in value_candidates:
            # Check if candidate is contained in any column name
            # We iterate columns to find the first one that contains the candidate
            for col in df.columns:
                if cand in str(col):
                    actual_col = col
                    break
            if actual_col:
                break
                
    if not actual_col:
        return {}

    series: Dict[int, float] = {}
    try:
        # Use .copy() to avoid SettingWithCopyWarning if subset is a view
        subset = df[[year_col, actual_col]].dropna().copy()
        for _, row in subset.iterrows():
            try:
                # Handle year parsing (remove decimals if any)
                year_val = int(float(row[year_col]))
                value = float(row[actual_col])
                series[year_val] = value
            except Exception:
                continue
    except Exception:
        return {}
        
    return series

def find_col_fuzzy(df_row: pd.Series, keywords: List[str]) -> Optional[float]:
    """
    Tìm giá trị trong row với column name khớp fuzzy (cho trường hợp MultiIndex stringified).
    
    Args:
        df_row: Row của DataFrame (Series)
        keywords: List các từ khóa để tìm (VD: ["ROE", "ROE (%)"])
        
    Returns:
        Giá trị float hoặc None
    """
    # 1. Try exact match first
    for name in keywords:
        if name in df_row.index:
            val = df_row[name]
            if pd.notna(val):
                try:
                    return float(val)
                except (ValueError, TypeError):
                    pass

    # 2. Try fuzzy match (contains)
    # vnstock columns might be "('Group', 'Metric')" stringified
    for col_name in df_row.index:
        col_str = str(col_name)
        for kw in keywords:
            # Check if keyword is in the column string
            # We check if it's likely the metric part (often after a comma or just contained)
            if kw in col_str:
                val = df_row[col_name]
                if pd.notna(val):
                    try:
                        return float(val)
                    except (ValueError, TypeError):
                        continue
    return None
