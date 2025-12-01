#!/usr/bin/env python3
"""
Enhanced News Collector Wrapper
Fetch real news data from Vietnamese RSS feeds with LLM sentiment analysis
"""

import os
import sys
import json
import logging
from pathlib import Path
from datetime import datetime

# Add project root to path
sys.path.insert(0, str(Path(__file__).parent.parent))

from src.news import collector
from src.settings import WATCHLIST, NEWS_DIR

# Setup logging
logging.basicConfig(
    level=logging.INFO,
    format='%(asctime)s - %(levelname)s - %(message)s'
)
logger = logging.getLogger(__name__)


def check_prerequisites():
    """Check API keys and dependencies"""
    # Check LLM API keys
    api_keys = {
        "OpenAI": os.getenv("OPENAI_API_KEY"),
        "Groq": os.getenv("GROQ_API_KEY"),
        "Gemini": os.getenv("GEMINI_API_KEY"),
    }
    
    available_providers = [k for k, v in api_keys.items() if v]
    
    if not available_providers:
        logger.error("❌ No LLM API key configured!")
        logger.error("")
        logger.error("You need at least ONE of these:")
        logger.error("  1. Groq (FREE, RECOMMENDED): https://console.groq.com/keys")
        logger.error("     export GROQ_API_KEY='gsk_...'")
        logger.error("")
        logger.error("  2. OpenAI (Paid): https://platform.openai.com/api-keys")
        logger.error("     export OPENAI_API_KEY='sk-...'")
        logger.error("")
        logger.error("  3. Gemini (Google): https://makersuite.google.com/app/apikey")
        logger.error("     export GEMINI_API_KEY='...'")
        return False
    
    logger.info(f"✅ LLM providers available: {', '.join(available_providers)}")
    return True


def fetch_and_save_news():
    """Main collection logic"""
    logger.info("="*70)
    logger.info("🚀 REAL NEWS DATA COLLECTION")
    logger.info("="*70)
    logger.info(f"Tickers to analyze: {', '.join(WATCHLIST)}")
    logger.info(f"Target directory: {NEWS_DIR}")
    logger.info("")
    
    # Load sources
    try:
        sources = collector.load_sources()
        rss_sources = sources.get("rss", [])
        logger.info(f"📰 RSS sources configured: {len(rss_sources)}")
        for src in rss_sources:
            logger.info(f"   - {src['name']}")
        logger.info("")
    except Exception as e:
        logger.error(f"❌ Failed to load sources.yaml: {e}")
        return False
    
    # Collect RSS
    logger.info("⏳ Fetching RSS feeds...")
    try:
        raw_items = collector.collect_rss(rss_sources)
        logger.info(f"✅ Fetched {len(raw_items)} total articles from RSS")
        logger.info("")
    except Exception as e:
        logger.error(f"❌ RSS fetch failed: {e}")
        return False
    
    if not raw_items:
        logger.warning("⚠️  No articles found in RSS feeds")
        return False
    
    # Process articles
    logger.info("🤖 Processing articles with LLM...")
    logger.info("   This may take 5-15 minutes depending on rate limits...")
    logger.info("")
    
    # Group by ticker
    ticker_news = {ticker: [] for ticker in WATCHLIST}
    
    processed = 0
    skipped = 0
    
    for idx, item in enumerate(raw_items, 1):
        try:
            title = item.get("title", "")
            summary = item.get("summary", "")
            url = item.get("url", "")
            source = item.get("source", "Unknown")
            
            # Quick relevance check
            if not collector.quick_ticker_check(title, summary, WATCHLIST):
                skipped += 1
                continue
            
            # LLM analysis (sentiment + ticker classification + category)
            logger.info(f"[{idx}/{len(raw_items)}] Processing: {title[:60]}...")
            
            llm_result = collector.llm_analyze_complete(
                text=summary,
                title=title,
                url=url,
                available_tickers=WATCHLIST
            )
            
            # Parse published date
            published_at, published_ts = collector._parse_published_at(
                item.get("published_at", "")
            )
            
            # Calculate score_eff
            sentiment = llm_result.get("sentiment", {"label": "neu", "score": 0.5})
            score_eff = collector._compute_score_eff(
                sentiment,
                published_ts,
                half_life_days=7
            )
            
            # Build news item
            news_item = {
                "id": collector.make_id(item),
                "source": source,
                "title": title,
                "summary": llm_result.get("summary", summary),
                "sentiment": sentiment,
                "tickers": llm_result.get("tickers", []),
                "category": llm_result.get("category", "macro"),
                "published_at": published_at,
                "published_ts": published_ts,
                "score_eff": score_eff,
                "url": url
            }
            
            # Add to relevant tickers
            tickers_found = news_item["tickers"]
            if tickers_found:
                for ticker in tickers_found:
                    if ticker in ticker_news:
                        ticker_news[ticker].append(news_item)
                logger.info(f"   → {sentiment['label'].upper()} ({sentiment['score']:.2f}) | Tickers: {tickers_found}")
            else:
                logger.info(f"   → {sentiment['label'].upper()} ({sentiment['score']:.2f}) | No specific tickers")
            
            processed += 1
            
        except Exception as e:
            logger.warning(f"   ⚠️  Error processing article: {e}")
            continue
    
    logger.info("")
    logger.info("="*70)
    logger.info("📊 COLLECTION SUMMARY")
    logger.info("="*70)
    logger.info(f"Total articles fetched: {len(raw_items)}")
    logger.info(f"Relevant articles: {processed}")
    logger.info(f"Skipped (not relevant): {skipped}")
    logger.info("")
    
    # Save to files
    saved_count = 0
    for ticker, news_list in ticker_news.items():
        if news_list:
            file_path = NEWS_DIR / f"{ticker}.json"
            
            # Load existing if any (to append)
            existing = []
            if file_path.exists():
                try:
                    with open(file_path, 'r', encoding='utf-8') as f:
                        existing = json.load(f)
                except:
                    pass
            
            # Merge and deduplicate by ID
            all_news = existing + news_list
            unique_news = {item['id']: item for item in all_news}.values()
            unique_news = sorted(unique_news, key=lambda x: x['published_ts'], reverse=True)
            
            # Save
            with open(file_path, 'w', encoding='utf-8') as f:
                json.dump(list(unique_news), f, ensure_ascii=False, indent=2)
            
            logger.info(f"✅ {ticker}: {len(news_list)} new, {len(unique_news)} total → {file_path}")
            saved_count += 1
    
    logger.info("")
    logger.info(f"💾 Saved news for {saved_count} tickers")
    logger.info(f"📁 Location: {NEWS_DIR}")
    logger.info("")
    logger.info("="*70)
    logger.info("✅ COLLECTION COMPLETE!")
    logger.info("="*70)
    logger.info("")
    logger.info("🎯 Next steps:")
    logger.info("  1. Test Sentiment Agent:")
    logger.info("     python3 -m src.app --ticker FPT")
    logger.info("")
    logger.info("  2. View collected news:")
    logger.info(f"     cat {NEWS_DIR}/FPT.json | python3 -m json.tool | head -100")
    logger.info("")
    
    return True


def main():
    """Entry point"""
    logger.info("")
    logger.info("🔍 Checking prerequisites...")
    
    if not check_prerequisites():
        return False
    
    logger.info("")
    
    try:
        success = fetch_and_save_news()
        return success
    except KeyboardInterrupt:
        logger.info("")
        logger.warning("⚠️  Collection interrupted by user")
        return False
    except Exception as e:
        logger.error(f"❌ Unexpected error: {e}")
        import traceback
        traceback.print_exc()
        return False


if __name__ == "__main__":
    success = main()
    sys.exit(0 if success else 1)
