// Types for AutoGen Mobile App

export interface Ticker {
  symbol: string;
  name: string;
  currentPrice: number;
  change: number;
  changePercent: number;
  volume: number;
  marketCap: number;
}

export interface Analysis {
  ticker: string;
  recommendation: 'BUY' | 'HOLD' | 'SELL';
  confidence: number;
  priceTarget?: number;
  riskLevel: 'LOW' | 'MEDIUM' | 'HIGH';
  summary: string;
  timestamp: string;
}

export interface PortfolioItem {
  ticker: string;
  shares: number;
  avgPrice: number;
  currentPrice: number;
  value: number;
  change: number;
  changePercent: number;
}

export interface Portfolio {
  totalValue: number;
  totalChange: number;
  totalChangePercent: number;
  positions: PortfolioItem[];
}

export interface NewsItem {
  id: string;
  title: string;
  summary: string;
  sentiment: 'positive' | 'neutral' | 'negative';
  publishedAt: string;
  source: string;
  url: string;
  tickers: string[];
}

export interface Alert {
  id: string;
  ticker: string;
  type: 'price_above' | 'price_below' | 'volume_spike' | 'news_alert';
  threshold: number;
  currentValue: number;
  isTriggered: boolean;
  createdAt: string;
}

export interface WatchlistItem {
  ticker: string;
  name: string;
  currentPrice: number;
  change: number;
  changePercent: number;
  recommendation: string;
  confidence: number;
}

export interface ApiResponse<T> {
  success: boolean;
  data?: T;
  error?: string;
  message?: string;
}
