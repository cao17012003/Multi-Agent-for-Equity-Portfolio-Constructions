"""
Enhanced LLM Integration for Real Agent Analysis
- Retry với exponential backoff
- Cache đơn giản (dict in-memory)
- Gemini 2.5-pro làm chính, OpenAI làm dự phòng
- Error handling: fail 3 lần mới trả về HOLD
"""

import asyncio
import hashlib
import json
import logging
import os
import time
from typing import Any, Dict, Optional

import httpx

# Try to import google.generativeai for Gemini SDK
try:
    import google.generativeai as genai

    GEMINI_SDK_AVAILABLE = True
except ImportError:
    GEMINI_SDK_AVAILABLE = False

from src.settings import GEMINI_API_KEY, LLM_PROVIDER, OPENAI_API_KEY

GROQ_API_KEY = os.getenv("GROQ_API_KEY")

logger = logging.getLogger(__name__)


class LLMClient:
    """Enhanced LLM client with retry, cache, and proper error handling"""

    def __init__(self):
        self.openai_key = OPENAI_API_KEY
        self.gemini_key = GEMINI_API_KEY
        self.provider = LLM_PROVIDER or "gemini"  # Default to Gemini

        # Cache (simple dict in-memory)
        self.cache: Dict[str, Dict[str, Any]] = {}
        self.cache_ttl = 3600  # 1 hour

        # Optional Redis cache
        self.redis = None
        self.redis_ttl = int(os.getenv("LLM_CACHE_TTL", "3600"))
        try:
            redis_url = os.getenv("REDIS_URL")
            if redis_url:
                import redis  # type: ignore

                self.redis = redis.Redis.from_url(redis_url, decode_responses=True)
                # probe
                self.redis.ping()
                logger.info("✅ Redis cache enabled for LLM responses")
        except Exception as e:
            self.redis = None
            logger.warning(f"⚠️ Redis cache disabled: {e}")

        # Metrics
        self.metrics = {
            "total_calls": 0,
            "cache_hits": 0,
            "fallbacks": 0,
            "total_latency_ms": 0.0,
        }

        # Initialize Gemini SDK if available
        if GEMINI_SDK_AVAILABLE and self.gemini_key:
            try:
                genai.configure(api_key=self.gemini_key)
                model_name = os.getenv("GEMINI_MODEL", "gemini-2.5-pro")
                self.gemini_model = genai.GenerativeModel(model_name)
                logger.info(f"✅ Gemini SDK initialized ({model_name})")
            except Exception as e:
                logger.warning(f"⚠️ Gemini SDK init failed: {e}")
                self.gemini_model = None
        else:
            self.gemini_model = None

    def _get_cache_key(self, prompt: str) -> str:
        """Generate cache key from prompt"""
        return hashlib.md5(prompt.encode()).hexdigest()

    def _get_from_cache(self, cache_key: str) -> Optional[Dict[str, Any]]:
        """Get response from cache if valid"""
        # Prefer Redis if available
        if self.redis is not None:
            try:
                raw = self.redis.get(f"llm_cache:{cache_key}")
                if raw:
                    self.metrics["cache_hits"] += 1
                    return json.loads(raw)
            except Exception:
                pass

        if cache_key in self.cache:
            cached = self.cache[cache_key]
            if time.time() - cached["timestamp"] < self.cache_ttl:
                logger.debug(f"📦 Cache hit for prompt hash: {cache_key[:8]}...")
                self.metrics["cache_hits"] += 1
                return cached["response"]
            else:
                # Expired
                del self.cache[cache_key]
        return None

    def _save_to_cache(self, cache_key: str, response: Dict[str, Any]):
        """Save response to cache"""
        self.cache[cache_key] = {"response": response, "timestamp": time.time()}
        if self.redis is not None:
            try:
                self.redis.setex(
                    f"llm_cache:{cache_key}", self.redis_ttl, json.dumps(response)
                )
            except Exception:
                pass

    async def _retry_with_backoff(
        self, func, max_retries: int = 3, base_delay: float = 1.0
    ):
        """Retry function with exponential backoff"""
        for attempt in range(max_retries):
            try:
                result = await func()
                if result and result != self._get_fallback_response():
                    return result
                # If result is fallback, retry
                if attempt < max_retries - 1:
                    delay = base_delay * (2**attempt)
                    logger.warning(
                        f"⚠️ Retry attempt {attempt + 1}/{max_retries} after {delay:.1f}s"
                    )
                    await asyncio.sleep(delay)
            except Exception as e:
                if attempt < max_retries - 1:
                    delay = base_delay * (2**attempt)
                    logger.warning(
                        f"⚠️ Error on attempt {attempt + 1}/{max_retries}: {e}. Retry after {delay:.1f}s"
                    )
                    await asyncio.sleep(delay)
                else:
                    logger.error(f"❌ All {max_retries} retries failed: {e}")

        # All retries failed
        logger.error(f"❌ Failed after {max_retries} retries, returning fallback")
        return self._get_fallback_response()

    async def analyze_with_gemini(
        self, prompt: str, model: str = None
    ) -> Dict[str, Any]:
        """Analyze using Google Gemini API (SDK preferred)"""
        if not self.gemini_key:
            logger.error("❌ Gemini API key not found")
            return self._get_fallback_response()

        # Get model name from env or use default
        if model is None:
            model = os.getenv("GEMINI_MODEL", "gemini-2.5-pro")

        # Try SDK first (preferred method)
        if GEMINI_SDK_AVAILABLE and self.gemini_model:
            try:

                async def _call_sdk():
                    # Run SDK call in executor (it's sync)
                    loop = asyncio.get_event_loop()
                    result = await loop.run_in_executor(
                        None,
                        lambda: self.gemini_model.generate_content(
                            prompt,
                            generation_config={
                                "temperature": 0.1,
                                "max_output_tokens": 2000,
                                "response_mime_type": "application/json",
                            },
                        ),
                    )

                    # Check for blocked content
                    if hasattr(result, "candidates") and result.candidates:
                        candidate = result.candidates[0]
                        if (
                            hasattr(candidate, "finish_reason")
                            and candidate.finish_reason == 2
                        ):
                            logger.warning(
                                "⚠️ Gemini: Content blocked (finish_reason=2)"
                            )
                            return self._get_fallback_response()

                    raw = getattr(result, "text", "") or ""
                    if raw:
                        return self._parse_json_response(raw)
                    return self._get_fallback_response()

                return await self._retry_with_backoff(_call_sdk)
            except Exception as e:
                logger.warning(f"⚠️ Gemini SDK failed, trying REST API: {e}")

        # Fallback to REST API
        try:

            async def _call_rest():
                async with httpx.AsyncClient() as client:
                    response = await client.post(
                        f"https://generativelanguage.googleapis.com/v1beta/models/{model}:generateContent",
                        headers={"Content-Type": "application/json"},
                        params={"key": self.gemini_key},
                        json={
                            "contents": [
                                {
                                    "parts": [
                                        {
                                            "text": f"You are a financial analysis expert. Always respond with valid JSON only.\n\n{prompt}"
                                        }
                                    ]
                                }
                            ],
                            "generationConfig": {
                                "temperature": 0.1,
                                "maxOutputTokens": 2000,
                                "responseMimeType": "application/json",
                            },
                        },
                        timeout=60.0,
                    )

                    if response.status_code == 200:
                        result = response.json()
                        if "candidates" in result and len(result["candidates"]) > 0:
                            candidate = result["candidates"][0]
                            # Check for blocked content
                            if (
                                "finishReason" in candidate
                                and candidate["finishReason"] == 2
                            ):
                                logger.warning("⚠️ Gemini: Content blocked")
                                return self._get_fallback_response()

                            content = candidate["content"]["parts"][0]["text"]
                            return self._parse_json_response(content)
                        else:
                            logger.error("❌ Gemini API: No candidates in response")
                            return self._get_fallback_response()
                    elif response.status_code == 429:
                        logger.warning("⚠️ Gemini API: Rate limit exceeded")
                        raise Exception("Rate limit exceeded")
                    else:
                        logger.error(
                            f"❌ Gemini API error: {response.status_code} - {response.text}"
                        )
                        return self._get_fallback_response()

            return await self._retry_with_backoff(_call_rest)
        except Exception as e:
            logger.error(f"❌ Gemini API error: {e}")
            return self._get_fallback_response()

    async def analyze_with_openai(
        self, prompt: str, model: str = "gpt-4o"
    ) -> Dict[str, Any]:
        """Analyze using OpenAI API (fallback)"""
        if not self.openai_key:
            logger.error("❌ OpenAI API key not found")
            return self._get_fallback_response()

        async def _call_openai():
            async with httpx.AsyncClient() as client:
                response = await client.post(
                    "https://api.openai.com/v1/chat/completions",
                    headers={
                        "Authorization": f"Bearer {self.openai_key}",
                        "Content-Type": "application/json",
                    },
                    json={
                        "model": model,
                        "messages": [
                            {
                                "role": "system",
                                "content": "You are a financial analysis expert. Always respond with valid JSON only.",
                            },
                            {"role": "user", "content": prompt},
                        ],
                        "temperature": 0.1,
                        "max_tokens": 2000,
                        "response_format": {"type": "json_object"},
                    },
                    timeout=60.0,
                )

                if response.status_code == 200:
                    result = response.json()
                    content = result["choices"][0]["message"]["content"]
                    return self._parse_json_response(content)
                elif response.status_code == 429:
                    logger.warning("⚠️ OpenAI API: Rate limit exceeded")
                    raise Exception("Rate limit exceeded")
                else:
                    logger.error(f"❌ OpenAI API error: {response.status_code}")
                    return self._get_fallback_response()

        return await self._retry_with_backoff(_call_openai)

    async def analyze_with_groq(
        self, prompt: str, model: str = "llama-3.3-70b-versatile"
    ) -> Dict[str, Any]:
        """Analyze using Groq API (fast, free tier available)"""
        groq_key = GROQ_API_KEY or os.getenv("GROQ_API_KEY")
        if not groq_key:
            logger.error("❌ Groq API key not found")
            return self._get_fallback_response()

        async def _call_groq():
            async with httpx.AsyncClient() as client:
                response = await client.post(
                    "https://api.groq.com/openai/v1/chat/completions",
                    headers={
                        "Authorization": f"Bearer {groq_key}",
                        "Content-Type": "application/json",
                    },
                    json={
                        "model": model,
                        "messages": [
                            {
                                "role": "system",
                                "content": "You are a financial analysis expert. Always respond with valid JSON only.",
                            },
                            {"role": "user", "content": prompt},
                        ],
                        "temperature": 0.2,
                        "max_tokens": 2000,
                        "response_format": {"type": "json_object"},
                    },
                    timeout=30.0,
                )

                if response.status_code == 200:
                    result = response.json()
                    content = result["choices"][0]["message"]["content"]
                    return self._parse_json_response(content)
                elif response.status_code == 429:
                    logger.warning("⚠️ Groq API: Rate limit exceeded")
                    raise Exception("Rate limit exceeded")
                else:
                    logger.error(f"❌ Groq API error: {response.status_code}")
                    return self._get_fallback_response()

        return await self._retry_with_backoff(_call_groq)

    async def analyze(self, prompt: str) -> Dict[str, Any]:
        """Main analysis method: Gemini 2.5-pro chính, OpenAI dự phòng"""
        start_time = time.time()
        self.metrics["total_calls"] += 1
        # Check cache first
        cache_key = self._get_cache_key(prompt)
        cached_response = self._get_from_cache(cache_key)
        if cached_response:
            return cached_response

        # Try Gemini 2.5-pro first (primary)
        if self.gemini_key:
            model_name = os.getenv("GEMINI_MODEL", "gemini-2.5-pro")
            logger.info(f"🤖 Using Gemini {model_name} (primary)")
            result = await self.analyze_with_gemini(prompt, model=model_name)

            # If not fallback, cache and return
            if result and result != self._get_fallback_response():
                self._save_to_cache(cache_key, result)
                self.metrics["total_latency_ms"] += (time.time() - start_time) * 1000
                return result

            logger.warning("⚠️ Gemini failed, trying OpenAI as fallback")

        # Fallback to OpenAI
        if self.openai_key:
            logger.info("🤖 Using OpenAI (fallback)")
            result = await self.analyze_with_openai(prompt)

            if result and result != self._get_fallback_response():
                self._save_to_cache(cache_key, result)
                self.metrics["total_latency_ms"] += (time.time() - start_time) * 1000
                return result

        # Fallback to Groq
        groq_key = GROQ_API_KEY or os.getenv("GROQ_API_KEY")
        if groq_key:
            logger.info("🤖 Using Groq (fallback)")
            result = await self.analyze_with_groq(prompt)

            if result and result != self._get_fallback_response():
                self._save_to_cache(cache_key, result)
                self.metrics["total_latency_ms"] += (time.time() - start_time) * 1000
                return result

        # All failed, return fallback
        logger.error("❌ All LLM providers failed, returning fallback")
        self.metrics["fallbacks"] += 1
        self.metrics["total_latency_ms"] += (time.time() - start_time) * 1000
        return self._get_fallback_response()

    def get_metrics(self) -> Dict[str, Any]:
        """Expose simple metrics for logging/monitoring."""
        calls = max(1, self.metrics["total_calls"])  # avoid div by zero
        avg_latency_ms = self.metrics["total_latency_ms"] / calls
        cache_hit_rate = self.metrics["cache_hits"] / calls
        fallback_rate = self.metrics["fallbacks"] / calls
        return {
            "total_calls": self.metrics["total_calls"],
            "cache_hits": self.metrics["cache_hits"],
            "fallbacks": self.metrics["fallbacks"],
            "avg_latency_ms": round(avg_latency_ms, 2),
            "cache_hit_rate": round(cache_hit_rate, 3),
            "fallback_rate": round(fallback_rate, 3),
            "provider": self.provider,
            "redis_cache": bool(self.redis is not None),
        }

    def _parse_json_response(self, content: str) -> Dict[str, Any]:
        """Parse JSON response from LLM"""
        if not content:
            return self._get_fallback_response()

        try:
            # Try direct JSON parsing
            return json.loads(content)
        except json.JSONDecodeError:
            try:
                # Try to extract JSON from text (remove markdown, etc.)
                import re

                # Remove markdown code blocks
                content = re.sub(r"```json\s*", "", content)
                content = re.sub(r"```\s*", "", content)
                content = content.strip()

                # Try parsing again
                return json.loads(content)
            except json.JSONDecodeError:
                try:
                    # Try to extract first JSON object
                    json_match = re.search(
                        r"\{[^{}]*(?:\{[^{}]*\}[^{}]*)*\}", content, re.DOTALL
                    )
                    if json_match:
                        return json.loads(json_match.group())
                except:
                    pass

        logger.warning(f"⚠️ Could not parse JSON from response (length: {len(content)})")
        return self._get_fallback_response()

    def _get_fallback_response(self) -> Dict[str, Any]:
        """Fallback response when LLM fails after 3 retries"""
        return {
            "action": "HOLD",
            "confidence": 0.3,
            "target_weight": 0.0,
            "reasoning": "Không đủ dữ liệu để phân tích - LLM không phản hồi sau 3 lần thử",
            "risk_level": "MEDIUM",
        }

    async def generate_text(self, prompt: str) -> str:
        """Generate text response (not JSON) - for Q&A use cases"""
        if not self.gemini_key and not self.openai_key:
            return "Xin lỗi, không thể kết nối đến dịch vụ AI."

        # Try Gemini first
        if self.gemini_key:
            model = os.getenv("GEMINI_MODEL", "gemini-2.5-pro")
            try:
                if GEMINI_SDK_AVAILABLE and self.gemini_model:
                    loop = asyncio.get_event_loop()
                    result = await loop.run_in_executor(
                        None,
                        lambda: self.gemini_model.generate_content(
                            prompt,
                            generation_config={
                                "temperature": 0.3,
                                "max_output_tokens": 1000,
                            },
                        ),
                    )
                    if hasattr(result, "text") and result.text:
                        return result.text.strip()
                else:
                    # REST API
                    async with httpx.AsyncClient() as client:
                        response = await client.post(
                            f"https://generativelanguage.googleapis.com/v1beta/models/{model}:generateContent",
                            headers={"Content-Type": "application/json"},
                            params={"key": self.gemini_key},
                            json={
                                "contents": [{"parts": [{"text": prompt}]}],
                                "generationConfig": {
                                    "temperature": 0.3,
                                    "maxOutputTokens": 1000,
                                },
                            },
                            timeout=60.0,
                        )
                        if response.status_code == 200:
                            result = response.json()
                            if "candidates" in result and len(result["candidates"]) > 0:
                                content = result["candidates"][0]["content"]["parts"][
                                    0
                                ]["text"]
                                return content.strip()
            except Exception as e:
                logger.warning(f"⚠️ Gemini text generation failed: {e}")

        # Fallback to OpenAI
        if self.openai_key:
            try:
                async with httpx.AsyncClient() as client:
                    response = await client.post(
                        "https://api.openai.com/v1/chat/completions",
                        headers={
                            "Authorization": f"Bearer {self.openai_key}",
                            "Content-Type": "application/json",
                        },
                        json={
                            "model": os.getenv("OPENAI_MODEL", "gpt-4o-mini"),
                            "messages": [{"role": "user", "content": prompt}],
                            "temperature": 0.3,
                            "max_tokens": 1000,
                        },
                        timeout=60.0,
                    )
                    if response.status_code == 200:
                        result = response.json()
                        content = result["choices"][0]["message"]["content"]
                        return content.strip()
            except Exception as e:
                logger.warning(f"⚠️ OpenAI text generation failed: {e}")

        return "Xin lỗi, không thể tạo câu trả lời."


# Global LLM client instance
llm_client = LLMClient()
