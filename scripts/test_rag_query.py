
import sys
import os
from pathlib import Path

# Fix encoding for Windows console
sys.stdout.reconfigure(encoding='utf-8')

# Add project root to python path
project_root = Path(__file__).parent.parent
sys.path.append(str(project_root))

from src.rag.rag_pipeline import RAGPipeline

def test_query_generation():
    print("Testing RAG Query Generation Logic...")
    
    pipeline = RAGPipeline()
    
    # Input question from the log (English)
    question = "Please check for earnings quality forensic layers for signs of accounting red flags such as AR growth faster than revenue, inventory anomalies, accrual ratio >0.08, OCF/Net Income <0.8, presence of frequent one-time gains in the last few years."
    ticker = "FPT"
    
    print(f"\nInput Question: {question}")
    print(f"Ticker: {ticker}")
    
    # Test generation
    try:
        queries = pipeline._generate_search_queries(question, ticker)
        print(f"\nGenerated Queries ({len(queries)}):")
        for i, q in enumerate(queries, 1):
            print(f"  {i}. {q.encode('utf-8', errors='replace').decode('utf-8')}") # Try to print safely
            # Or just print repr to be safe
            # print(f"  {i}. {repr(q)}")
            
        # Check language (simple heuristic)
        vietnamese_keywords = ["doanh thu", "lợi nhuận", "khoản phải thu", "hàng tồn kho", "dòng tiền"]
        is_vietnamese = any(kw in " ".join(queries).lower() for kw in vietnamese_keywords)
        
        if is_vietnamese:
            print("\nLanguage Check: PASSED (Contains Vietnamese financial terms)")
        else:
            print("\nLanguage Check: FAILED (Seems to be English or irrelevant)")
            
    except Exception as e:
        print(f"\nError: {e}")

if __name__ == "__main__":
    test_query_generation()
