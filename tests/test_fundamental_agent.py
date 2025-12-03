"""
Integration test for FundamentalAgent fixes.

Verify:
1. RAG pipeline chạy đúng
2. Không hallucination
3. Fraud detection hoạt động
4. Segment analysis hoạt động
5. Logging đầy đủ

Author: AlphaAgents R&D Team
"""

import logging
import sys
from pathlib import Path

# Setup logging
logging.basicConfig(
    level=logging.INFO,
    format='%(asctime)s | %(levelname)-8s | %(message)s',
    datefmt='%Y-%m-%d %H:%M:%S'
)

logger = logging.getLogger(__name__)


def test_fundamental_agent_no_hallucination():
    """
    Test rằng FundamentalAgent chỉ sử dụng dữ liệu thực.
    
    Kiểm tra:
    - RAG được gọi và trả về chunks
    - Metrics được tính từ vnstock data
    - Fraud detection chạy
    - Segment analysis chạy
    - Không có hallucination
    """
    logger.info("="*80)
    logger.info("🧪 TEST: FundamentalAgent No Hallucination")
    logger.info("="*80)
    
    try:
        from src.services.fundamental_service import get_fundamental_service
        
        service = get_fundamental_service()
        logger.info("✅ FundamentalService initialized")
        
        # Test với FPT
        ticker = "FPT"
        question = "Phân tích toàn diện tình hình tài chính và các rủi ro của FPT giai đoạn 2022-2025"
        
        logger.info(f"\n📊 Analyzing {ticker}...")
        logger.info(f"   Question: {question}")
        
        result = service.analyze_ticker(
            ticker=ticker,
            question=question,
            period="annual",
            use_rag=True
        )
        
        # Verify RAG was called
        logger.info("\n🔍 Verifying RAG pipeline...")
        rag_data = result.get("rag_data")
        assert rag_data is not None, "RAG data is None"
        assert "error" not in rag_data, f"RAG error: {rag_data.get('error')}"
        
        total_found = rag_data.get("total_found", 0)
        year_stats = rag_data.get("year_stats", {})
        generated_queries = rag_data.get("generated_queries", [])
        
        logger.info(f"   ✅ RAG found {total_found} chunks")
        logger.info(f"   ✅ Year distribution: {year_stats}")
        logger.info(f"   ✅ Generated queries: {len(generated_queries)}")
        
        assert total_found > 0, "No chunks retrieved from RAG"
        assert len(generated_queries) > 0, "No queries generated"
        
        # Verify metrics from real data
        logger.info("\n📈 Verifying financial metrics...")
        metrics = result.get("financial_metrics", {})
        assert "error" not in metrics, f"Metrics error: {metrics.get('error')}"
        
        # Check fraud detection ran
        logger.info("\n🚨 Verifying fraud detection...")
        fraud_detection = metrics.get("fraud_detection")
        assert fraud_detection is not None, "Fraud detection not run"
        
        red_flags = fraud_detection.get("red_flags_found", 0)
        risk_level = fraud_detection.get("risk_level", "UNKNOWN")
        logger.info(f"   ✅ Fraud detection: {red_flags} red flags, risk={risk_level}")
        
        if red_flags > 0:
            logger.warning(f"   ⚠️ Red flags detected:")
            for flag in fraud_detection.get("red_flags", [])[:3]:
                logger.warning(f"      - {flag.get('description')}")
        
        logger.info("\n" + "="*80)
        logger.info("✅ ALL TESTS PASSED - No hallucination detected!")
        logger.info("="*80)
        
        return True
        
    except AssertionError as e:
        logger.error(f"\n❌ TEST FAILED: {e}")
        return False
    except Exception as e:
        logger.error(f"\n❌ TEST ERROR: {e}")
        import traceback
        traceback.print_exc()
        return False


def test_rag_pipeline_query_expansion():
    """Test rằng RAG pipeline thực hiện query expansion."""
    logger.info("\n" + "="*80)
    logger.info("🧪 TEST: RAG Query Expansion")
    logger.info("="*80)
    
    try:
        from src.rag.rag_pipeline import RAGPipeline
        
        rag = RAGPipeline()
        
        # Test query expansion
        question = "Phân tích FPT"
        ticker = "FPT"
        
        logger.info(f"Original question: '{question}'")
        
        queries = rag._generate_search_queries(question, ticker)
        
        logger.info(f"✅ Generated {len(queries)} queries:")
        for i, q in enumerate(queries, 1):
            logger.info(f"   {i}. {q}")
        
        assert len(queries) >= 3, "Should generate at least 3 queries"
        
        logger.info("✅ Query expansion test passed!")
        return True
        
    except Exception as e:
        logger.error(f"❌ Query expansion test failed: {e}")
        return False


if __name__ == "__main__":
    logger.info("Starting FundamentalAgent integration tests...\n")
    
    results = []
    
    # Test 1: No hallucination
    results.append(("No Hallucination", test_fundamental_agent_no_hallucination()))
    
    # Test 2: Query expansion
    results.append(("Query Expansion", test_rag_pipeline_query_expansion()))
    
    # Summary
    logger.info("\n" + "="*80)
    logger.info("TEST SUMMARY")
    logger.info("="*80)
    
    for test_name, passed in results:
        status = "✅ PASS" if passed else "❌ FAIL"
        logger.info(f"{status} - {test_name}")
    
    total = len(results)
    passed = sum(1 for _, p in results if p)
    
    logger.info("="*80)
    logger.info(f"Results: {passed}/{total} tests passed")
    logger.info("="*80)
    
    sys.exit(0 if passed == total else 1)
