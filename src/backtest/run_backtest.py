"""
Module backtest cho hệ thống
"""

import pandas as pd
import numpy as np
import argparse
import json
from datetime import datetime, timedelta
from typing import List, Dict, Any, Optional, Tuple
from pathlib import Path
import sys

# Thêm src vào path
sys.path.append(str(Path(__file__).parent.parent))

from settings import WATCHLIST, BACKTEST_CONFIG, RISK_CONFIG, get_risk_free_rate
from agents.debate import create_debate_system
from agents.tools import load_price_data, compute_price_stats
from schemas import BacktestResult

class BacktestEngine:
    """Engine chạy backtest"""
    
    def __init__(self):
        self.debate_system = create_debate_system()
    
    def load_price_data_range(self, tickers: List[str], start_date: str, end_date: str) -> Dict[str, pd.DataFrame]:
        """Tải dữ liệu giá cho khoảng thời gian"""
        price_data = {}
        
        for ticker in tickers:
            df = load_price_data(ticker)
            if df is not None:
                # Lọc theo khoảng thời gian
                mask = (df.index >= start_date) & (df.index <= end_date)
                filtered_df = df[mask]
                
                if not filtered_df.empty:
                    price_data[ticker] = filtered_df
        
        return price_data
    
    def calculate_portfolio_weights(self, tickers: List[str], date: str) -> Dict[str, float]:
        """Tính toán trọng số danh mục tại một ngày"""
        weights = {}
        
        for ticker in tickers:
            try:
                # Chạy phân tích cho ticker (giả lập)
                # Trong thực tế, cần lưu trữ kết quả phân tích theo thời gian
                result = self.debate_system.run_analysis(ticker)
                
                if result and result.final_recommendation.action == "BUY":
                    # Trọng số dựa trên confidence
                    base_weight = result.final_recommendation.target_weight
                    confidence = result.final_recommendation.confidence
                    weights[ticker] = base_weight * confidence
                else:
                    weights[ticker] = 0.0
                    
            except Exception as e:
                print(f"Error analyzing {ticker} on {date}: {e}")
                weights[ticker] = 0.0
        
        # Normalize weights
        total_weight = sum(weights.values())
        if total_weight > 0:
            weights = {k: v/total_weight for k, v in weights.items()}
        
        return weights
    
    def rebalance_portfolio(self, weights: Dict[str, float], prices: Dict[str, float], 
                          current_shares: Dict[str, int], cash: float) -> Tuple[Dict[str, int], float, float]:
        """Rebalance danh mục theo số lượng cổ phiếu, áp lot size và phí VN.

        - Danh mục lưu theo số lượng cổ phiếu (shares)
        - NAV = sum(shares * price) + cash
        - Target shares = floor((target_value / price) / lot_size) * lot_size
        - Phí = |trade_shares| * price * transaction_cost
        """
        lot_size = int(RISK_CONFIG.get('lot_size', 100))
        fee = float(BACKTEST_CONFIG.get('transaction_cost', 0.001))
        threshold = float(BACKTEST_CONFIG.get('turnover_threshold', 0.02))

        # Tính tổng giá trị hiện tại
        total_value = sum((current_shares.get(t, 0) * prices.get(t, 0.0)) for t in weights) + cash
        target_values = {ticker: total_value * weight for ticker, weight in weights.items()}

        transaction_cost = 0.0
        new_shares = dict(current_shares)
        new_cash = cash

        for ticker, target_value in target_values.items():
            price = prices.get(ticker, 0.0)
            if price <= 0:
                continue

            # Bỏ qua nếu lệch trọng số nhỏ hơn ngưỡng
            current_value = current_shares.get(ticker, 0) * price
            current_weight = (current_value / total_value) if total_value > 0 else 0.0
            target_weight = weights.get(ticker, 0.0)
            if abs(target_weight - current_weight) < threshold:
                continue

            # Tính target shares theo lot
            raw_shares = target_value / price
            target_shares = int(raw_shares // lot_size * lot_size) if lot_size > 1 else int(raw_shares)

            current_qty = int(new_shares.get(ticker, 0))
            trade_shares = target_shares - current_qty
            if trade_shares == 0:
                continue

            trade_value = abs(trade_shares) * price
            trade_fee = trade_value * fee

            # Kiểm tra đủ tiền khi mua
            cash_impact = trade_shares * price + trade_fee if trade_shares > 0 else trade_shares * price - trade_fee
            if trade_shares > 0 and new_cash < cash_impact:
                # Thu nhỏ lệnh mua theo tiền còn lại
                affordable_shares = int(max(0, (new_cash - trade_fee) // price))
                if lot_size > 1:
                    affordable_shares = (affordable_shares // lot_size) * lot_size
                trade_shares = max(0, affordable_shares)
                cash_impact = trade_shares * price + (trade_shares * price * fee)

            # Cập nhật danh mục và tiền mặt
            new_shares[ticker] = current_qty + trade_shares
            transaction_cost += abs(trade_shares) * price * fee
            new_cash -= trade_shares * price
            new_cash -= abs(trade_shares) * price * fee

        return new_shares, new_cash, float(transaction_cost)
    
    def run_backtest(self, tickers: List[str], start_date: str, end_date: str, 
                    rebalance_freq: str = "W") -> BacktestResult:
        """Chạy backtest"""
        print(f"🚀 Bắt đầu backtest từ {start_date} đến {end_date}")
        print(f"📊 Mã chứng khoán: {', '.join(tickers)}")
        print(f"🔄 Tần suất rebalance: {rebalance_freq}")
        
        # Tải dữ liệu giá
        price_data = self.load_price_data_range(tickers, start_date, end_date)
        
        if not price_data:
            raise ValueError("Không có dữ liệu giá để backtest")
        
        # Tạo danh sách ngày rebalance
        start_dt = pd.to_datetime(start_date)
        end_dt = pd.to_datetime(end_date)
        
        if rebalance_freq == "W":
            rebalance_dates = pd.date_range(start_dt, end_dt, freq='W-FRI')
        elif rebalance_freq == "M":
            rebalance_dates = pd.date_range(start_dt, end_dt, freq='M')
        else:
            rebalance_dates = pd.date_range(start_dt, end_dt, freq='D')
        
        # Khởi tạo danh mục
        initial_cash = 1_000_000_000  # 1 tỷ VND
        # Lưu danh mục theo số lượng cổ phiếu
        portfolio = {ticker: 0 for ticker in tickers}
        cash = initial_cash
        
        # Lưu trữ kết quả
        portfolio_values = [initial_cash]
        dates = [start_date]
        transaction_costs = []
        
        # Chạy backtest
        for i, rebalance_date in enumerate(rebalance_dates):
            date_str = rebalance_date.strftime('%Y-%m-%d')
            print(f"📅 Rebalance ngày {date_str}")
            
            # Lấy giá tại ngày rebalance
            prices = {}
            for ticker in tickers:
                if ticker in price_data:
                    df = price_data[ticker]
                    # Tìm giá gần nhất trước ngày rebalance
                    mask = df.index <= rebalance_date
                    if mask.any():
                        latest_data = df[mask].iloc[-1]
                        prices[ticker] = latest_data['Close']
            
            if not prices:
                continue
            
            # Tính toán trọng số mới
            weights = self.calculate_portfolio_weights(tickers, date_str)
            
            # Rebalance
            new_portfolio, new_cash, transaction_cost = self.rebalance_portfolio(
                weights, prices, portfolio, cash
            )
            
            # Cập nhật danh mục
            portfolio = new_portfolio
            cash = new_cash
            transaction_costs.append(transaction_cost)
            
            # Tính giá trị danh mục: shares * price + cash
            portfolio_value = sum((portfolio.get(t, 0) * prices.get(t, 0.0)) for t in tickers) + cash
            portfolio_values.append(portfolio_value)
            dates.append(date_str)
        
        # Tính toán metrics
        returns = pd.Series(portfolio_values).pct_change().dropna()
        
        if len(returns) == 0:
            raise ValueError("Không có dữ liệu returns để tính toán")
        
        # Thống kê cơ bản
        total_return = (portfolio_values[-1] - portfolio_values[0]) / portfolio_values[0]
        
        # Annualized return
        days = (pd.to_datetime(end_date) - pd.to_datetime(start_date)).days
        years = days / 365.25
        annualized_return = (1 + total_return) ** (1/years) - 1 if years > 0 else 0
        
        # Volatility
        volatility = returns.std() * np.sqrt(252) if len(returns) > 1 else 0
        
        # Sharpe ratio
        rf_rate = get_risk_free_rate()
        sharpe_ratio = (annualized_return - rf_rate) / volatility if volatility > 0 else 0
        
        # Maximum drawdown
        cumulative = (1 + returns).cumprod()
        running_max = cumulative.expanding().max()
        drawdown = (cumulative - running_max) / running_max
        max_drawdown = drawdown.min()
        
        # Win rate
        win_rate = (returns > 0).mean() if len(returns) > 0 else 0
        
        # Tổng giao dịch
        total_trades = len(rebalance_dates)
        total_transaction_costs = sum(transaction_costs)
        
        return BacktestResult(
            start_date=start_date,
            end_date=end_date,
            total_return=float(total_return),
            annualized_return=float(annualized_return),
            volatility=float(volatility),
            sharpe_ratio=float(sharpe_ratio),
            max_drawdown=float(max_drawdown),
            win_rate=float(win_rate),
            total_trades=total_trades,
            transaction_costs=float(total_transaction_costs),
            portfolio_values=portfolio_values,
            dates=dates
        )
    
    def print_backtest_report(self, result: BacktestResult):
        """In báo cáo backtest"""
        print("\n" + "="*60)
        print("📊 BÁO CÁO BACKTEST")
        print("="*60)
        
        print(f"📅 Thời gian: {result.start_date} → {result.end_date}")
        print(f"💰 Tổng lợi suất: {result.total_return:.2%}")
        print(f"📈 Lợi suất năm hóa: {result.annualized_return:.2%}")
        print(f"📊 Độ biến động: {result.volatility:.2%}")
        print(f"🎯 Sharpe ratio: {result.sharpe_ratio:.2f}")
        print(f"📉 Max drawdown: {result.max_drawdown:.2%}")
        print(f"🏆 Tỷ lệ thắng: {result.win_rate:.2%}")
        print(f"🔄 Tổng giao dịch: {result.total_trades}")
        print(f"💸 Chi phí giao dịch: {result.transaction_costs:,.0f} VND")
        
        # Đánh giá hiệu suất
        print(f"\n🎖️  ĐÁNH GIÁ HIỆU SUẤT:")
        if result.sharpe_ratio > 1.0:
            print("  ✅ Xuất sắc (Sharpe > 1.0)")
        elif result.sharpe_ratio > 0.5:
            print("  ✅ Tốt (Sharpe > 0.5)")
        elif result.sharpe_ratio > 0:
            print("  ⚠️  Trung bình (Sharpe > 0)")
        else:
            print("  ❌ Kém (Sharpe < 0)")
        
        if result.max_drawdown > -0.2:
            print("  ✅ Rủi ro thấp (Max DD < 20%)")
        elif result.max_drawdown > -0.4:
            print("  ⚠️  Rủi ro trung bình (Max DD < 40%)")
        else:
            print("  ❌ Rủi ro cao (Max DD > 40%)")

def main():
    """Hàm main cho backtest"""
    parser = argparse.ArgumentParser(description="Backtest hệ thống phân tích đầu tư")
    parser.add_argument("--universe", type=str, required=True, 
                       help="Danh sách mã chứng khoán (comma-separated)")
    parser.add_argument("--start", type=str, required=True, 
                       help="Ngày bắt đầu (YYYY-MM-DD)")
    parser.add_argument("--end", type=str, required=True, 
                       help="Ngày kết thúc (YYYY-MM-DD)")
    parser.add_argument("--freq", type=str, default="W", 
                       choices=["D", "W", "M"],
                       help="Tần suất rebalance")
    parser.add_argument("--output", type=str, help="File output JSON")
    
    args = parser.parse_args()
    
    # Parse tickers
    tickers = [t.strip() for t in args.universe.split(",")]
    
    # Tạo engine
    engine = BacktestEngine()
    
    try:
        # Chạy backtest
        result = engine.run_backtest(tickers, args.start, args.end, args.freq)
        
        # In báo cáo
        engine.print_backtest_report(result)
        
        # Lưu kết quả
        if args.output:
            with open(args.output, 'w', encoding='utf-8') as f:
                json.dump(result.dict(), f, ensure_ascii=False, indent=2)
            print(f"\n💾 Đã lưu kết quả vào: {args.output}")
    
    except Exception as e:
        print(f"❌ Lỗi backtest: {e}")
        sys.exit(1)

if __name__ == "__main__":
    main()
