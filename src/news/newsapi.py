"""
NewsAPI.org Integration
- Free tier: 100 requests/day
- Basic news data for sentiment analysis
"""
import os
import logging
from typing import List, Dict, Optional
from datetime import datetime, timedelta
import time

try:
    import requests
except ImportError:
    requests = None

logger = logging.getLogger(__name__)

# NewsAPI.org API key
NEWSAPI_API_KEY = os.getenv("NEWSAPI_API_KEY")
NEWSAPI_BASE_URL = "https://newsapi.org/v2"

def _is_us_ticker(ticker: str) -> bool:
    """Detect if ticker is a US stock"""
    common_us = ['AAPL', 'MSFT', 'NVDA', 'AMZN', 'GOOGL', 'GOOG', 'META', 'TSLA', 'NFLX', 'AMD', 'INTC', 'CSCO', 'ORCL', 'IBM', 'DIS', 'JPM', 'BAC', 'WMT', 'V', 'MA', 'PG', 'JNJ', 'UNH', 'HD', 'PYPL', 'ADBE', 'CRM', 'NKE', 'COST', 'TMO', 'AVGO', 'ABBV', 'LLY', 'PEP', 'ABT', 'DHR', 'ACN', 'TXN', 'NEE', 'LIN', 'MRK', 'VZ', 'CMCSA', 'HON', 'PM', 'RTX', 'UPS', 'QCOM', 'BMY', 'LOW', 'SPGI', 'INTU', 'AMGN', 'DE', 'CAT', 'AXP', 'BKNG', 'ADI', 'GE', 'ISRG', 'SYK', 'ZTS', 'ADP', 'GILD', 'C', 'MO', 'CI', 'WM', 'CL', 'SHW', 'ITW', 'APH', 'AON', 'ICE', 'ETN', 'GD', 'KLAC', 'MCO']
    return ticker.upper() in common_us

def fetch_news_from_newsapi(
    query: str, 
    language: str = "vi", 
    country: str = None,  # Not used in "everything" endpoint
    page_size: int = 20,
    sort_by: str = "publishedAt",
    from_date: str = None,
    to_date: str = None
) -> List[Dict]:
    """
    Fetch news from NewsAPI.org
    
    Args:
        query: Search query (can include ticker symbol like "VNM" or "AAPL")
        language: Language code (default: "vi" for Vietnamese, "en" for English)
        country: Country code (NOT USED in "everything" endpoint, only for "top-headlines")
        page_size: Number of articles (max 100 for free tier)
        sort_by: Sort order (publishedAt, popularity, relevance)
        from_date: Start date (YYYY-MM-DD)
        to_date: End date (YYYY-MM-DD)
    
    Returns:
        List of news articles with title, description, url, publishedAt, source
    """
    if not NEWSAPI_API_KEY:
        logger.warning("⚠️ NEWSAPI_API_KEY not found")
        return []
    
    if not requests:
        logger.warning("⚠️ requests library not found")
        return []
    
    try:
        # NewsAPI.org everything endpoint (doesn't support country parameter)
        params = {
            "q": query,
            "language": language,
            "apiKey": NEWSAPI_API_KEY,
            "pageSize": min(page_size, 100),  # Free tier max 100
            "sortBy": sort_by
        }
        
        if from_date:
            params["from"] = from_date
        if to_date:
            params["to"] = to_date
        
        # For US tickers, add "OR" query to include company name
        if language == "en" and _is_us_ticker(query):
            company_names = {
                'AAPL': 'Apple',
                'MSFT': 'Microsoft',
                'NVDA': 'Nvidia',
                'AMZN': 'Amazon',
                'GOOGL': 'Google',
            }
            if query.upper() in company_names:
                params["q"] = f"{query} OR {company_names[query.upper()]}"
        
        response = requests.get(
            f"{NEWSAPI_BASE_URL}/everything",
            params=params,
            timeout=30
        )
        
        if response.status_code != 200:
            logger.error(f"❌ NewsAPI error: {response.status_code} - {response.text}")
            return []
        
        data = response.json()
        
        # Check for errors
        if data.get("status") != "ok":
            error_msg = data.get("message", "Unknown error")
            logger.error(f"❌ NewsAPI error: {error_msg}")
            return []
        
        articles = data.get("articles", [])
        
        # Convert to standard format
        news_items = []
        for article in articles:
            # Skip articles without required fields
            if not article.get("title") or not article.get("url"):
                continue
            
            news_items.append({
                "source": article.get("source", {}).get("name", "Unknown"),
                "title": article.get("title", ""),
                "summary": article.get("description", ""),
                "url": article.get("url", ""),
                "published_at": article.get("publishedAt", datetime.now().isoformat()),
                "author": article.get("author"),
                "content": article.get("content", ""),
                "image_url": article.get("urlToImage")
            })
        
        # Rate limiting: NewsAPI free tier allows 100 requests/day
        # Wait 1 second between calls to be safe
        time.sleep(1)
        
        logger.info(f"✅ Fetched {len(news_items)} articles from NewsAPI for query: {query}")
        return news_items
        
    except Exception as e:
        logger.error(f"❌ NewsAPI fetch error: {e}")
        return []

def fetch_top_headlines_from_newsapi(
    country: str = "vn",
    category: str = "business",
    page_size: int = 20
) -> List[Dict]:
    """
    Fetch top headlines from NewsAPI.org
    
    Args:
        country: Country code (default: "vn" for Vietnam)
        category: Category (business, general, health, science, sports, technology, entertainment)
        page_size: Number of articles (max 100 for free tier)
    
    Returns:
        List of news articles
    """
    if not NEWSAPI_API_KEY:
        logger.warning("⚠️ NEWSAPI_API_KEY not found")
        return []
    
    if not requests:
        logger.warning("⚠️ requests library not found")
        return []
    
    try:
        # NewsAPI.org top headlines endpoint
        params = {
            "country": country,
            "category": category,
            "apiKey": NEWSAPI_API_KEY,
            "pageSize": min(page_size, 100)
        }
        
        response = requests.get(
            f"{NEWSAPI_BASE_URL}/top-headlines",
            params=params,
            timeout=30
        )
        
        if response.status_code != 200:
            logger.error(f"❌ NewsAPI error: {response.status_code} - {response.text}")
            return []
        
        data = response.json()
        
        if data.get("status") != "ok":
            error_msg = data.get("message", "Unknown error")
            logger.error(f"❌ NewsAPI error: {error_msg}")
            return []
        
        articles = data.get("articles", [])
        
        # Convert to standard format
        news_items = []
        for article in articles:
            if not article.get("title") or not article.get("url"):
                continue
            
            news_items.append({
                "source": article.get("source", {}).get("name", "Unknown"),
                "title": article.get("title", ""),
                "summary": article.get("description", ""),
                "url": article.get("url", ""),
                "published_at": article.get("publishedAt", datetime.now().isoformat()),
                "author": article.get("author"),
                "content": article.get("content", ""),
                "image_url": article.get("urlToImage")
            })
        
        time.sleep(1)  # Rate limiting
        
        logger.info(f"✅ Fetched {len(news_items)} top headlines from NewsAPI")
        return news_items
        
    except Exception as e:
        logger.error(f"❌ NewsAPI fetch error: {e}")
        return []

def fetch_news_for_ticker(ticker: str, max_articles: int = 10, days: int = None) -> List[Dict]:
    """
    Fetch news for a specific ticker
    
    Tries to find news articles related to the ticker using:
    1. Direct ticker symbol search
    2. Company name search (if available)
    
    Args:
        ticker: Stock ticker symbol (e.g., "VNM", "VCB", "AAPL", "MSFT")
        max_articles: Maximum number of articles to fetch
        days: Number of days to look back (default: None = no limit)
    
    Returns:
        List of news articles related to the ticker
    """
    news_items = []
    
    # Calculate date range
    from_date = None
    to_date = None
    if days:
        to_date = datetime.now().strftime("%Y-%m-%d")
        from_date = (datetime.now() - timedelta(days=days)).strftime("%Y-%m-%d")
    
    # Detect if US ticker
    is_us = _is_us_ticker(ticker)
    
    if is_us:
        # For US tickers, use English language and US country
        query = ticker
        articles = fetch_news_from_newsapi(
            query, language="en", country="us", page_size=max_articles,
            from_date=from_date, to_date=to_date
        )
        news_items.extend(articles)
        
        # If not enough, try with company name patterns
        if len(news_items) < max_articles:
            # Common US company search patterns
            company_patterns = {
                'AAPL': 'Apple',
                'MSFT': 'Microsoft',
                'NVDA': 'Nvidia',
                'AMZN': 'Amazon',
                'GOOGL': 'Google Alphabet',
                'META': 'Meta Facebook',
                'TSLA': 'Tesla',
            }
            if ticker.upper() in company_patterns:
                query = f"{ticker} {company_patterns[ticker.upper()]}"
                additional = fetch_news_from_newsapi(
                    query, language="en", country="us", page_size=max_articles - len(news_items),
                    from_date=from_date, to_date=to_date
                )
                news_items.extend(additional)
    else:
        # For VN tickers, use Vietnamese language and VN country
        query = ticker
        articles = fetch_news_from_newsapi(
            query, page_size=max_articles,
            from_date=from_date, to_date=to_date
        )
        news_items.extend(articles)
        
        # If not enough articles, try with "Vietnam" or "chứng khoán"
        if len(news_items) < max_articles:
            query = f"{ticker} Vietnam chứng khoán"
            additional = fetch_news_from_newsapi(
                query, page_size=max_articles - len(news_items),
                from_date=from_date, to_date=to_date
            )
            news_items.extend(additional)
    
    # Remove duplicates by URL
    seen_urls = set()
    unique_items = []
    for item in news_items:
        if item["url"] not in seen_urls:
            seen_urls.add(item["url"])
            unique_items.append(item)
    
    logger.info(f"✅ Fetched {len(unique_items)} unique articles for {ticker} from NewsAPI ({'US' if is_us else 'VN'})")
    return unique_items[:max_articles]

