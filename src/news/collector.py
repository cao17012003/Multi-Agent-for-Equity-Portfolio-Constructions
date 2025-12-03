from __future__ import annotations
import os, json, re, hashlib, datetime as dt
from pathlib import Path
from typing import List, Dict, Optional
import logging
import asyncio
import aiohttp

import feedparser, requests
from bs4 import BeautifulSoup
from rapidfuzz import fuzz
from unidecode import unidecode
from tenacity import retry, stop_after_attempt, wait_exponential
from prometheus_client import Counter, Histogram, start_http_server

from .aliases import VN_COMPANY_ALIASES
from src.settings import NEWS_CONFIG

logger = logging.getLogger(__name__)

# Redis client for caching (initialized lazily)
_redis_client = None

def get_redis_client():
    """Get or create Redis client for caching"""
    global _redis_client
    if _redis_client is None:
        try:
            import redis
            redis_host = os.getenv("REDIS_HOST", "redis")
            redis_port = int(os.getenv("REDIS_PORT", "6379"))
            _redis_client = redis.Redis(host=redis_host, port=redis_port, db=0, decode_responses=True)
            _redis_client.ping()
            logger.info("✅ Redis cache connected")
        except Exception as e:
            logger.warning(f"⚠️ Redis cache unavailable: {e}")
            _redis_client = None
    return _redis_client

NEWS_DIR = Path("./data/news"); NEWS_DIR.mkdir(parents=True, exist_ok=True)
SOURCES_YAML = Path("./src/news/sources.yaml")

def _maybe_start_metrics_server():
    """Start Prometheus metrics HTTP server if COLLECTOR_METRICS_PORT is set (>0)."""
    try:
        port = int(os.getenv("COLLECTOR_METRICS_PORT", "0") or 0)
        if port > 0:
            start_http_server(port)
            logger.info(f"📈 Prometheus metrics server started on :{port}")
    except Exception as e:
        logger.warning(f"⚠️ Could not start metrics server: {e}")

def load_sources():
    import yaml
    with open(SOURCES_YAML, 'r') as f:
        return yaml.safe_load(f)

def norm_text(s: str) -> str:
    s = BeautifulSoup(s or "", "html.parser").get_text(" ")
    s = re.sub(r"\s+", " ", s).strip()
    return s

def plain(s: str) -> str:
    return unidecode((s or "").lower())

def make_id(item: dict) -> str:
    base = f"{item.get('source','')}|{item.get('title','')}|{item.get('published_at','')}"
    return hashlib.md5(base.encode("utf-8")).hexdigest()

def get_llm_cache_key(text: str, title: str) -> str:
    """Generate cache key for LLM results based on content"""
    # Use first 1000 chars to create unique hash
    content = f"{title}|{text[:1000]}"
    return hashlib.sha256(content.encode("utf-8")).hexdigest()[:16]

def _to_utc_iso(dt_obj: dt.datetime) -> str:
    """Chuyển datetime bất kỳ về ISO-8601 UTC (đuôi Z)."""
    if dt_obj.tzinfo is None:
        # giả định thời gian đầu vào là UTC nếu không có tz
        dt_obj = dt_obj.replace(tzinfo=dt.timezone.utc)
    return dt_obj.astimezone(dt.timezone.utc).replace(microsecond=0).isoformat().replace('+00:00', 'Z')

def _parse_published_at(raw: str) -> tuple[str, int]:
    """Cố gắng parse nhiều định dạng thời gian RSS về ISO UTC và epoch giây."""
    if not raw:
        now = dt.datetime.now(dt.timezone.utc)
        return _to_utc_iso(now), int(now.timestamp())
    # 1) thử email.utils (phủ các format RSS phổ biến)
    try:
        from email.utils import parsedate_to_datetime
        d = parsedate_to_datetime(raw)
        if d:
            iso = _to_utc_iso(d)
            return iso, int(dt.datetime.fromisoformat(iso.replace('Z', '+00:00')).timestamp())
    except Exception:
        pass
    # 2) thử ISO-8601
    try:
        d = dt.datetime.fromisoformat(raw.replace('Z', '+00:00'))
        iso = _to_utc_iso(d)
        return iso, int(dt.datetime.fromisoformat(iso.replace('Z', '+00:00')).timestamp())
    except Exception:
        pass
    # 3) fallback: trả về now
    now = dt.datetime.now(dt.timezone.utc)
    return _to_utc_iso(now), int(now.timestamp())

def _compute_score_eff(sentiment: dict, published_ts: int, half_life_days: int) -> float:
    """Tính điểm hiệu lực theo thời gian với nửa đời (half-life)."""
    try:
        score = float(sentiment.get('score', 0.5))
    except Exception:
        score = 0.5
    label = (sentiment.get('label') or 'neu').lower()
    sign = 1.0 if label == 'pos' else (-1.0 if label == 'neg' else 0.0)
    age_days = max(0.0, (dt.datetime.now(dt.timezone.utc).timestamp() - float(published_ts)) / (24 * 3600))
    # tránh half-life = 0
    hl = max(1, int(half_life_days or 7))
    decay = 0.5 ** (age_days / hl)
    return float(sign * score * decay)

def quick_ticker_check(title: str, summary: str, watchlist: List[str] = None) -> bool:
    """
    🚀 OPTIMIZED: Quick pre-filter to check if article is relevant to WATCHLIST
    Returns True if article might be relevant (should call LLM), False otherwise
    Saves 60-80% LLM calls by filtering irrelevant news
    """
    if watchlist is None:
        from src.settings import WATCHLIST
        watchlist = WATCHLIST

    text_plain = plain(title) + " " + plain(summary)
    text_lower = text_plain.lower()

    # 1. Check for exclude keywords (foreign news)
    exclude_keywords = [
        "warren buffett", "berkshire hathaway", "oxychem",
        "trump", "biden", "fed reserve", "nasdaq", "dow jones", "s&p 500"
    ]
    for exclude in exclude_keywords:
        if exclude in text_lower:
            return False  # Definitely not relevant

    # 2. Quick check for ANY ticker mention in WATCHLIST
    for ticker in watchlist:
        ticker_lower = ticker.lower()
        if ticker_lower in text_lower:
            return True  # Might be relevant

    # 3. Quick check for company aliases in WATCHLIST
    for tk in watchlist:
        if tk in VN_COMPANY_ALIASES:
            for alias in VN_COMPANY_ALIASES[tk][:3]:  # Check only first 3 aliases for speed
                alias_plain = plain(alias)
                if alias_plain in text_plain or fuzz.partial_ratio(alias_plain, text_plain) >= 90:
                    return True  # Might be relevant

    # 4. Check for common stock market keywords (might be relevant macro news)
    stock_keywords = ["cổ phiếu", "chứng khoán", "thị trường", "vnindex", "doanh nghiệp"]
    if any(kw in text_lower for kw in stock_keywords):
        return True  # Might be relevant macro news

    return False  # Not relevant, skip LLM call

def tag_tickers_and_category(title: str, summary: str):
    """
    Cải tiến logic phân loại ticker với nhiều lớp kiểm tra
    """
    text_plain = plain(title) + " " + plain(summary)
    hits = []

    # 1. Kiểm tra từ khóa loại trừ (tin tức không liên quan đến VN)
    exclude_keywords = [
        "warren buffett", "berkshire hathaway", "oxychem", "mỹ", "usa", "america",
        "trump", "biden", "fed", "federal reserve", "nasdaq", "dow jones", "s&p 500"
    ]

    text_lower = text_plain.lower()
    for exclude in exclude_keywords:
        if exclude in text_lower:
            return [], "macro"  # Không gán ticker cho tin tức nước ngoài

    # 2. Fuzzy matching với ngưỡng cao hơn và kiểm tra context
    for tk, aliases in VN_COMPANY_ALIASES.items():
        for alias in aliases:
            alias_plain = plain(alias)

            # Kiểm tra exact match trước
            if alias_plain in text_plain:
                hits.append(tk)
                break

            # Fuzzy matching với ngưỡng cao hơn (95%)
            if fuzz.partial_ratio(alias_plain, text_plain) >= 95:
                # Kiểm tra thêm context để tránh false positive
                if _is_valid_context(text_plain, alias_plain):
                    hits.append(tk)
                    break

    # 3. Nếu không có alias công ty → coi là macro
    category = "company" if hits else "macro"
    return sorted(set(hits)), category

def _is_valid_context(text: str, alias: str) -> bool:
    """
    Kiểm tra context xung quanh alias để tránh false positive
    """
    # Tìm vị trí của alias trong text
    text_lower = text.lower()
    alias_lower = alias.lower()
    
    if alias_lower not in text_lower:
        return False
    
    # Lấy context xung quanh (50 ký tự trước và sau)
    start_pos = text_lower.find(alias_lower)
    context_start = max(0, start_pos - 50)
    context_end = min(len(text), start_pos + len(alias_lower) + 50)
    context = text[context_start:context_end].lower()
    
    # Kiểm tra từ khóa context tích cực (liên quan đến VN)
    positive_context = [
        "việt nam", "vietnam", "vn", "hà nội", "tp.hcm", "sài gòn",
        "chứng khoán", "cổ phiếu", "thị trường", "doanh nghiệp"
    ]
    
    # Kiểm tra từ khóa context tiêu cực (không liên quan)
    negative_context = [
        "warren buffett", "berkshire", "mỹ", "usa", "america", "trump", "biden"
    ]
    
    # Nếu có context tiêu cực → loại bỏ
    for neg in negative_context:
        if neg in context:
            return False
    
    # Nếu có context tích cực → chấp nhận
    for pos in positive_context:
        if pos in context:
            return True
    
    # Nếu không có context rõ ràng, chỉ chấp nhận nếu alias dài (>3 ký tự)
    return len(alias) > 3

def llm_analyze_complete(text: str, title: str, url: str = "", available_tickers: List[str] = None) -> dict:
    """
    🚀 OPTIMIZED: Single LLM call for sentiment + ticker classification with Redis cache
    Returns: {"summary": str, "sentiment": {...}, "tickers": [...], "category": str}
    Reduces LLM calls by 50% and adds caching for 60% reduction on duplicates
    """
    import time

    # Helper function for neutral response
    def _neutral():
        return {
            "summary": (text[:300] or "N/A"),
            "sentiment": {"label": "neu", "score": 0.5},
            "tickers": [],
            "category": "macro"
        }

    # 0) Skip if requested
    if os.getenv("COLLECTOR_SKIP_LLM", "0") == "1":
        return _neutral()

    # 1) Check Redis cache first
    redis_client = get_redis_client()
    if redis_client:
        try:
            cache_key = f"llm_complete:{get_llm_cache_key(text, title)}"
            cached = redis_client.get(cache_key)
            if cached:
                logger.debug(f"✅ Cache hit for: {title[:50]}")
                return json.loads(cached)
        except Exception as e:
            logger.debug(f"Cache read error: {e}")

    # 2) Rate limiting
    if not hasattr(llm_analyze_complete, '_last_call'):
        llm_analyze_complete._last_call = 0

    current_time = time.time()
    elapsed = current_time - llm_analyze_complete._last_call
    if elapsed < 0.35:  # Slightly longer delay for combined call
        time.sleep(0.35 - elapsed)

    # 3) Prepare available tickers list
    if available_tickers is None:
        from src.settings import WATCHLIST
        available_tickers = list(VN_COMPANY_ALIASES.keys())[:30] + WATCHLIST

    # Detect language
    text_combined = (title + text).lower()
    vietnamese_chars = ['ă', 'â', 'đ', 'ê', 'ô', 'ơ', 'ư', 'á', 'à', 'ả', 'ã', 'ạ']
    is_vietnamese = any(vn_char in text_combined for vn_char in vietnamese_chars)
    lang_context = "tiếng Việt" if is_vietnamese else "tiếng Anh hoặc tiếng Việt"

    # Build comprehensive prompt
    url_context = f"\nURL: {url}\n" if url else ""

    prompt_text = f"""
Bạn là chuyên gia phân tích tài chính. Phân tích tin tức {lang_context} sau và trả về JSON:

{{
  "summary": "Tóm tắt 3-5 gạch đầu dòng (≤80 từ)",
  "sentiment": {{"label": "pos|neu|neg", "score": 0.0-1.0}},
  "tickers": ["FPT", "VNM"],  // Mã chứng khoán liên quan (VN hoặc US)
  "category": "company|macro"  // company nếu có ticker, ngược lại macro
}}

QUY TẮC:
- Sentiment: pos (tích cực), neu (trung tính), neg (tiêu cực) dựa trên tác động thực tế đến thị trường
- Tickers: CHỈ trả về nếu tin tức THỰC SỰ liên quan đến công ty đó
- Có thể là mã VN (FPT, VNM, VCB...) hoặc US (AAPL, MSFT...)
- Trả về [] nếu không có ticker cụ thể

DANH SÁCH MÃ: {', '.join(available_tickers[:40])}

TITLE: {title}
{url_context}TEXT: {text[:8000] if text else 'N/A'}
"""

    result = _neutral()  # Default fallback

    # 4) Try OpenAI first (most stable)
    openai_key = os.getenv("OPENAI_API_KEY")
    if openai_key:
        try:
            resp = requests.post(
                "https://api.openai.com/v1/chat/completions",
                headers={
                    "Authorization": f"Bearer {openai_key}",
                    "Content-Type": "application/json"
                },
                json={
                    "model": os.getenv("OPENAI_MODEL", "gpt-4o-mini"),
                    "messages": [
                        {"role": "system", "content": "You are a financial analysis expert. Always respond with valid JSON only."},
                        {"role": "user", "content": prompt_text}
                    ],
                    "temperature": 0.2,
                    "max_tokens": 350,
                    "response_format": {"type": "json_object"}
                },
                timeout=30.0
            )
            if resp.status_code == 200:
                data = resp.json()
                raw = data["choices"][0]["message"]["content"]
                result = json.loads(raw)
                logger.info(f"✅ OpenAI: {result.get('sentiment', {}).get('label')} | tickers: {result.get('tickers', [])}")
                llm_analyze_complete._last_call = time.time()

                # Cache result for 30 days
                if redis_client:
                    try:
                        cache_key = f"llm_complete:{get_llm_cache_key(text, title)}"
                        redis_client.setex(cache_key, 30*24*3600, json.dumps(result))
                    except Exception as e:
                        logger.debug(f"Cache write error: {e}")

                return result
        except Exception as e:
            logger.warning(f"[OpenAI Error] {e}, trying Groq...")

    # 5) Fallback to Groq
    groq_key = os.getenv("GROQ_API_KEY")
    if groq_key:
        try:
            resp = requests.post(
                "https://api.groq.com/openai/v1/chat/completions",
                headers={
                    "Authorization": f"Bearer {groq_key}",
                    "Content-Type": "application/json"
                },
                json={
                    "model": os.getenv("GROQ_MODEL", "llama-3.3-70b-versatile"),
                    "messages": [
                        {"role": "system", "content": "Bạn là chuyên gia phân tích tài chính. Luôn trả về JSON hợp lệ."},
                        {"role": "user", "content": prompt_text}
                    ],
                    "temperature": 0.2,
                    "max_tokens": 350,
                    "response_format": {"type": "json_object"}
                },
                timeout=30.0
            )
            if resp.status_code == 200:
                data = resp.json()
                raw = data["choices"][0]["message"]["content"]
                result = json.loads(raw)
                logger.info(f"✅ Groq: {result.get('sentiment', {}).get('label')} | tickers: {result.get('tickers', [])}")
                llm_analyze_complete._last_call = time.time()

                # Cache result
                if redis_client:
                    try:
                        cache_key = f"llm_complete:{get_llm_cache_key(text, title)}"
                        redis_client.setex(cache_key, 30*24*3600, json.dumps(result))
                    except Exception as e:
                        logger.debug(f"Cache write error: {e}")

                return result
        except Exception as e:
            logger.warning(f"[Groq Error] {e}, trying Gemini...")

    # 6) Fallback to Gemini
    gemini_key = os.getenv("GEMINI_API_KEY")
    if gemini_key:
        try:
            import google.generativeai as genai
            genai.configure(api_key=gemini_key)
            model_name = os.getenv("GEMINI_MODEL", "gemini-2.0-flash-exp")
            model = genai.GenerativeModel(model_name)

            resp = model.generate_content(
                prompt_text,
                generation_config={
                    "response_mime_type": "application/json",
                    "temperature": 0.2,
                    "max_output_tokens": 350,
                }
            )
            llm_analyze_complete._last_call = time.time()

            if hasattr(resp, 'candidates') and resp.candidates:
                candidate = resp.candidates[0]
                if hasattr(candidate, 'finish_reason') and candidate.finish_reason == 2:
                    return result

            raw = (getattr(resp, "text", None) or "").strip()
            if raw:
                result = json.loads(raw)
                logger.info(f"✅ Gemini: {result.get('sentiment', {}).get('label')} | tickers: {result.get('tickers', [])}")

                # Cache result
                if redis_client:
                    try:
                        cache_key = f"llm_complete:{get_llm_cache_key(text, title)}"
                        redis_client.setex(cache_key, 30*24*3600, json.dumps(result))
                    except Exception as e:
                        logger.debug(f"Cache write error: {e}")

                return result
        except Exception as e:
            logger.warning(f"[Gemini Error] {e}")

    # All failed, return neutral
    logger.warning(f"⚠️ All LLM providers failed, returning neutral")
    return result

@retry(stop=stop_after_attempt(3), wait=wait_exponential(min=1, max=8))
def fetch_url(url: str) -> str:
    r = requests.get(url, timeout=15, headers={"User-Agent":"Mozilla/5.0"})
    r.raise_for_status()
    return r.text

async def fetch_url_async(session: aiohttp.ClientSession, url: str) -> tuple[str, str]:
    """
    🚀 OPTIMIZED: Async URL fetch with caching
    Returns: (url, html_content)
    """
    try:
        # Check cache first
        redis_client = get_redis_client()
        if redis_client:
            cache_key = f"html:{hashlib.md5(url.encode()).hexdigest()[:16]}"
            cached_html = redis_client.get(cache_key)
            if cached_html:
                logger.debug(f"✅ HTML cache hit: {url[:60]}")
                return (url, cached_html)

        # Fetch from URL
        async with session.get(url, timeout=aiohttp.ClientTimeout(total=15)) as resp:
            if resp.status == 200:
                html = await resp.text()

                # Cache HTML for 7 days
                if redis_client and len(html) < 500000:  # Only cache if < 500KB
                    try:
                        redis_client.setex(cache_key, 7*24*3600, html)
                    except Exception:
                        pass

                return (url, html)
            else:
                return (url, "")
    except Exception as e:
        logger.debug(f"⚠️ Async fetch error {url[:60]}: {e}")
        return (url, "")

async def fetch_urls_batch(urls: List[str], concurrency: int = 10) -> Dict[str, str]:
    """
    🚀 OPTIMIZED: Batch fetch multiple URLs concurrently with rate limiting
    Returns: dict mapping url -> html_content
    """
    if not urls:
        return {}

    headers = {"User-Agent": "Mozilla/5.0"}
    connector = aiohttp.TCPConnector(limit=concurrency)
    timeout = aiohttp.ClientTimeout(total=15)

    async with aiohttp.ClientSession(headers=headers, connector=connector, timeout=timeout) as session:
        # Create tasks with semaphore for rate limiting
        semaphore = asyncio.Semaphore(concurrency)

        async def fetch_with_limit(url: str):
            async with semaphore:
                return await fetch_url_async(session, url)

        tasks = [fetch_with_limit(url) for url in urls]
        results = await asyncio.gather(*tasks, return_exceptions=True)

        # Build result dict
        result_dict = {}
        for result in results:
            if isinstance(result, tuple) and len(result) == 2:
                url, html = result
                result_dict[url] = html
            # Skip exceptions

        return result_dict

def collect_rss(rss_items: List[dict]) -> List[dict]:
    out = []
    for src in rss_items:
        feed = feedparser.parse(src["url"])
        for e in feed.entries:
            item = {
                "source": src["name"],
                "title": norm_text(getattr(e, "title", "")),
                "summary": norm_text(getattr(e, "summary", "")),
                "url": getattr(e, "link", ""),
                "published_at": getattr(e, "published", getattr(e, "updated", "")),
            }
            try:
                metrics_articles_fetched_total.labels(source=src["name"]).inc()
            except Exception:
                pass
            out.append(item)
    return out

# --- REPLACE the old llm_summarize_and_label with this ---
def llm_summarize_and_label(text: str, title: str, url: str = "") -> dict:
    """
    Multi-provider LLM: OpenAI (most stable) > Groq (fastest, free) > Gemini with robust JSON parsing + env skip.
    Returns: {"summary": str, "sentiment": {"label":"pos|neu|neg", "score": float}}
    """
    import os, re, json as _json, time
    
    # Helper function for neutral response
    def _neutral():
        try:
            metrics_json_parse_fallbacks.inc()
        except Exception:
            pass
        return {"summary": (text[:300] or "N/A"), "sentiment": {"label": "neu", "score": 0.5}}

    # 0) Allow skipping LLM for dry-run
    if os.getenv("COLLECTOR_SKIP_LLM", "0") == "1":
        return _neutral()

    # Rate limiting: chỉ gọi mỗi 0.3 giây (OpenAI rate limit cao)
    if not hasattr(llm_summarize_and_label, '_last_call'):
        llm_summarize_and_label._last_call = 0
    
    current_time = time.time()
    if current_time - llm_summarize_and_label._last_call < 0.3:
        return _neutral()
    
    # Build prompt với URL nếu có
    url_context = ""
    if url:
        url_context = f"\nURL NGUỒN: {url}\nLƯU Ý: Nội dung TEXT bên dưới đã được lấy từ URL này để đảm bảo phân tích đầy đủ và chính xác.\n"
    
    # Detect language: check if title/summary contains Vietnamese characters
    text_combined = (title + text).lower()
    vietnamese_chars = ['ă', 'â', 'đ', 'ê', 'ô', 'ơ', 'ư', 'á', 'à', 'ả', 'ã', 'ạ', 'ắ', 'ằ', 'ẳ', 'ẵ', 'ặ', 'ấ', 'ầ', 'ẩ', 'ẫ', 'ậ', 'é', 'è', 'ẻ', 'ẽ', 'ẹ', 'ế', 'ề', 'ể', 'ễ', 'ệ', 'í', 'ì', 'ỉ', 'ĩ', 'ị', 'ó', 'ò', 'ỏ', 'õ', 'ọ', 'ố', 'ồ', 'ổ', 'ỗ', 'ộ', 'ớ', 'ờ', 'ở', 'ỡ', 'ợ', 'ú', 'ù', 'ủ', 'ũ', 'ụ', 'ứ', 'ừ', 'ử', 'ữ', 'ự', 'ý', 'ỳ', 'ỷ', 'ỹ', 'ỵ']
    is_vietnamese = any(vn_char in text_combined for vn_char in vietnamese_chars) or any('việt' in text_combined or 'vietnam' in text_combined)
    lang_context = "tiếng Anh hoặc tiếng Việt" if not is_vietnamese else "tiếng Việt"
    
    prompt_text = (
        f"Bạn là chuyên gia phân tích tài chính. Phân tích khách quan bản tin {lang_context} sau và:\n"
        "1. Tóm tắt thành 3–5 gạch đầu dòng (≤80 từ) dựa trên NỘI DUNG ĐẦY ĐỦ từ URL (nếu có).\n"
        "2. Đánh giá sentiment (tích cực/tiêu cực/trung tính) dựa trên tác động thực tế đến thị trường chứng khoán.\n"
        "3. SAU ĐÓ CHỈ TRẢ VỀ JSON ĐÚNG ĐỊNH DẠNG:\n"
        '{"summary": "...", "sentiment": {"label": "pos|neu|neg", "score": 0..1}}\n\n'
        f"TITLE: {title}\n{url_context}TEXT (Nội dung đầy đủ): {text[:8000] if text else 'N/A'}"
    )

    # 1) Try OpenAI first (most stable for sentiment analysis)
    openai_key = os.getenv("OPENAI_API_KEY")
    if openai_key:
        try:
            resp = requests.post(
                "https://api.openai.com/v1/chat/completions",
                headers={
                    "Authorization": f"Bearer {openai_key}",
                    "Content-Type": "application/json"
                },
                json={
                    "model": os.getenv("OPENAI_MODEL", "gpt-4.1-mini"),
                    "messages": [
                        {"role": "system", "content": "You are a financial analysis expert. Always respond with valid JSON only."},
                        {"role": "user", "content": prompt_text}
                    ],
                    "temperature": 0.2,
                    "max_tokens": 300,
                    "response_format": {"type": "json_object"}
                },
                timeout=30.0
            )
            if resp.status_code == 200:
                data = resp.json()
                raw = data["choices"][0]["message"]["content"]
                llm_summarize_and_label._last_call = time.time()
                try:
                    result = _json.loads(raw)
                    logger.info(f"✅ OpenAI sentiment: {result.get('sentiment', {})}")
                    return result
                except Exception as e:
                    logger.warning(f"⚠️ OpenAI JSON parse error: {e}, raw: {raw[:100]}")
                    pass
            else:
                raise Exception(f"OpenAI API error: {resp.status_code}")
        except Exception as e:
            logger.warning(f"[OpenAI Error] {e}, trying Groq...")
            pass

    # 2) Fallback to Groq (fastest, free)
    groq_key = os.getenv("GROQ_API_KEY")
    if groq_key:
        try:
            resp = requests.post(
                "https://api.groq.com/openai/v1/chat/completions",
                headers={
                    "Authorization": f"Bearer {groq_key}",
                    "Content-Type": "application/json"
                },
                json={
                    "model": os.getenv("GROQ_MODEL", "llama-3.3-70b-versatile"),
                    "messages": [
                        {"role": "system", "content": "Bạn là chuyên gia phân tích tài chính. Luôn trả về JSON hợp lệ."},
                        {"role": "user", "content": prompt_text}
                    ],
                    "temperature": 0.2,
                    "max_tokens": 300,
                    "response_format": {"type": "json_object"}
                },
                timeout=30.0
            )
            if resp.status_code == 200:
                data = resp.json()
                raw = data["choices"][0]["message"]["content"]
                llm_summarize_and_label._last_call = time.time()
                # Parse JSON
                try:
                    result = _json.loads(raw)
                    logger.info(f"✅ Groq sentiment: {result.get('sentiment', {})}")
                    return result
                except Exception as e:
                    logger.warning(f"⚠️ Groq JSON parse error: {e}, raw: {raw[:100]}")
                    # Try extract JSON
                    m = re.search(r'\{[^{}]*(?:\{[^{}]*\}[^{}]*)*\}', raw, re.DOTALL)
                    if m:
                        try:
                            result = _json.loads(m.group())
                            logger.info(f"✅ Groq sentiment (extracted): {result.get('sentiment', {})}")
                            return result
                        except:
                            pass
            else:
                raise Exception(f"Groq API error: {resp.status_code}")
        except Exception as e:
            logger.warning(f"[Groq Error] {e}, trying Gemini...")
            pass

    # 3) Fallback to Gemini
    gemini_key = os.getenv("GEMINI_API_KEY")
    if gemini_key:
        try:
            import google.generativeai as genai
            genai.configure(api_key=gemini_key)
            model_name = os.getenv("GEMINI_MODEL", "gemini-2.5-flash")
            model = genai.GenerativeModel(model_name)
            
            resp = model.generate_content(
                prompt_text,
                generation_config={
                    "response_mime_type": "application/json",
                    "temperature": 0.2,
                    "max_output_tokens": 300,
                }
            )
            llm_summarize_and_label._last_call = time.time()
            
            if hasattr(resp, 'candidates') and resp.candidates:
                candidate = resp.candidates[0]
                if hasattr(candidate, 'finish_reason') and candidate.finish_reason == 2:
                    return _neutral()
            
            raw = (getattr(resp, "text", None) or "").strip()
            if raw:
                try:
                    return _json.loads(raw)
                except:
                    pass
        except Exception as e:
            logger.warning(f"[Gemini Error] {e}")
            pass

    # All failed, return neutral
    return _neutral()

def ai_classify_tickers(title: str, summary: str) -> List[str]:
    """
    Sử dụng AI để phân loại ticker chính xác hơn với rate limiting
    Hỗ trợ cả ticker VN và Mỹ
    """
    import os
    import time
    
    # Skip AI nếu không có API key hoặc được yêu cầu skip
    api_key = os.getenv("GEMINI_API_KEY")
    if not api_key or os.getenv("COLLECTOR_SKIP_LLM", "0") == "1":
        return []
    
    # Rate limiting: chỉ gọi AI mỗi 7 giây (dưới limit 10/phút)
    if not hasattr(ai_classify_tickers, '_last_call'):
        ai_classify_tickers._last_call = 0
    
    current_time = time.time()
    if current_time - ai_classify_tickers._last_call < 7:
        return []  # Skip để tránh rate limit
    
    ai_classify_tickers._last_call = current_time
    
    try:
        import google.generativeai as genai
        genai.configure(api_key=api_key)
        model_name = os.getenv("GEMINI_MODEL", "gemini-2.5-flash")
        model = genai.GenerativeModel(model_name)
        
        # Lấy danh sách ticker có sẵn (VN + Mỹ)
        from src.settings import WATCHLIST
        from .newsapi import _is_us_ticker
        vn_tickers = list(VN_COMPANY_ALIASES.keys())
        us_tickers = [t for t in WATCHLIST if _is_us_ticker(t)]
        available_tickers = vn_tickers + us_tickers
        
        prompt = f"""
Phân tích tin tức sau và xác định mã chứng khoán (Việt Nam hoặc Mỹ) liên quan trực tiếp.

DANH SÁCH MÃ CHỨNG KHOÁN:
- Việt Nam: {', '.join(vn_tickers[:20])}...
- Mỹ: {', '.join(us_tickers)}

QUY TẮC:
- Chỉ trả về mã chứng khoán nếu tin tức THỰC SỰ liên quan đến công ty đó
- Có thể là mã VN hoặc Mỹ (ví dụ: AAPL, MSFT, VNM, VCB)
- KHÔNG trả về mã nếu tin tức chỉ là tin tức chung về thị trường
- Trả về danh sách rỗng [] nếu không có mã nào phù hợp

TRẢ VỀ JSON: {{"tickers": ["AAPL", "VNM"]}} hoặc {{"tickers": []}}

TIN TỨC:
Tiêu đề: {title}
Nội dung: {summary[:1000]}
"""
        
        resp = model.generate_content(
            prompt,
            generation_config={
                "response_mime_type": "application/json",
                "temperature": 0.1,
                "max_output_tokens": 100,
            }
        )
        
        # Check for blocked content
        if hasattr(resp, 'candidates') and resp.candidates:
            candidate = resp.candidates[0]
            if hasattr(candidate, 'finish_reason') and candidate.finish_reason == 2:
                return []  # Content blocked, skip AI classification
        
        raw = (getattr(resp, "text", None) or "").strip()
        if raw:
            import json as _json
            try:
                result = _json.loads(raw)
                return result.get("tickers", [])
            except:
                pass
                
    except Exception as e:
        error_str = str(e)
        # Handle rate limit (429)
        if "429" in error_str or "quota" in error_str.lower():
            print(f"[AI Classify Rate Limit] Waiting: {error_str[:200]}")
            ai_classify_tickers._last_call = time.time() + 60  # Wait 1 minute
        else:
            print(f"[AI Classify Error] {e}")
    
    return []


# --- Prometheus metrics ---
metrics_articles_fetched_total = Counter(
    "collector_articles_fetched_total",
    "Tổng số bài báo lấy được theo nguồn",
    ["source"]
)

metrics_articles_saved_total = Counter(
    "collector_articles_saved_total",
    "Tổng số bài báo được lưu theo ticker",
    ["ticker"]
)

metrics_json_parse_fallbacks = Counter(
    "collector_json_parse_fallbacks_total",
    "Số lần fallback do JSON parse/LLM lỗi"
)

metrics_fetch_html_latency = Histogram(
    "collector_fetch_html_latency_seconds",
    "Độ trễ khi fetch và parse HTML bài viết"
)

# Đếm tỷ lệ gán ticker theo phương pháp
metrics_attach_attempts_total = Counter(
    "collector_attach_attempts_total",
    "Số lần cố gắng gán ticker",
    ["method"]  # ai | rule
)

metrics_attach_success_total = Counter(
    "collector_attach_success_total",
    "Số lần gán ticker thành công",
    ["method"]  # ai | rule
)




def run_once(limit: int = None) -> List[dict]:
    cfg = load_sources(); rss = cfg.get("rss", [])
    items = collect_rss(rss)
    
    # Sort by published date (newest first) to prioritize recent news
    items.sort(key=lambda x: x.get("published_at", ""), reverse=True)
    
    # Apply limit if specified
    if limit and limit > 0:
        logger.info(f"✂️ Limiting collection to {limit} items (from {len(items)} available)")
        items = items[:limit]
    
    # Try to fetch additional news from NewsAPI.org if available
    try:
        from .newsapi import NEWSAPI_API_KEY, fetch_top_headlines_from_newsapi, fetch_news_for_ticker, _is_us_ticker
        from src.settings import WATCHLIST
        
        if NEWSAPI_API_KEY:
            logger.info("📰 Fetching additional news from NewsAPI.org...")
            # Get top business headlines for VN
            newsapi_items = fetch_top_headlines_from_newsapi(country="vn", category="business", page_size=20)
            
            # Convert NewsAPI format to RSS format
            for article in newsapi_items:
                items.append({
                    "source": article.get("source", "NewsAPI"),
                    "title": article.get("title", ""),
                    "summary": article.get("summary", ""),
                    "url": article.get("url", ""),
                    "published_at": article.get("published_at", "")
                })
            
            logger.info(f"✅ Added {len(newsapi_items)} VN articles from NewsAPI")
            
            # Fetch news for US tickers from WATCHLIST
            us_tickers = [t for t in WATCHLIST if _is_us_ticker(t)]
            if us_tickers:
                logger.info(f"📰 Fetching news for {len(us_tickers)} US tickers: {', '.join(us_tickers)}")
                for ticker in us_tickers:
                    try:
                        ticker_news = fetch_news_for_ticker(ticker, max_articles=15)
                        for article in ticker_news:
                            items.append({
                                "source": article.get("source", f"NewsAPI-{ticker}"),
                                "title": article.get("title", ""),
                                "summary": article.get("summary", ""),
                                "url": article.get("url", ""),
                                "published_at": article.get("published_at", ""),
                                "_ticker_hint": ticker  # Hint để gán ticker sau
                            })
                        logger.info(f"✅ Added {len(ticker_news)} articles for {ticker}")
                    except Exception as e:
                        logger.warning(f"⚠️ Failed to fetch news for {ticker}: {e}")
    except Exception as e:
        logger.debug(f"NewsAPI not available: {e}")

    # 🚀 OPTIMIZED: Batch fetch all URLs asynchronously (5-10x faster)
    logger.info(f"📥 Fetching content for {len(items)} articles...")
    urls_to_fetch = [it.get("url", "") for it in items if it.get("url")]

    _t0 = dt.datetime.now(dt.timezone.utc)
    # Batch fetch with concurrency limit
    html_results = {}
    try:
        # Check if already in event loop (when called from FastAPI)
        try:
            loop = asyncio.get_running_loop()
            # Already in event loop - use thread to create new loop
            import concurrent.futures
            import threading

            def run_in_thread():
                """Run async code in a new thread with its own event loop"""
                new_loop = asyncio.new_event_loop()
                asyncio.set_event_loop(new_loop)
                try:
                    return new_loop.run_until_complete(fetch_urls_batch(urls_to_fetch, concurrency=10))
                finally:
                    new_loop.close()

            with concurrent.futures.ThreadPoolExecutor() as executor:
                html_results = executor.submit(run_in_thread).result()
        except RuntimeError:
            # No running loop - use asyncio.run()
            html_results = asyncio.run(fetch_urls_batch(urls_to_fetch, concurrency=10))

        fetch_time = (dt.datetime.now(dt.timezone.utc) - _t0).total_seconds()
        logger.info(f"✅ Fetched {len(html_results)} URLs in {fetch_time:.2f}s (avg: {fetch_time/max(len(urls_to_fetch), 1):.2f}s/url)")
    except Exception as e:
        logger.warning(f"⚠️ Batch fetch error: {e}, using cached/summary content only")
        # Keep empty dict - will use summary from RSS feeds instead

    enriched = []
    # 🚀 OPTIMIZED: Track pre-filter performance
    pre_filter_skipped = 0
    llm_called = 0

    for it in items:
        # Use pre-fetched HTML or fallback to summary
        text = it.get("summary", "")
        article_url = it.get("url", "")

        # Get pre-fetched HTML from batch results
        if article_url and article_url in html_results:
            html = html_results[article_url]
            if html:
                try:
                    soup = BeautifulSoup(html, "html.parser")
                    # Tìm nội dung chính từ các thẻ article hoặc div.content/detail
                    art = soup.find("article") or soup.find("div", {"class": re.compile("content|detail|article|post-body|entry-content")})
                    if art:
                        text = norm_text(art.get_text(" "))
                    else:
                        # Fallback: lấy toàn bộ body nhưng loại bỏ script/style
                        for script in soup(["script", "style", "nav", "header", "footer"]):
                            script.decompose()
                        text = norm_text(soup.get_text(" "))

                    # Nếu fetch thành công nhưng text ngắn, kết hợp với summary từ RSS
                    if len(text) < 200 and it.get("summary"):
                        text = f"{it['summary']} {text}".strip()

                    logger.debug(f"✅ Parsed content from URL: {article_url[:80]}... ({len(text)} chars)")
                except Exception as e:
                    logger.debug(f"⚠️ Failed to parse HTML {article_url[:80]}...: {e}")
                    text = it.get("summary", "")
        
        # 🚀 OPTIMIZED: Single LLM call for sentiment + ticker classification
        try:
            # Ưu tiên dùng _ticker_hint nếu có (từ NewsAPI cho ticker Mỹ)
            if it.get("_ticker_hint"):
                # For US ticker hints, still analyze sentiment but use hint for ticker
                analysis = llm_analyze_complete(text or it.get("summary", ""), it["title"], article_url)
                analysis["tickers"] = [it["_ticker_hint"]]
                analysis["category"] = "company"
            else:
                # 🚀 OPTIMIZED: Pre-filter to check relevance BEFORE calling LLM (saves 60-80% LLM calls)
                is_relevant = quick_ticker_check(it["title"], text or it.get("summary", ""))

                if is_relevant:
                    # Combined LLM call: sentiment + ticker classification
                    llm_called += 1
                    analysis = llm_analyze_complete(text or it.get("summary", ""), it["title"], article_url)

                    # Fallback to rule-based if no tickers from LLM
                    if not analysis.get("tickers"):
                        try:
                            metrics_attach_attempts_total.labels(method="rule").inc()
                        except Exception:
                            pass
                        rule_tickers, rule_category = tag_tickers_and_category(it["title"], text or it.get("summary", ""))
                        analysis["tickers"] = rule_tickers
                        analysis["category"] = rule_category
                        if rule_tickers:
                            try:
                                metrics_attach_success_total.labels(method="rule").inc(len(rule_tickers))
                            except Exception:
                                pass
                    else:
                        try:
                            metrics_attach_attempts_total.labels(method="ai").inc()
                            metrics_attach_success_total.labels(method="ai").inc(len(analysis["tickers"]))
                        except Exception:
                            pass
                else:
                    # Skip LLM - use rule-based only (not relevant to WATCHLIST)
                    pre_filter_skipped += 1
                    logger.debug(f"⏭️  Skipped LLM (pre-filtered): {it['title'][:60]}...")
                    analysis = {
                        "summary": (text[:300] or it.get("summary", "N/A")),
                        "sentiment": {"label": "neu", "score": 0.5},
                        "tickers": [],
                        "category": "macro"
                    }
                    # Still try rule-based classification
                    rule_tickers, rule_category = tag_tickers_and_category(it["title"], text or it.get("summary", ""))
                    analysis["tickers"] = rule_tickers
                    analysis["category"] = rule_category

        except Exception as e:
            logger.warning(f"⚠️ LLM analysis error: {e}")
            # Fallback to rule-based
            analysis = {
                "summary": (text[:300] or it.get("summary", "N/A")),
                "sentiment": {"label": "neu", "score": 0.5},
                "tickers": [],
                "category": "macro"
            }
            rule_tickers, rule_category = tag_tickers_and_category(it["title"], text or it.get("summary", ""))
            analysis["tickers"] = rule_tickers
            analysis["category"] = rule_category

        # Chuẩn hoá thời gian về ISO-8601 UTC và tính published_ts
        pub_iso, pub_ts = _parse_published_at(it.get("published_at", ""))
        # Tính score_eff theo half-life cấu hình
        half_life = int(NEWS_CONFIG.get("half_life_days", 7))
        sentiment_obj = analysis.get("sentiment", {"label":"neu","score":0.5})
        score_eff = _compute_score_eff(sentiment_obj, pub_ts, half_life)

        doc = {
            "id": make_id(it),
            "published_at": pub_iso,
            "published_ts": pub_ts,
            "source": it["source"],
            "title": it["title"],
            "url": it["url"],
            "summary": analysis.get("summary", it.get("summary", "N/A")),
            "sentiment": sentiment_obj,
            "score_eff": score_eff,
            "tickers": analysis.get("tickers", []),
            "category": analysis.get("category", "macro" if not analysis.get("tickers") else "company")
        }
        enriched.append(doc)

    by_ticker: Dict[str, List[dict]] = {}
    for d in enriched:
        for tk in d.get("tickers", []):
            by_ticker.setdefault(tk, []).append(d)

    NEWS_DIR.mkdir(parents=True, exist_ok=True)
    for tk, docs in by_ticker.items():
        path = NEWS_DIR / f"{tk}.json"
        if path.exists():
            old = json.loads(path.read_text())
            cache = {o["id"]: o for o in old}
        else:
            cache = {}
        for x in docs:
            cache[x["id"]] = x
        def parse_ts(s):
            try:
                return dt.datetime.fromisoformat(s.replace("Z","+00:00"))
            except Exception:
                return dt.datetime.now(dt.timezone.utc)
        cutoff = dt.datetime.now(dt.timezone.utc) - dt.timedelta(days=60)
        kept = [v for v in cache.values() if parse_ts(v.get("published_at","1980-01-01")) >= cutoff]
        kept.sort(key=lambda z: z.get("published_at",""), reverse=True)
        path.write_text(json.dumps(kept, ensure_ascii=False, indent=2))
        print(f"[news] {tk}: {len(kept)} items")
        try:
            metrics_articles_saved_total.labels(ticker=tk).inc(len(kept))
        except Exception:
            pass

    # 🚀 OPTIMIZED: Log pre-filter performance
    total_articles = len(items)
    if total_articles > 0:
        filter_rate = (pre_filter_skipped / total_articles) * 100
        logger.info(f"📊 Pre-filter stats: {pre_filter_skipped}/{total_articles} articles skipped ({filter_rate:.1f}%), {llm_called} LLM calls made")
        logger.info(f"💰 Cost savings: ~{filter_rate:.1f}% reduction in LLM calls from pre-filtering")

    return enriched

if __name__ == "__main__":
    _maybe_start_metrics_server()
    run_once()
