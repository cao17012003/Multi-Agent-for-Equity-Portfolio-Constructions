"""
Ứng dụng chính cho hệ thống multi-agent phân tích đầu tư.

AutoGen 0.4+ Implementation - AlphaAgents Architecture.

Author: AlphaAgents R&D Team
"""

from __future__ import annotations

import argparse
import asyncio
import json
import logging
import sys
from datetime import datetime
from pathlib import Path
from typing import Any, Dict, List, Optional

# Fix encoding for Windows console
sys.stdout.reconfigure(encoding='utf-8')

# Thêm src vào path
sys.path.append(str(Path(__file__).parent))

from settings import validate_config, WATCHLIST, RISK_CONFIG
from agents.debate import create_debate_system
from agents.tools import (
    validate_ticker,
    apply_compliance_constraints,
    create_summary_report,
    format_currency,
    format_percentage,
    compute_price_stats
)
from schemas import ConsensusResult, PortfolioAllocation

# Setup logging
logging.basicConfig(
    level=logging.INFO,
    format='%(asctime)s - %(name)s - %(levelname)s - %(message)s'
)
logger = logging.getLogger(__name__)

class InvestmentAnalyzer:
    """Lớp chính để phân tích đầu tư"""
    
    def __init__(self):
        self.debate_system = create_debate_system()
    
    def analyze_single_ticker(self, ticker: str, risk_profile: str = "risk_neutral", question: str = None) -> Optional[ConsensusResult]:
        """Phân tích một mã chứng khoán"""
        # Validate ticker
        if not validate_ticker(ticker):
            print(f"❌ Mã chứng khoán không hợp lệ: {ticker}")
            return None
        
        # Chạy phân tích
        try:
            result = self.debate_system.run_analysis(ticker, question=question)
            
            # Áp dụng compliance constraints
            adjusted_weight, violations = apply_compliance_constraints(
                ticker, 
                result.final_recommendation.target_weight
            )
            
            # Cập nhật trọng số
            result.final_recommendation.target_weight = adjusted_weight
            
            # Thêm thông tin violations
            if violations:
                result.final_recommendation.reasoning += f" | Ràng buộc: {', '.join(violations)}"
            
            return result
            
        except Exception as e:
            print(f"❌ Lỗi phân tích {ticker}: {e}")
            return None
    
    def analyze_portfolio(self, tickers: List[str], risk_profile: str = "risk_neutral") -> List[ConsensusResult]:
        """Phân tích danh mục"""
        results = []
        
        for ticker in tickers:
            result = self.analyze_single_ticker(ticker, risk_profile)
            if result:
                results.append(result)
        
        return results
    
    def create_portfolio_allocation(self, results: List[ConsensusResult]) -> List[PortfolioAllocation]:
        """Tạo phân bổ danh mục"""
        allocations = []
        
        for result in results:
            ticker = result.ticker
            recommendation = result.final_recommendation
            
            # Tính toán số lượng cần giao dịch (giả sử danh mục 1 tỷ VND)
            portfolio_value = 1e9  # 1 tỷ VND
            target_value = portfolio_value * recommendation.target_weight

            # Lấy giá hiện tại từ dữ liệu thực
            price_stats, _ = compute_price_stats(ticker)
            current_price = price_stats.current_price if price_stats else 0.0

            # Làm tròn theo lot size VN
            lot_size = int(RISK_CONFIG.get("lot_size", 100))
            target_quantity = int(target_value / current_price) if current_price > 0 else 0
            if lot_size > 1 and target_quantity > 0:
                target_quantity = (target_quantity // lot_size) * lot_size
            
            allocation = PortfolioAllocation(
                ticker=ticker,
                target_weight=recommendation.target_weight,
                current_weight=0.0,  # TODO: đọc từ snapshot danh mục nếu có
                action=recommendation.action,
                quantity=target_quantity,
                estimated_cost=float(target_quantity * current_price),
                risk_metrics={
                    "confidence": recommendation.confidence,
                    "risk_level": recommendation.risk_level
                }
            )
            
            allocations.append(allocation)
        
        return allocations
    
    def print_analysis_report(self, result: ConsensusResult):
        """In báo cáo phân tích"""
        print("\n" + "="*60)
        print(f"📊 BÁO CÁO PHÂN TÍCH: {result.ticker}")
        print("="*60)
        
        # Thông tin chung
        print(f"🕐 Thời gian: {result.timestamp}")
        print(f"🎯 Khuyến nghị: {result.final_recommendation.action}")
        print(f"📈 Trọng số: {format_percentage(result.final_recommendation.target_weight)}")
        print(f"🎲 Độ tin cậy: {format_percentage(result.final_recommendation.confidence)}")
        print(f"⚠️  Mức rủi ro: {result.final_recommendation.risk_level}")
        print(f"💭 Lý do: {result.final_recommendation.reasoning}")
        
        # Đóng góp của các agent
        print(f"\n🤖 ĐÓNG GÓP CÁC AGENT:")
        for contribution in result.agent_contributions:
            print(f"  • {contribution.agent_name}: {contribution.recommendation.action} "
                  f"(confidence: {format_percentage(contribution.recommendation.confidence)})")
        
        # Tóm tắt debate
        print(f"\n💬 TÓM TẮT TRANH LUẬN:")
        print(f"  {result.debate_summary}")
        
        # Điểm đồng thuận
        print(f"\n🤝 ĐIỂM ĐỒNG THUẬN: {format_percentage(result.confidence_score)}")
    
    def print_portfolio_report(self, results: List[ConsensusResult]):
        """In báo cáo danh mục"""
        print("\n" + "="*80)
        print("📊 BÁO CÁO DANH MỤC")
        print("="*80)
        
        # Tổng hợp
        total_weight = sum(r.final_recommendation.target_weight for r in results)
        buy_count = sum(1 for r in results if r.final_recommendation.action == "BUY")
        hold_count = sum(1 for r in results if r.final_recommendation.action == "HOLD")
        sell_count = sum(1 for r in results if r.final_recommendation.action == "SELL")
        
        print(f"📈 Tổng trọng số: {format_percentage(total_weight)}")
        print(f"🟢 BUY: {buy_count} | 🟡 HOLD: {hold_count} | 🔴 SELL: {sell_count}")
        
        # Chi tiết từng mã
        print(f"\n📋 CHI TIẾT TỪNG MÃ:")
        print("-" * 80)
        print(f"{'Mã':<6} {'Action':<6} {'Trọng số':<10} {'Confidence':<12} {'Risk':<8}")
        print("-" * 80)
        
        for result in results:
            rec = result.final_recommendation
            print(f"{result.ticker:<6} {rec.action:<6} {format_percentage(rec.target_weight):<10} "
                  f"{format_percentage(rec.confidence):<12} {rec.risk_level:<8}")
        
        # Top recommendations
        print(f"\n🏆 TOP KHUYẾN NGHỊ:")
        sorted_results = sorted(results, key=lambda x: x.final_recommendation.confidence, reverse=True)
        
        for i, result in enumerate(sorted_results[:5], 1):
            rec = result.final_recommendation
            print(f"  {i}. {result.ticker}: {rec.action} "
                  f"(confidence: {format_percentage(rec.confidence)})")

def main():
    """Hàm main"""
    parser = argparse.ArgumentParser(description="Hệ thống phân tích đầu tư multi-agent")
    parser.add_argument("--ticker", type=str, help="Mã chứng khoán cần phân tích")
    parser.add_argument("--tickers", type=str, help="Danh sách mã chứng khoán (comma-separated)")
    parser.add_argument("--risk-profile", type=str, default="risk_neutral", 
                       choices=["risk_neutral", "risk_averse", "risk_seeking"],
                       help="Hồ sơ rủi ro")
    parser.add_argument("--output", type=str, help="File output JSON")
    parser.add_argument("--watchlist", action="store_true", help="Phân tích toàn bộ watchlist")
    parser.add_argument("--question", type=str, help="Câu hỏi cụ thể của người dùng")
    
    args = parser.parse_args()
    
    # Validate config
    if not validate_config():
        sys.exit(1)
    
    # Tạo analyzer
    analyzer = InvestmentAnalyzer()
    
    # Xác định tickers cần phân tích
    tickers = []
    
    if args.ticker:
        tickers = [args.ticker]
    elif args.tickers:
        tickers = [t.strip() for t in args.tickers.split(",")]
    elif args.watchlist:
        tickers = WATCHLIST
    else:
        print("❌ Cần chỉ định --ticker, --tickers, hoặc --watchlist")
        sys.exit(1)
    
    # Chạy phân tích
    if len(tickers) == 1:
        # Phân tích đơn lẻ
        result = analyzer.analyze_single_ticker(tickers[0], args.risk_profile, question=args.question)
        if result:
            analyzer.print_analysis_report(result)
            
            # Lưu output nếu có
            if args.output:
                with open(args.output, 'w', encoding='utf-8') as f:
                    json.dump(result.dict(), f, ensure_ascii=False, indent=2)
                print(f"\n💾 Đã lưu kết quả vào: {args.output}")
        else:
            print("❌ Không thể phân tích mã chứng khoán")
            sys.exit(1)
    
    else:
        # Phân tích danh mục
        results = analyzer.analyze_portfolio(tickers, args.risk_profile)
        if results:
            analyzer.print_portfolio_report(results)
            
            # Lưu output nếu có
            if args.output:
                output_data = {
                    "timestamp": datetime.now().isoformat(),
                    "risk_profile": args.risk_profile,
                    "results": [r.dict() for r in results]
                }
                with open(args.output, 'w', encoding='utf-8') as f:
                    json.dump(output_data, f, ensure_ascii=False, indent=2)
                print(f"\n💾 Đã lưu kết quả vào: {args.output}")
        else:
            print("❌ Không thể phân tích danh mục")
            sys.exit(1)

if __name__ == "__main__":
    main()
