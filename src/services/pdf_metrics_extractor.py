"""
PDF Metrics Extractor - Extract financial metrics from RAG text chunks.

Module này thực hiện:
1. Parse text từ PDF chunks để extract số liệu tài chính
2. Nhận diện các pattern số liệu tiếng Việt (tỷ đồng, %, etc.)
3. Map các metrics về format chuẩn để merge với vnstock data

Author: AlphaAgents R&D Team
"""

from __future__ import annotations

import re
import logging
from dataclasses import dataclass, field
from typing import Any, Dict, List, Optional, Tuple

logger = logging.getLogger(__name__)


@dataclass
class ExtractedMetrics:
    """Container cho các metrics đã extract từ PDF."""
    ticker: str
    source: str = "pdf_rag"
    warnings: List[str] = field(default_factory=list)
    
    # Core metrics
    revenue: Optional[float] = None  # Doanh thu (tỷ đồng)
    profit_before_tax: Optional[float] = None  # LNTT
    profit_after_tax: Optional[float] = None  # LNST
    total_assets: Optional[float] = None  # Tổng tài sản
    equity: Optional[float] = None  # Vốn chủ sở hữu
    
    # Ratios
    roe: Optional[float] = None  # %
    roa: Optional[float] = None  # %
    ros: Optional[float] = None  # %
    eps: Optional[float] = None  # VNĐ
    
    # Leverage
    debt_equity: Optional[float] = None
    current_ratio: Optional[float] = None
    quick_ratio: Optional[float] = None
    
    # Growth
    revenue_growth: Optional[float] = None  # %
    profit_growth: Optional[float] = None  # %
    
    # Metadata
    year: Optional[int] = None
    extracted_from: List[str] = field(default_factory=list)
    confidence: float = 0.0
    
    def to_dict(self) -> Dict[str, Any]:
        return {
            "ticker": self.ticker,
            "source": self.source,
            "year": self.year,
            "financials": {
                "revenue": self.revenue,
                "profit_before_tax": self.profit_before_tax,
                "profit_after_tax": self.profit_after_tax,
                "total_assets": self.total_assets,
                "equity": self.equity,
            },
            "ratios": {
                "roe": self.roe,
                "roa": self.roa,
                "ros": self.ros,
                "eps": self.eps,
            },
            "leverage": {
                "debt_equity": self.debt_equity,
                "current_ratio": self.current_ratio,
                "quick_ratio": self.quick_ratio,
            },
            "growth": {
                "revenue_growth": self.revenue_growth,
                "profit_growth": self.profit_growth,
            },
            "metadata": {
                "extracted_from": self.extracted_from,
                "confidence": self.confidence,
                "warnings": self.warnings,
            }
        }


class PDFMetricsExtractor:
    """
    Extract financial metrics từ PDF text chunks.
    
    Workflow:
    1. Nhận list contexts từ RAG
    2. Scan từng context để tìm patterns số liệu
    3. Parse và normalize về format chuẩn
    4. Return ExtractedMetrics object
    """
    
    # Patterns cho số liệu tài chính (Vietnamese)
    # Format: (pattern_name, regex, unit_multiplier, field_name)
    METRIC_PATTERNS = [
        # Doanh thu
        ("revenue", r"[Dd]oanh\s*thu[^\d]*?([\d.,]+)\s*(?:tỷ|nghìn tỷ)", 1.0, "revenue"),
        ("revenue_table", r"Doanh\s*thu\s*\n?\s*([\d.,]+)", 1.0, "revenue"),
        
        # Lợi nhuận
        ("lntt", r"(?:LNTT|[Ll]ợi\s*nhuận\s*trước\s*thuế)[^\d]*?([\d.,]+)", 1.0, "profit_before_tax"),
        ("lnst", r"(?:LNST|[Ll]ợi\s*nhuận\s*sau\s*thuế)[^\d]*?([\d.,]+)", 1.0, "profit_after_tax"),
        
        # Tổng tài sản
        ("total_assets", r"[Tt]ổng\s*tài\s*sản[^\d]*?([\d.,]+)", 1.0, "total_assets"),
        
        # ROE, ROA
        ("roe", r"(?:ROE|[Tt]ỷ\s*suất.*?(?:VCSH|vốn\s*chủ))[^\d]*?([\d.,]+)\s*%?", 1.0, "roe"),
        ("roa", r"(?:ROA|[Tt]ỷ\s*suất.*?tài\s*sản)[^\d]*?([\d.,]+)\s*%?", 1.0, "roa"),
        
        # EPS
        ("eps", r"(?:EPS|[Ll]ãi.*?cổ\s*phiếu)[^\d]*?([\d.,]+)", 1.0, "eps"),
        
        # Hệ số thanh toán
        ("current_ratio", r"[Hh]ệ\s*số\s*thanh\s*toán\s*(?:ngắn\s*hạn|hiện\s*hành)[^\d]*?([\d.,]+)", 1.0, "current_ratio"),
        ("quick_ratio", r"[Hh]ệ\s*số\s*thanh\s*toán\s*nhanh[^\d]*?([\d.,]+)", 1.0, "quick_ratio"),
        
        # Growth
        ("revenue_growth", r"[Dd]oanh\s*thu.*?tăng[^\d]*?([\d.,]+)\s*%", 1.0, "revenue_growth"),
        ("profit_growth", r"[Ll]ợi\s*nhuận.*?tăng[^\d]*?([\d.,]+)\s*%", 1.0, "profit_growth"),
    ]
    
    # Pattern cho bảng số liệu dạng: Chỉ tiêu | 2023 | 2024 | Tăng/Giảm
    # Group 1 = 2023, Group 2 = 2024 (latest)
    TABLE_PATTERNS = [
        (r"Doanh\s*thu\s*[\|\t\s]+([\d.,]+)\s*[\|\t\s]+([\d.,]+)", "revenue", 2),
        (r"LNTT\s*[\|\t\s]+([\d.,]+)\s*[\|\t\s]+([\d.,]+)", "profit_before_tax", 2),
        (r"LNST\s*[\|\t\s]+([\d.,]+)\s*[\|\t\s]+([\d.,]+)", "profit_after_tax", 2),
        (r"Tổng\s*tài\s*sản\s*[\|\t\s]+([\d.,]+)\s*[\|\t\s]+([\d.,]+)", "total_assets", 2),
        (r"Lãi\s*cơ\s*bản.*?cổ\s*phiếu\s*[\|\(\*\)\s]*([\d.,]+)\s*[\|\t\s]+([\d.,]+)", "eps", 2),
    ]

    def __init__(self):
        self.logger = logger

    def _is_noise_context(self, text: str) -> bool:
        """Loại bỏ context chứa từ khóa không phải số liệu."""
        if not text:
            return True
        lower = text.lower()
        noise_keywords = ["mục lục", "thuyết minh", "cam kết", "địa chỉ", "ban lãnh đạo", "trách nhiệm", "pháp luật", "esg", "thông điệp"]
        return any(k in lower for k in noise_keywords)

    def _range_check(self, field_name: str, value: Optional[float]) -> bool:
        """Sanity check cho các chỉ tiêu quan trọng."""
        if value is None:
            return False
        if field_name in {"roe", "roa", "gross_margin", "profit_margin", "net_margin"}:
            return -100 <= value <= 100
        if field_name in {"pe", "pb"}:
            return 0 < value < 200
        return True

    def _normalize_revenue(self, value: Optional[float]) -> Optional[float]:
        """
        Nếu doanh thu quá nhỏ (<100) so với kỳ vọng tỷ đồng → khả năng nhầm đơn vị/không phải số liệu.
        Với phạm vi hiện tại, bỏ qua nếu <100 để tránh outlier PDF bán niên/nhầm year.
        """
        if value is None:
            return None
        if value < 100:
            return None
        return value

    def _is_metric_text(self, text: str) -> bool:
        """Heuristic để bỏ qua narrative không có bảng/chỉ tiêu."""
        if not text:
            return False
        numeric_hits = len(re.findall(r"[\\d]+[\\.,]*", text))
        percent_hits = len(re.findall(r"\\d+\\s*%", text))
        table_markers = any(marker in text for marker in ["|", "…", "—", "–"])
        return numeric_hits >= 3 or percent_hits >= 2 or table_markers

    def _parse_number(self, text: str) -> Optional[float]:
        """Parse số từ text, xử lý format Việt Nam (dấu chấm ngăn cách hàng nghìn)."""
        if not text:
            return None
        try:
            # Remove spaces
            text = text.strip()
            # Handle Vietnamese format: 62.849 = 62849, 7.231,78 = 7231.78
            if ',' in text and '.' in text:
                # Format: 7.231,78 (dot for thousands, comma for decimal)
                text = text.replace('.', '').replace(',', '.')
            elif ',' in text:
                # Format: 7231,78
                text = text.replace(',', '.')
            elif text.count('.') > 1:
                # Format: 62.849.000 (multiple dots = thousands separator)
                text = text.replace('.', '')
            # Now parse
            return float(text)
        except (ValueError, TypeError):
            return None

    def _extract_year(self, contexts: List[Dict]) -> Optional[int]:
        """Extract year từ metadata hoặc text."""
        for ctx in contexts:
            # Try metadata first
            meta = ctx.get("metadata", {})
            if meta.get("year"):
                return int(meta["year"])
            # Try text
            text = ctx.get("text", "")
            year_match = re.search(r"20[12][0-9]", text)
            if year_match:
                return int(year_match.group())
        return None

    def extract_from_contexts(
        self,
        ticker: str,
        contexts: List[Dict[str, Any]]
    ) -> ExtractedMetrics:
        """
        Extract metrics từ list RAG contexts.

        Args:
            ticker: Mã cổ phiếu
            contexts: List contexts từ RAG query

        Returns:
            ExtractedMetrics với các giá trị đã extract
        """
        metrics = ExtractedMetrics(ticker=ticker)
        metrics.year = self._extract_year(contexts)

        extracted_count = 0

        for ctx in contexts:
            text = ctx.get("text", "")
            if self._is_noise_context(text) or not self._is_metric_text(text):
                continue
            source = ctx.get("source", "unknown")

            # Try each pattern
            for pattern_name, pattern, multiplier, field_name in self.METRIC_PATTERNS:
                if getattr(metrics, field_name) is not None:
                    continue  # Already extracted

                match = re.search(pattern, text, re.IGNORECASE)
                if match:
                    value = self._parse_number(match.group(1))
                    if field_name in {"roe", "roa", "ros"} and not self._range_check(field_name, value):
                        metrics.warnings.append(f"suspect_{field_name}:{value}")
                        continue
                    if field_name == "revenue":
                        value = self._normalize_revenue(value)
                        if value is None:
                            metrics.warnings.append("suspect_revenue_small")
                            continue
                    if value is not None and self._range_check(field_name, value):
                        setattr(metrics, field_name, value * multiplier)
                        metrics.extracted_from.append(f"{field_name}:{source}")
                        extracted_count += 1
                        self.logger.debug(f"Extracted {field_name}={value} from {source}")

            # Try table patterns (get latest year value)
            for pattern, field_name, group_idx in self.TABLE_PATTERNS:
                if getattr(metrics, field_name) is not None:
                    continue

                match = re.search(pattern, text, re.IGNORECASE)
                if match and len(match.groups()) >= group_idx:
                    # Get value from specified group (usually 2 for 2024)
                    value = self._parse_number(match.group(group_idx))
                    if field_name in {"roe", "roa", "ros"} and not self._range_check(field_name, value):
                        metrics.warnings.append(f"suspect_{field_name}:{value}")
                        continue
                    if field_name == "revenue":
                        value = self._normalize_revenue(value)
                        if value is None:
                            metrics.warnings.append("suspect_revenue_small")
                            continue
                    if value is not None and self._range_check(field_name, value):
                        setattr(metrics, field_name, value)
                        metrics.extracted_from.append(f"{field_name}:{source}")
                        extracted_count += 1

        # Calculate confidence based on extraction success
        total_fields = 10  # Core fields we want
        metrics.confidence = min(1.0, extracted_count / total_fields)

        self.logger.info(
            f"Extracted {extracted_count} metrics for {ticker} "
            f"(confidence={metrics.confidence:.2f})"
        )

        return metrics

    def merge_with_vnstock(
        self,
        pdf_metrics: ExtractedMetrics,
        vnstock_metrics: Dict[str, Any]
    ) -> Dict[str, Any]:
        """
        Merge PDF metrics với vnstock metrics.
        vnstock có ưu tiên cao hơn (real-time), PDF là fallback.

        Args:
            pdf_metrics: Metrics từ PDF
            vnstock_metrics: Metrics từ vnstock API

        Returns:
            Merged metrics dict
        """
        result = vnstock_metrics.copy() if vnstock_metrics else {}
        pdf_dict = pdf_metrics.to_dict()

        # Merge logic: vnstock > pdf (vnstock is more reliable for ratios)
        # But PDF has absolute numbers that vnstock may not have

        def merge_section(section_name: str):
            if section_name not in result:
                result[section_name] = {}

            pdf_section = pdf_dict.get(section_name, {})
            for key, value in pdf_section.items():
                if value is not None:
                    # Only use PDF value if vnstock doesn't have it
                    if result[section_name].get(key) is None:
                        result[section_name][key] = value
                        result[section_name][f"{key}_source"] = "pdf"

        merge_section("financials")
        merge_section("ratios")
        merge_section("leverage")
        merge_section("growth")

        # Add PDF metadata
        result["pdf_extraction"] = {
            "extracted_from": pdf_metrics.extracted_from,
            "confidence": pdf_metrics.confidence,
            "year": pdf_metrics.year,
        }

        return result
