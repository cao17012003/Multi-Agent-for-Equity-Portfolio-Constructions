import axios from 'axios';
import { 
  Analysis, 
  Portfolio, 
  NewsItem, 
  Alert, 
  WatchlistItem, 
  ApiResponse 
} from '../types';

const API_BASE_URL = 'http://localhost:8007'; // Mobile API port

class ApiService {
  private api = axios.create({
    baseURL: API_BASE_URL,
    timeout: 10000,
    headers: {
      'Content-Type': 'application/json',
    },
  });

  // Portfolio
  async getPortfolio(): Promise<ApiResponse<Portfolio>> {
    try {
      const response = await this.api.get('/mobile/portfolio');
      return { success: true, data: response.data };
    } catch (error) {
      return { 
        success: false, 
        error: error instanceof Error ? error.message : 'Unknown error' 
      };
    }
  }

  // Analysis
  async analyzeTicker(ticker: string, analysisType: string = 'full'): Promise<ApiResponse<Analysis>> {
    try {
      const response = await this.api.post('/mobile/analyze', {
        ticker,
        analysis_type: analysisType,
      });
      return { success: true, data: response.data };
    } catch (error) {
      return { 
        success: false, 
        error: error instanceof Error ? error.message : 'Unknown error' 
      };
    }
  }

  // Watchlist
  async getWatchlist(): Promise<ApiResponse<WatchlistItem[]>> {
    try {
      const response = await this.api.get('/mobile/watchlist');
      return { success: true, data: response.data.watchlist };
    } catch (error) {
      return { 
        success: false, 
        error: error instanceof Error ? error.message : 'Unknown error' 
      };
    }
  }

  // News
  async getNews(ticker: string): Promise<ApiResponse<NewsItem[]>> {
    try {
      const response = await this.api.get(`/mobile/news/${ticker}`);
      return { success: true, data: response.data.news };
    } catch (error) {
      return { 
        success: false, 
        error: error instanceof Error ? error.message : 'Unknown error' 
      };
    }
  }

  // Alerts
  async getAlerts(): Promise<ApiResponse<Alert[]>> {
    try {
      const response = await this.api.get('/mobile/alerts');
      return { success: true, data: response.data.alerts };
    } catch (error) {
      return { 
        success: false, 
        error: error instanceof Error ? error.message : 'Unknown error' 
      };
    }
  }

  async createAlert(alert: Omit<Alert, 'id' | 'createdAt' | 'isTriggered' | 'currentValue'>): Promise<ApiResponse<Alert>> {
    try {
      const response = await this.api.post('/mobile/alerts', alert);
      return { success: true, data: response.data };
    } catch (error) {
      return { 
        success: false, 
        error: error instanceof Error ? error.message : 'Unknown error' 
      };
    }
  }

  // Health check
  async healthCheck(): Promise<ApiResponse<{ status: string; timestamp: string; version: string }>> {
    try {
      const response = await this.api.get('/mobile/health');
      return { success: true, data: response.data };
    } catch (error) {
      return { 
        success: false, 
        error: error instanceof Error ? error.message : 'Unknown error' 
      };
    }
  }
}

export default new ApiService();
