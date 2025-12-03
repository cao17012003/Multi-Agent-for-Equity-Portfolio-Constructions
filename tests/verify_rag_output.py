import sys
import os
import json
from unittest.mock import MagicMock, patch

# Add src to path
sys.path.append(os.path.abspath(os.path.join(os.path.dirname(__file__), '..')))

from src.services.fundamental_service import FundamentalService

def verify_rag_output():
    print("Verifying analyze_fundamental output...")
    
    # Mock RAG to return specific chunks so we know what to look for
    with patch('src.rag.rag_pipeline.RAGPipeline') as MockRAG:
        mock_rag = MockRAG.return_value
        mock_rag.query_multi_year.return_value = {
            "total_found": 2,
            "narrative_chunks": [
                {"text": "Rủi ro tỷ giá ảnh hưởng đến lợi nhuận.", "score": 0.8},
                {"text": "Cạnh tranh gay gắt trong mảng viễn thông.", "score": 0.75}
            ],
            "year_stats": {2024: 2}
        }
        
        service = FundamentalService()
        # Mock other dependencies
        service.get_financial_reports = MagicMock(return_value={"mock": "data"})
        service.compute_financial_metrics = MagicMock(return_value={"mock": "metrics"})
        service._rag_pipeline = mock_rag
        
        # Call the function
        result = service.analyze_ticker(ticker="FPT", question="Rủi ro là gì?")
        
        # Check for qualitative data
        qual_data = result.get("qualitative_data", {})
        narrative = qual_data.get("narrative_chunks", [])
        
        print(f"RAG Status: {result.get('rag_status')}")
        print(f"Narrative Chunks Count: {len(narrative)}")
        if narrative:
            print("First Chunk:", narrative[0]["text"])
        else:
            print("No narrative chunks found.")

if __name__ == "__main__":
    verify_rag_output()
