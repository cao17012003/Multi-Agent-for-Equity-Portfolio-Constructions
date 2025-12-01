"""
Advanced Analytics Engine for Financial Analysis
"""
import pandas as pd
import numpy as np
from typing import Dict, List, Any, Optional, Tuple
from datetime import datetime, timedelta
import logging
from dataclasses import dataclass

logger = logging.getLogger(__name__)

@dataclass
class TechnicalIndicators:
    """Technical analysis indicators"""
    rsi: float
    macd: float
    bollinger_upper: float
    bollinger_lower: float
    sma_20: float
    sma_50: float
    ema_12: float
    ema_26: float
    volume_sma: float
    atr: float

@dataclass
class RiskMetrics:
    """Risk analysis metrics"""
    var_95: float
    var_99: float
    expected_shortfall: float
    max_drawdown: float
    sharpe_ratio: float
    sortino_ratio: float
    calmar_ratio: float
    beta: float
    correlation_sp500: float

class AdvancedAnalytics:
    """Advanced analytics engine"""
    
    def __init__(self):
        self.lookback_periods = {
            'short': 20,
            'medium': 50,
            'long': 200
        }
    
    def calculate_technical_indicators(self, df: pd.DataFrame) -> TechnicalIndicators:
        """Calculate comprehensive technical indicators"""
        try:
            # RSI
            rsi = self._calculate_rsi(df['Close'], 14)
            
            # MACD
            macd_line, signal_line, histogram = self._calculate_macd(df['Close'])
            
            # Bollinger Bands
            bb_upper, bb_lower, bb_middle = self._calculate_bollinger_bands(df['Close'], 20, 2)
            
            # Moving Averages
            sma_20 = df['Close'].rolling(20).mean().iloc[-1]
            sma_50 = df['Close'].rolling(50).mean().iloc[-1]
            ema_12 = df['Close'].ewm(span=12).mean().iloc[-1]
            ema_26 = df['Close'].ewm(span=26).mean().iloc[-1]
            
            # Volume
            volume_sma = df['Volume'].rolling(20).mean().iloc[-1]
            
            # ATR
            atr = self._calculate_atr(df, 14)
            
            return TechnicalIndicators(
                rsi=rsi.iloc[-1] if not rsi.empty else 50,
                macd=macd_line.iloc[-1] if not macd_line.empty else 0,
                bollinger_upper=bb_upper.iloc[-1] if not bb_upper.empty else df['Close'].iloc[-1],
                bollinger_lower=bb_lower.iloc[-1] if not bb_lower.empty else df['Close'].iloc[-1],
                sma_20=sma_20,
                sma_50=sma_50,
                ema_12=ema_12,
                ema_26=ema_26,
                volume_sma=volume_sma,
                atr=atr.iloc[-1] if not atr.empty else 0
            )
            
        except Exception as e:
            logger.error(f"Error calculating technical indicators: {e}")
            return self._get_default_technical_indicators(df)
    
    def calculate_risk_metrics(self, df: pd.DataFrame, benchmark_df: Optional[pd.DataFrame] = None) -> RiskMetrics:
        """Calculate comprehensive risk metrics"""
        try:
            returns = df['Close'].pct_change().dropna()
            
            # VaR calculations
            var_95 = np.percentile(returns, 5)
            var_99 = np.percentile(returns, 1)
            
            # Expected Shortfall (CVaR)
            expected_shortfall = returns[returns <= var_95].mean()
            
            # Maximum Drawdown
            cumulative = (1 + returns).cumprod()
            running_max = cumulative.expanding().max()
            drawdown = (cumulative - running_max) / running_max
            max_drawdown = drawdown.min()
            
            # Sharpe Ratio
            risk_free_rate = 0.02  # 2% annual
            excess_returns = returns.mean() * 252 - risk_free_rate
            volatility = returns.std() * np.sqrt(252)
            sharpe_ratio = excess_returns / volatility if volatility > 0 else 0
            
            # Sortino Ratio
            downside_returns = returns[returns < 0]
            downside_volatility = downside_returns.std() * np.sqrt(252)
            sortino_ratio = excess_returns / downside_volatility if downside_volatility > 0 else 0
            
            # Calmar Ratio
            annual_return = returns.mean() * 252
            calmar_ratio = annual_return / abs(max_drawdown) if max_drawdown != 0 else 0
            
            # Beta and Correlation
            beta = 1.0
            correlation_sp500 = 0.0
            
            if benchmark_df is not None:
                benchmark_returns = benchmark_df['Close'].pct_change().dropna()
                aligned_returns, aligned_benchmark = returns.align(benchmark_returns, join='inner')
                
                if len(aligned_returns) > 30:
                    covariance = np.cov(aligned_returns, aligned_benchmark)[0, 1]
                    benchmark_variance = np.var(aligned_benchmark)
                    beta = covariance / benchmark_variance if benchmark_variance > 0 else 1.0
                    correlation_sp500 = np.corrcoef(aligned_returns, aligned_benchmark)[0, 1]
            
            return RiskMetrics(
                var_95=var_95,
                var_99=var_99,
                expected_shortfall=expected_shortfall,
                max_drawdown=max_drawdown,
                sharpe_ratio=sharpe_ratio,
                sortino_ratio=sortino_ratio,
                calmar_ratio=calmar_ratio,
                beta=beta,
                correlation_sp500=correlation_sp500
            )
            
        except Exception as e:
            logger.error(f"Error calculating risk metrics: {e}")
            return self._get_default_risk_metrics()
    
    def generate_trading_signals(self, df: pd.DataFrame) -> Dict[str, Any]:
        """Generate comprehensive trading signals"""
        try:
            indicators = self.calculate_technical_indicators(df)
            
            signals = {
                'rsi_signal': self._rsi_signal(indicators.rsi),
                'macd_signal': self._macd_signal(df['Close']),
                'bollinger_signal': self._bollinger_signal(df['Close'], indicators.bollinger_upper, indicators.bollinger_lower),
                'ma_signal': self._moving_average_signal(df['Close'], indicators.sma_20, indicators.sma_50),
                'volume_signal': self._volume_signal(df['Volume'], indicators.volume_sma),
                'overall_signal': 'NEUTRAL'
            }
            
            # Calculate overall signal
            signal_scores = []
            for signal in ['rsi_signal', 'macd_signal', 'bollinger_signal', 'ma_signal', 'volume_signal']:
                if signals[signal] == 'BUY':
                    signal_scores.append(1)
                elif signals[signal] == 'SELL':
                    signal_scores.append(-1)
                else:
                    signal_scores.append(0)
            
            avg_score = np.mean(signal_scores)
            if avg_score > 0.2:
                signals['overall_signal'] = 'BUY'
            elif avg_score < -0.2:
                signals['overall_signal'] = 'SELL'
            else:
                signals['overall_signal'] = 'HOLD'
            
            signals['signal_strength'] = abs(avg_score)
            
            return signals
            
        except Exception as e:
            logger.error(f"Error generating trading signals: {e}")
            return {'overall_signal': 'HOLD', 'signal_strength': 0.0}
    
    def _calculate_rsi(self, prices: pd.Series, period: int = 14) -> pd.Series:
        """Calculate RSI"""
        delta = prices.diff()
        gain = (delta.where(delta > 0, 0)).rolling(window=period).mean()
        loss = (-delta.where(delta < 0, 0)).rolling(window=period).mean()
        rs = gain / loss
        rsi = 100 - (100 / (1 + rs))
        return rsi
    
    def _calculate_macd(self, prices: pd.Series, fast: int = 12, slow: int = 26, signal: int = 9) -> Tuple[pd.Series, pd.Series, pd.Series]:
        """Calculate MACD"""
        ema_fast = prices.ewm(span=fast).mean()
        ema_slow = prices.ewm(span=slow).mean()
        macd_line = ema_fast - ema_slow
        signal_line = macd_line.ewm(span=signal).mean()
        histogram = macd_line - signal_line
        return macd_line, signal_line, histogram
    
    def _calculate_bollinger_bands(self, prices: pd.Series, period: int = 20, std_dev: float = 2) -> Tuple[pd.Series, pd.Series, pd.Series]:
        """Calculate Bollinger Bands"""
        sma = prices.rolling(period).mean()
        std = prices.rolling(period).std()
        upper_band = sma + (std * std_dev)
        lower_band = sma - (std * std_dev)
        return upper_band, lower_band, sma
    
    def _calculate_atr(self, df: pd.DataFrame, period: int = 14) -> pd.Series:
        """Calculate Average True Range"""
        high_low = df['High'] - df['Low']
        high_close = np.abs(df['High'] - df['Close'].shift())
        low_close = np.abs(df['Low'] - df['Close'].shift())
        true_range = np.maximum(high_low, np.maximum(high_close, low_close))
        atr = true_range.rolling(period).mean()
        return atr
    
    def _rsi_signal(self, rsi: float) -> str:
        """RSI trading signal"""
        if rsi > 70:
            return 'SELL'
        elif rsi < 30:
            return 'BUY'
        else:
            return 'HOLD'
    
    def _macd_signal(self, prices: pd.Series) -> str:
        """MACD trading signal"""
        macd_line, signal_line, histogram = self._calculate_macd(prices)
        if len(macd_line) < 2:
            return 'HOLD'
        
        if macd_line.iloc[-1] > signal_line.iloc[-1] and macd_line.iloc[-2] <= signal_line.iloc[-2]:
            return 'BUY'
        elif macd_line.iloc[-1] < signal_line.iloc[-1] and macd_line.iloc[-2] >= signal_line.iloc[-2]:
            return 'SELL'
        else:
            return 'HOLD'
    
    def _bollinger_signal(self, prices: pd.Series, upper: float, lower: float) -> str:
        """Bollinger Bands trading signal"""
        current_price = prices.iloc[-1]
        if current_price <= lower:
            return 'BUY'
        elif current_price >= upper:
            return 'SELL'
        else:
            return 'HOLD'
    
    def _moving_average_signal(self, prices: pd.Series, sma_20: float, sma_50: float) -> str:
        """Moving Average trading signal"""
        current_price = prices.iloc[-1]
        if current_price > sma_20 > sma_50:
            return 'BUY'
        elif current_price < sma_20 < sma_50:
            return 'SELL'
        else:
            return 'HOLD'
    
    def _volume_signal(self, volume: pd.Series, volume_sma: float) -> str:
        """Volume trading signal"""
        current_volume = volume.iloc[-1]
        if current_volume > volume_sma * 1.5:
            return 'BUY'  # High volume suggests strong interest
        else:
            return 'HOLD'
    
    def _get_default_technical_indicators(self, df: pd.DataFrame) -> TechnicalIndicators:
        """Default technical indicators when calculation fails"""
        current_price = df['Close'].iloc[-1]
        return TechnicalIndicators(
            rsi=50, macd=0, bollinger_upper=current_price, bollinger_lower=current_price,
            sma_20=current_price, sma_50=current_price, ema_12=current_price, ema_26=current_price,
            volume_sma=df['Volume'].mean(), atr=0
        )
    
    def _get_default_risk_metrics(self) -> RiskMetrics:
        """Default risk metrics when calculation fails"""
        return RiskMetrics(
            var_95=0, var_99=0, expected_shortfall=0, max_drawdown=0,
            sharpe_ratio=0, sortino_ratio=0, calmar_ratio=0, beta=1.0, correlation_sp500=0
        )
