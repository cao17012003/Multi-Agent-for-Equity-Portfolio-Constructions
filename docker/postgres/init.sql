-- Initialize database schema for Autogen Alpha Agents

-- Create tables for news data
CREATE TABLE IF NOT EXISTS news_items (
    id VARCHAR(255) PRIMARY KEY,
    published_at TIMESTAMP WITH TIME ZONE NOT NULL,
    published_ts BIGINT NOT NULL,
    source VARCHAR(255) NOT NULL,
    title TEXT NOT NULL,
    url TEXT NOT NULL,
    summary TEXT,
    sentiment JSONB,
    tickers TEXT[],
    category VARCHAR(50),
    score_eff FLOAT,
    created_at TIMESTAMP WITH TIME ZONE DEFAULT NOW()
);

-- Create tables for price data
CREATE TABLE IF NOT EXISTS price_data (
    ticker VARCHAR(10) NOT NULL,
    date DATE NOT NULL,
    open_price DECIMAL(12,4),
    high_price DECIMAL(12,4),
    low_price DECIMAL(12,4),
    close_price DECIMAL(12,4),
    adj_close DECIMAL(12,4),
    volume BIGINT,
    created_at TIMESTAMP WITH TIME ZONE DEFAULT NOW(),
    PRIMARY KEY (ticker, date)
);

-- Create tables for agent results
CREATE TABLE IF NOT EXISTS agent_results (
    id SERIAL PRIMARY KEY,
    ticker VARCHAR(10) NOT NULL,
    analysis_date DATE NOT NULL,
    sentiment_analysis JSONB,
    valuation_analysis JSONB,
    consensus_result JSONB,
    created_at TIMESTAMP WITH TIME ZONE DEFAULT NOW()
);

-- Analysis task tracking (used by agent orchestrator)
CREATE TABLE IF NOT EXISTS analysis_tasks (
    task_id TEXT PRIMARY KEY,
    tickers TEXT[] NOT NULL,
    risk_profile TEXT NOT NULL,
    status TEXT NOT NULL,
    progress DOUBLE PRECISION DEFAULT 0.0,
    result JSONB,
    error_message TEXT,
    created_at TIMESTAMP WITH TIME ZONE DEFAULT NOW(),
    completed_at TIMESTAMP WITH TIME ZONE
);

CREATE INDEX IF NOT EXISTS idx_analysis_tasks_status_created_at
    ON analysis_tasks(status, created_at DESC);

-- News data (per-ticker flattened for fast reads)
CREATE TABLE IF NOT EXISTS news_data (
    news_id VARCHAR(255) PRIMARY KEY,
    ticker VARCHAR(10) NOT NULL,
    published_at TIMESTAMP WITH TIME ZONE NOT NULL,
    published_ts BIGINT NOT NULL,
    source VARCHAR(255) NOT NULL,
    title TEXT NOT NULL,
    url TEXT NOT NULL,
    summary TEXT,
    sentiment JSONB,
    category VARCHAR(50),
    score_eff DOUBLE PRECISION,
    created_at TIMESTAMP WITH TIME ZONE DEFAULT NOW()
);

CREATE INDEX IF NOT EXISTS idx_news_data_ticker_published_ts
    ON news_data(ticker, published_ts DESC);

-- News collection logs for observability
CREATE TABLE IF NOT EXISTS news_collection_logs (
    id SERIAL PRIMARY KEY,
    run_id TEXT,
    source TEXT,
    fetched_count INT,
    saved_count INT,
    ts TIMESTAMP WITH TIME ZONE DEFAULT NOW()
);

-- Create indexes for better performance
CREATE INDEX IF NOT EXISTS idx_news_published_at ON news_items(published_at);
CREATE INDEX IF NOT EXISTS idx_news_tickers ON news_items USING GIN(tickers);
CREATE INDEX IF NOT EXISTS idx_price_ticker_date ON price_data(ticker, date);
CREATE INDEX IF NOT EXISTS idx_agent_ticker_date ON agent_results(ticker, analysis_date);

-- Flatten tickers array so each ticker aggregates correctly
CREATE OR REPLACE VIEW latest_news AS
SELECT 
    t.ticker,
    COUNT(*) as news_count,
    AVG((ni.sentiment->>'score')::FLOAT) as avg_sentiment,
    MAX(ni.published_at) as latest_news_date
FROM news_items ni
CROSS JOIN LATERAL unnest(ni.tickers) AS t(ticker)
WHERE ni.published_at >= NOW() - INTERVAL '7 days'
GROUP BY t.ticker;

CREATE OR REPLACE VIEW latest_prices AS
SELECT 
    ticker,
    close_price as current_price,
    date as latest_date,
    (close_price - LAG(close_price) OVER (PARTITION BY ticker ORDER BY date)) / LAG(close_price) OVER (PARTITION BY ticker ORDER BY date) as daily_return
FROM price_data
WHERE date = (SELECT MAX(date) FROM price_data pd2 WHERE pd2.ticker = price_data.ticker);

-- Insert sample data if tables are empty
INSERT INTO news_items (id, published_at, published_ts, source, title, url, summary, sentiment, tickers, category, score_eff)
SELECT 
    'sample_' || generate_series,
    NOW() - (random() * INTERVAL '7 days'),
    EXTRACT(EPOCH FROM NOW() - (random() * INTERVAL '7 days'))::BIGINT,
    'Sample Source',
    'Sample News Title ' || generate_series,
    'https://example.com/news/' || generate_series,
    'This is a sample news summary for testing purposes.',
    '{"label": "pos", "score": 0.5 + random() * 0.5}',
    ARRAY['VNM', 'HPG', 'VCB'][floor(random() * 3) + 1],
    'company',
    0.5 + random() * 0.5
FROM generate_series(1, 10)
WHERE NOT EXISTS (SELECT 1 FROM news_items LIMIT 1);

-- Grant permissions
GRANT ALL PRIVILEGES ON ALL TABLES IN SCHEMA public TO autogen_user;
GRANT ALL PRIVILEGES ON ALL SEQUENCES IN SCHEMA public TO autogen_user;
