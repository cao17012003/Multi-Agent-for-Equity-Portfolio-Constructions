#!/bin/bash
# Quick setup script for real news data collection

set -e  # Exit on error

echo "========================================"
echo "  REAL NEWS DATA - QUICK SETUP"
echo "========================================"
echo ""

# Step 1: Check API key
echo "🔑 Step 1: Checking API keys..."
if [ -z "$GROQ_API_KEY" ] && [ -z "$OPENAI_API_KEY" ] && [ -z "$GEMINI_API_KEY" ]; then
    echo "❌ No LLM API key found!"
    echo ""
    echo "Please set at least ONE of these:"
    echo ""
    echo "👉 GROQ (FREE, RECOMMENDED):"
    echo "   1. Visit: https://console.groq.com/keys"
    echo "   2. Sign up (free, no credit card)"
    echo "   3. Create API key"
    echo "   4. Run: export GROQ_API_KEY='gsk_your_key'"
    echo ""
    echo "Or use OpenAI/Gemini:"
    echo "   export OPENAI_API_KEY='sk_...'"
    echo "   export GEMINI_API_KEY='...'"
    echo ""
    echo "Then run this script again!"
    exit 1
fi

echo "✅ API key configured"
if [ -n "$GROQ_API_KEY" ]; then
    echo "   Provider: Groq (Free)"
elif [ -n "$OPENAI_API_KEY" ]; then
    echo "   Provider: OpenAI"
elif [ -n "$GEMINI_API_KEY" ]; then
    echo "   Provider: Gemini"
fi
echo ""

# Step 2: Install dependencies
echo "📦 Step 2: Installing dependencies..."
pip3 install -q feedparser requests beautifulsoup4 rapidfuzz unidecode tenacity prometheus-client aiohttp pyyaml google-generativeai 2>&1 | grep -i "success\|installed" || true
echo "✅ Dependencies ready"
echo ""

# Step 3: Check sources.yaml
echo "📰 Step 3: Checking RSS sources..."
if [ ! -f "src/news/sources.yaml" ]; then
    echo "⚠️  sources.yaml not found, creating..."
    mkdir -p src/news
    cat > src/news/sources.yaml << 'EOF'
rss:
  - name: VnExpress
    url: https://vnexpress.net/rss/kinh-doanh.rss
  - name: CafeF
    url: https://cafef.vn/thi-truong-chung-khoan.rss
  - name: VietStock
    url: https://vietstock.vn/rss/tintuc.rss
EOF
    echo "✅ sources.yaml created"
else
    echo "✅ sources.yaml exists"
fi
echo ""

# Step 4: Run collector
echo "🚀 Step 4: Fetching real news data..."
echo "   This will take 5-15 minutes..."
echo ""
python3 scripts/fetch_historical_news.py

# Step 5: Verify results
echo ""
echo "📊 Step 5: Verifying results..."
if [ -d "data/news" ]; then
    file_count=$(ls data/news/*.json 2>/dev/null | wc -l | tr -d ' ')
    echo "✅ Created $file_count news files"
    
    if [ "$file_count" -gt 0 ]; then
        echo ""
        echo "Files created:"
        ls -lh data/news/*.json | awk '{print "   " $9 " (" $5 ")"}'
    fi
else
    echo "⚠️  No news data found"
fi

echo ""
echo "========================================"
echo "  ✅ SETUP COMPLETE!"
echo "========================================"
echo ""
echo "🎯 Test Sentiment Agent now:"
echo "   python3 -m src.app --ticker FPT"
echo ""
