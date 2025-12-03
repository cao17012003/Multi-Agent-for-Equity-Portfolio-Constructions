"""
RAG Pipeline cho Fundamental Agent - Kết nối Qdrant Vector Database.

Kiến trúc theo bài báo AlphaAgents (BlackRock):
- Dữ liệu PDF (BCTN, BCTC, Nghị quyết) đã được embedding và lưu trong Qdrant
- Pipeline này chỉ thực hiện QUERY, không build index (đã làm offline)
- Metadata filter: ticker, year, report_type

Author: Fundamental Agent R&D Team
"""

from __future__ import annotations

import logging
from dataclasses import dataclass
from typing import Dict, List, Any, Optional
import re
import json
from pathlib import Path
from datetime import datetime

from src.settings import (
    OPENAI_API_KEY,
    get_qdrant_config,
    get_fundamental_config,
)

logger = logging.getLogger(__name__)


@dataclass
class RetrievedChunk:
    """Represents a chunk retrieved from Qdrant."""
    text: str
    score: float
    metadata: Dict[str, Any]


class RAGPipeline:
    """
    RAG Pipeline kết nối Qdrant để query PDF chunks đã được embedding.

    Theo kiến trúc AlphaAgents (BlackRock):
    - Tool 2: Financial Report RAG Tool
    - Data source: PDF đã OCR (BCTN, BCTC, Nghị quyết)
    - Vector DB: Qdrant (localhost:6333)
    - Collection: rag_chunks
    - Embedding: text-embedding-3-small (1536 dims)
    """

    def __init__(self, collection_name: Optional[str] = None) -> None:
        """
        Khởi tạo RAG Pipeline với Qdrant connection.

        Args:
            collection_name: Tên collection trong Qdrant (default từ config)
        """
        # Load configs
        qdrant_cfg = get_qdrant_config()
        fundamental_cfg = get_fundamental_config()
        retriever_cfg = fundamental_cfg.get("retriever", {})
        self.default_years = fundamental_cfg.get("years", [2022, 2023, 2024, 2025])

        # Qdrant settings
        self.qdrant_url = qdrant_cfg["url"]
        self.collection_name = collection_name or qdrant_cfg["collection"]
        self.embedding_model = qdrant_cfg["embedding_model"]
        self.embedding_dims = qdrant_cfg["embedding_dims"]

        # Retriever settings (defaults)
        self.default_top_k = int(retriever_cfg.get("top_k", 5))
        self.default_min_score = float(retriever_cfg.get("min_score", 0.3))

        # Initialize clients lazily
        self._qdrant = None
        self._openai = None
        self._initialized = False

        logger.info(f"RAGPipeline created: Qdrant={self.qdrant_url}, Collection={self.collection_name}")

    def _ensure_initialized(self) -> None:
        """Lazy initialization của clients."""
        if self._initialized:
            return

        # Validate API key
        if not OPENAI_API_KEY:
            raise RuntimeError("OPENAI_API_KEY is required for embeddings.")

        try:
            from qdrant_client import QdrantClient
            from openai import OpenAI

            self._qdrant = QdrantClient(url=self.qdrant_url, check_compatibility=False)
            self._openai = OpenAI(api_key=OPENAI_API_KEY)
            self._initialized = True
            logger.info("RAGPipeline initialized successfully")
        except ImportError as e:
            raise RuntimeError(f"Missing dependency: {e}. Install: pip install qdrant-client openai")

    def _get_embedding(self, text: str) -> List[float]:
        """Tạo embedding vector cho text sử dụng OpenAI API."""
        self._ensure_initialized()
        response = self._openai.embeddings.create(
            model=self.embedding_model,
            input=text
        )
        return response.data[0].embedding

    def _build_qdrant_filter(
        self,
        ticker: str,
        year: Optional[int] = None,
        report_type: Optional[str] = None,
        filters: Optional[Dict[str, Any]] = None
    ):
        """Xây dựng Qdrant filter từ các điều kiện."""
        from qdrant_client.models import Filter, FieldCondition, MatchValue

        conditions = [
            FieldCondition(key="ticker", match=MatchValue(value=ticker.upper()))
        ]

        if year is not None:
            conditions.append(
                FieldCondition(key="year", match=MatchValue(value=year))
            )

        if report_type is not None:
            conditions.append(
                FieldCondition(key="report_type", match=MatchValue(value=report_type))
            )

        if filters:
            for key, value in filters.items():
                if key not in ["ticker", "year", "report_type"]:
                    conditions.append(
                        FieldCondition(key=key, match=MatchValue(value=value))
                    )

        return Filter(must=conditions)

    def _classify_query_type(self, question: str) -> str:
        """
        Phân loại query để điều chỉnh retrieval parameters.

        UPDATED: Mọi query tài chính đều cần NHIỀU chunks để có multi-year context.

        Args:
            question: Câu hỏi từ user

        Returns:
            "focused" (câu hỏi cụ thể 1 chỉ số) hoặc "broad" (phân tích tổng hợp)
        """
        question_lower = question.lower()

        # Broad queries: Phân tích tổng hợp nhiều năm (DEFAULT cho Fundamental Agent)
        broad_keywords = [
            "phân tích", "analysis", "toàn diện", "comprehensive", "tổng quan",
            "overview", "đánh giá", "assessment", "chiến lược", "strategy",
            "nhiều năm", "multi-year", "xu hướng", "trend", "giai đoạn",
            "kết quả kinh doanh", "chỉ tiêu tài chính", "báo cáo tài chính"
        ]

        # Focused queries: Hỏi 1 chỉ số cụ thể
        focused_keywords = [
            "bao nhiêu", "how much", "cụ thể", "exactly", "chính xác"
        ]

        # Check focused first (hiếm khi dùng cho Fundamental)
        if any(kw in question_lower for kw in focused_keywords):
            return "focused"

        # Default to broad cho mọi câu hỏi tài chính
        if any(kw in question_lower for kw in broad_keywords):
            return "broad"

        # Financial queries luôn cần nhiều context
        return "broad"

    def _get_dynamic_params(self, query_type: str) -> tuple[int, float]:
        """
        Lấy top_k và min_score động dựa trên query type.

        UPDATED cho kiến trúc 3+1 (4 năm data):
        - top_k = 15-18 để lấy đủ chunks từ 4 năm
        - min_score = 0.20-0.25 để bắt được bảng số liệu Vietnamese

        Args:
            query_type: "focused" hoặc "broad"

        Returns:
            Tuple (top_k, min_score)
        """
        if query_type == "focused":
            # Focused: Vẫn cần nhiều chunks để có context
            return (12, 0.25)
        else:
            # Broad: Lấy nhiều nhất có thể cho multi-year analysis
            return (18, 0.20)

    # ------------------------------------------------------------------ #
    # Query translation & chunk classification
    # ------------------------------------------------------------------ #

    def _is_metric_chunk(self, text: str) -> bool:
        """
        Heuristic nhận diện chunk có bảng/chỉ tiêu, lọc nhiễu.
        - Có từ khóa tài chính
        - Có nhiều số/% hoặc dấu bảng
        - Loại bỏ các chunk mục lục/cam kết/ban lãnh đạo
        """
        if not text:
            return False
        lower = text.lower()
        blacklist = ["mục lục", "ban lãnh đạo", "cam kết", "trách nhiệm", "địa chỉ", "cộng đồng", "esg"]
        if any(bad in lower for bad in blacklist):
            return False
        numeric_hits = len(re.findall(r"[\\d]+[\\.,]*", text))
        percent_hits = len(re.findall(r"\\d+\\s*%", text))
        table_separators = ("|", "…", "—", "–")
        has_table_sep = any(sep in text for sep in table_separators) or text.count("\n") >= 3
        keywords = ["doanh thu", "lợi nhuận", "lưu chuyển", "ocf", "roe", "roa", "debt", "equity", "tỷ", "vnd", "tài chính"]
        has_keyword = any(kw in lower for kw in keywords)
        return has_keyword and (numeric_hits >= 3 or percent_hits >= 2 or has_table_sep)

    def query(
        self,
        ticker: str,
        question: str,
        year: Optional[int] = None,
        report_type: Optional[str] = None,
        top_k: Optional[int] = None,
        min_score: Optional[float] = None,
        filters: Optional[Dict[str, Any]] = None,
    ) -> Dict[str, Any]:
        """
        Query Qdrant để tìm context liên quan từ PDF chunks.

        Args:
            ticker: Mã cổ phiếu (bắt buộc)
            question: Câu hỏi hoặc query text (nên viết tiếng Việt)
            year: Năm báo cáo cần tìm (optional)
            report_type: Loại báo cáo (optional)
            top_k: Số lượng chunks trả về (None = auto-detect)
            min_score: Ngưỡng score tối thiểu (None = auto-detect)
            filters: Bộ lọc metadata bổ sung

        Returns:
            Dict với contexts, total_found, error (nếu có)
        """
        self._ensure_initialized()
        ticker = ticker.upper()

        # Dynamic parameters
        query_type = self._classify_query_type(question)
        dynamic_k, dynamic_score = self._get_dynamic_params(query_type)
        k = top_k if top_k is not None else dynamic_k
        score_threshold = min_score if min_score is not None else dynamic_score

        translated_query = question  # Giữ nguyên câu hỏi gốc; prompt sẽ kiểm soát nội dung
        logger.info(
            f"Query: '{question[:80]}...' | type={query_type}, top_k={k}, min_score={score_threshold}"
        )

        try:
            # Generate embedding từ câu hỏi gốc (LLM prompt sẽ tạo câu phù hợp)
            query_embedding = self._get_embedding(translated_query)

            # Build filter
            qdrant_filter = self._build_qdrant_filter(
                ticker=ticker, year=year, report_type=report_type, filters=filters
            )

            # Search Qdrant
            results = self._qdrant.query_points(
                collection_name=self.collection_name,
                query=query_embedding,
                query_filter=qdrant_filter,
                limit=k,
                with_payload=True,
                score_threshold=score_threshold
            )

            # Format results
            contexts = []
            for hit in results.points:
                payload = hit.payload or {}
                text = payload.get("text", "")
                contexts.append({
                    "text": text,
                    "source": payload.get("source", "unknown"),
                    "page": payload.get("page", 0),
                    "score": round(hit.score, 4),
                    "metadata": {
                        "ticker": payload.get("ticker"),
                        "year": payload.get("year"),
                        "report_type": payload.get("report_type"),
                    },
                    "is_metric": self._is_metric_chunk(text),
                })

            logger.info(f"Found {len(contexts)} chunks for {ticker}")

            return {
                "question": question,
                "ticker": ticker,
                "contexts": contexts,
                "total_found": len(contexts),
            }

        except Exception as e:
            logger.error(f"Qdrant query failed: {e}")
            return {
                "question": question,
                "ticker": ticker,
                "contexts": [],
                "total_found": 0,
                "error": str(e),
            }

    def get_collection_info(self) -> Dict[str, Any]:
        """Lấy thông tin về collection trong Qdrant."""
        self._ensure_initialized()
        try:
            info = self._qdrant.get_collection(self.collection_name)
            return {
                "collection_name": self.collection_name,
                "points_count": info.points_count,
                "status": info.status.value if hasattr(info.status, 'value') else str(info.status),
            }
        except Exception as e:
            logger.error(f"Failed to get collection info: {e}")
            return {"error": str(e)}

    def list_available_reports(self, ticker: str) -> Dict[str, Any]:
        """Liệt kê các báo cáo có sẵn cho ticker trong Qdrant."""
        self._ensure_initialized()
        from qdrant_client.models import Filter, FieldCondition, MatchValue

        try:
            points, _ = self._qdrant.scroll(
                collection_name=self.collection_name,
                scroll_filter=Filter(
                    must=[FieldCondition(key="ticker", match=MatchValue(value=ticker.upper()))]
                ),
                limit=1000,
                with_payload=True,
            )

            years = set()
            report_types = set()
            sources = set()

            for point in points:
                payload = point.payload or {}
                if payload.get("year"):
                    years.add(payload["year"])
                if payload.get("report_type"):
                    report_types.add(payload["report_type"])
                if payload.get("source"):
                    sources.add(payload["source"])

            return {
                "ticker": ticker.upper(),
                "total_chunks": len(points),
                "years": sorted(list(years)),
                "report_types": sorted(list(report_types)),
                "sources": sorted(list(sources)),
            }

        except Exception as e:
            logger.error(f"Failed to list reports for {ticker}: {e}")
            return {"ticker": ticker, "error": str(e)}

    def _generate_search_queries(self, question: str, ticker: str) -> List[str]:
        """
        Sử dụng LLM để sinh ra các search queries tối ưu cho RAG.
        
        Level 3: Query Expansion / Rewriting.
        Chuyển câu hỏi đời thường thành từ khóa chuyên ngành trong BCTC/BCTN.
        """
        if not question:
            return []

        self._ensure_initialized()
        
        prompt = f"""Bạn là chuyên gia phân tích tài chính cấp cao (CFA).
Nhiệm vụ: Chuyển đổi câu hỏi của người dùng về cổ phiếu {ticker} thành 3-5 truy vấn tìm kiếm (search queries) tối ưu để tìm thông tin trong các tài liệu: Báo cáo tài chính (BCTC), Báo cáo thường niên (BCTN), Nghị quyết ĐHĐCĐ.

Yêu cầu quan trọng:
1. Ngôn ngữ: Tiếng Việt chuyên ngành tài chính/kế toán/chứng khoán.
2. Từ vựng: Phải sát với ngôn ngữ dùng trong báo cáo (VD: dùng 'Lợi nhuận sau thuế' thay vì 'lời', 'Kế hoạch đầu tư' thay vì 'chơi lớn', 'Rủi ro' thay vì 'bánh vẽ').
3. Mục tiêu: Tìm được bằng chứng (evidence) trong văn bản để trả lời câu hỏi.

Câu hỏi gốc: "{question}"

Output: Trả về danh sách 3-5 query, mỗi query trên 1 dòng.
TUYỆT ĐỐI KHÔNG dùng dấu gạch đầu dòng (-), dấu sao (*), hay đánh số (1., 2.).
Chỉ trả về text thuần túy."""

        try:
            response = self._openai.chat.completions.create(
                model="gpt-4o-mini",  # Use fast model
                messages=[
                    {"role": "system", "content": "You are a helpful financial assistant."},
                    {"role": "user", "content": prompt}
                ],
                temperature=0.3,
                max_tokens=200,
            )
            content = response.choices[0].message.content.strip()
            # Robust parsing: remove bullets, numbers, and extra whitespace
            lines = content.split('\n')
            queries = []
            for line in lines:
                # Remove leading non-alphanumeric chars (bullets, numbers, dots, spaces)
                clean_line = re.sub(r'^[\d\-\*\.\s]+', '', line).strip()
                if clean_line:
                    queries.append(clean_line)
            
            logger.info(f"Generated dynamic queries for '{question}': {queries}")
            print(f"\n🔍 [RAG] Generated Queries for '{question}':")
            for q in queries:
                print(f"   - {q}")
            return queries
        except Exception as e:
            logger.error(f"Failed to generate search queries: {e}")
            return [question]  # Fallback to original question

    def _save_rag_debug_log(self, ticker: str, data: Dict[str, Any]):
        """Lưu log chi tiết quá trình RAG vào file JSON"""
        try:
            log_dir = Path("logs/rag")
            log_dir.mkdir(parents=True, exist_ok=True)
            
            timestamp = datetime.now().strftime("%Y%m%d_%H%M%S")
            filename = log_dir / f"rag_debug_{ticker}_{timestamp}.json"
            
            # Convert non-serializable objects if any (though currently mostly dicts/lists)
            with open(filename, "w", encoding="utf-8") as f:
                json.dump(data, f, ensure_ascii=False, indent=2)
            
            print(f"📁 [RAG] Detailed log saved to: {filename}")
        except Exception as e:
            logger.error(f"Failed to save RAG debug log: {e}")

    def query_multi_year(
        self,
        ticker: str,
        question: str = None,
        years: List[int] = None,
        top_k_per_year: int = 2,  # OPTIMIZATION: Reduced from 5 to 2
        min_score: float = 0.20,
    ) -> Dict[str, Any]:
        """
        Query dữ liệu từ NHIỀU NĂM để phân tích xu hướng.
        
        OPTIMIZATIONS:
        1. Reduced top_k: Chỉ lấy 2 chunks tốt nhất mỗi query.
        2. Strong Deduplication: Loại bỏ chunk trùng lặp nội dung.
        3. Max Chunks Limit: Giới hạn tổng số chunks để tránh context overflow.
        """
        self._ensure_initialized()
        ticker = ticker.upper()

        if years is None:
            years = self.default_years

        # 1. Determine queries
        if question:
            topic_queries = self._generate_search_queries(question, ticker)
            # Add base queries but limit count
            topic_queries.extend(["kết quả kinh doanh", "kế hoạch kinh doanh"])
        else:
            topic_queries = [
                "kết quả kinh doanh doanh thu lợi nhuận",
                "kế hoạch kinh doanh và triển vọng",
                "rủi ro và thách thức",
            ]

        all_contexts = []
        seen_contents = set()  # Deduplication based on content hash
        metric_chunks = []
        narrative_chunks = []
        year_stats = {}

        # 2. Execute Queries
        for year in years:
            year_contexts = []
            for query in topic_queries:
                try:
                    results = self.query(
                        ticker=ticker,
                        question=query,
                        year=year,
                        top_k=top_k_per_year,
                        min_score=min_score,
                    )
                    
                    if results and "results" in results:
                        for item in results["results"]:
                            content = item.get("payload", {}).get("content", "")
                            
                            # DEDUPLICATION
                            content_hash = hash(content.strip())
                            if content_hash not in seen_contents:
                                seen_contents.add(content_hash)
                                year_contexts.append(item)
                                all_contexts.append(item)
                                
                                # Classify (simple heuristic)
                                if any(k in content.lower() for k in ["%", "tỷ", "triệu", "vnd"]):
                                    metric_chunks.append(item)
                                else:
                                    narrative_chunks.append(item)
                                
                except Exception as e:
                    logger.warning(f"Query failed for {year}/{query}: {e}")
                    continue
            
            year_stats[year] = len(year_contexts)

        # 3. Limit Total Chunks (Critical for Context Window)
        MAX_TOTAL_CHUNKS = 25  # Giới hạn cứng để an toàn cho GPT-4o-mini
        if len(all_contexts) > MAX_TOTAL_CHUNKS:
            # Sort by score if available
            try:
                all_contexts.sort(key=lambda x: x.get("score", 0), reverse=True)
            except:
                pass
            all_contexts = all_contexts[:MAX_TOTAL_CHUNKS]
            
            # Re-filter metric/narrative based on limited contexts
            metric_chunks = [c for c in metric_chunks if c in all_contexts]
            narrative_chunks = [c for c in narrative_chunks if c in all_contexts]

        logger.info(f"Multi-year query for {ticker}: {year_stats}, total={len(all_contexts)} (limited to {MAX_TOTAL_CHUNKS})")

        result = {
            "ticker": ticker,
            "question": question,
            "generated_queries": topic_queries if question else [],
            "years_queried": years,
            "year_stats": year_stats,
            "contexts": all_contexts,
            "metric_chunks": metric_chunks,
            "narrative_chunks": narrative_chunks,
            "total_found": len(all_contexts),
        }
        
        # Save detailed log
        self._save_rag_debug_log(ticker, result)
        
        return result
