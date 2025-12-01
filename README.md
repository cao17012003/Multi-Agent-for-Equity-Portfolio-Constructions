Tuyệt—đây là **bản tóm tắt đầy đủ** cho dự án multi-agent quản lý danh mục theo thị trường Việt Nam, gom lại mọi thứ mình đã làm & đề xuất (kỹ thuật, framework, cách triển khai, dữ liệu, vận hành, kiểm thử, mở rộng).

# 1) Mục tiêu & Phạm vi

* Hệ thống hỗ trợ **ra quyết định danh mục** từ nhiều góc nhìn (Sentiment, Valuation; về sau có thể bật Fundamental).
* Thị trường **Việt Nam**: lấy giá (vnstock hoặc feed trả phí), tin tức RSS báo VN, risk VN (rf, thanh khoản, sector caps).
* Yêu cầu output: **JSON chuẩn** → dễ kiểm thử, backtest, và tích hợp.

# 2) Kiến trúc tổng quan

* **Agents (AutoGen)**

  * **Sentiment Agent**: đọc `./data/news/{TICKER}.json`, tổng hợp sentiment có time-decay → đề xuất BUY/HOLD/SELL ngắn-trung hạn.
  * **Valuation Agent**: tính toán định lượng từ giá (ann. return/vol, Sharpe, drawdown, vol targeting) → đề xuất trọng số.
  * (Tạm tắt) **Fundamental Agent**: sẽ bật lại khi có RAG filings.
* **Debate Orchestrator**: cho 2 agent “tranh luận” hạn chế vòng; Valuation synthesize **consensus JSON**.
* **Compliance & Allocator**: áp ràng buộc (max weight, illiquid cap, sector cap), scale theo target vol/cash buffer.
* **Data layer**

  * **Prices**: Parquet theo mã.
  * **News**: JSON theo mã, schema chuẩn + `category`, `published_ts`, `score_eff`.
  * **Risk**: rf, liquidity (ADV), sector map.
* **Backtest**: rebalance theo tuần/tháng → tính NAV, Sharpe, Max DD.

# 3) Frameworks & Thư viện

* **Orchestration/LLM**: Microsoft **AutoGen**.
* **LLM providers**: **OpenAI** (mặc định) hoặc **Gemini** (đã patch collector hỗ trợ 2.5-flash).
* **Dữ liệu**: `yfinance` (fallback), **vnstock** (VN), `feedparser/bs4` (RSS/HTML), `rapidfuzz` (fuzzy match alias).
* **Kho vector (RAG)**: stub **ChromaDB** (có thể thay bằng PgVector/Weaviate/OpenSearch).
* **Khoa học dữ liệu**: `pandas`, `numpy`, `scikit-learn` (nếu cần), `matplotlib` (backtest plot).
* **I/O**: `pyarrow/fastparquet`.
* **Lập lịch**: **n8n** (khuyến nghị) hoặc cron/Airflow.

# 4) Dữ liệu & Schema (các yếu tố cần có)

## 4.1 Giá (Ticker)

* Nguồn: `vnstock` (quote.history 1D) hoặc nhà cung cấp trả phí.
* Lưu: `./data/prices/{TICKER}.parquet` với cột `Open, High, Low, Close, Adj Close, Volume`.
* Tần suất update: daily (sau khi đóng cửa), có thể intra-day nếu có feed real-time.
* Tính toán tại `tools.compute_stats()`:

  * **ann_return** (252), **ann_vol**, **Sharpe** (trừ rf/252), **max drawdown**.

## 4.2 News & Sentiment (VN)

* **Thu thập**: RSS chính thống (VnExpress, Tuổi Trẻ, Thanh Niên, VietnamPlus, Báo Đầu Tư; HNX/SSC nếu có feed).
* **Chuẩn hoá**: strip HTML, normalize Unicode, **remove diacritics** cho matching.
* **Gán ticker**: so khớp alias (fuzzy ≥ 90) → nếu không khớp alias công ty ⇒ `category = "macro"` và **không gán ticker**.
* **LLM tóm tắt+sentiment**: 3–5 bullet ≤80 từ; JSON `{summary, sentiment{label,score}}`.

  * Cho phép **skip LLM** khi test: `COLLECTOR_SKIP_LLM=1`.
  * Parser “lì”: cố gắng bóc JSON dù model trả thêm text/markdown.
* **Chuẩn hoá thời gian**:

  * `published_at` → **ISO-8601 UTC** (`2025-10-06T10:35:45Z`)
  * `published_ts` → epoch giây.
* **Time-decay**: `score_eff = sign(label)*score*0.5^(age_days/half_life)` (nửa đời mặc định 7 ngày).
* **Lưu**: `./data/news/{TICKER}.json` (mỗi file per ticker).
* **Chất lượng**: de-dup theo `id` (hash `source|title|published_at`), lọc giữ 60 ngày.

**Schema đề xuất (production-ready):**

```json
{
  "id": "hash",
  "published_at": "2025-10-06T10:35:45Z",
  "published_ts": 1696598145,
  "source": "VnExpress Kinh doanh",
  "title": "...",
  "url": "https://...",
  "summary": "...",
  "sentiment": {"label": "pos|neu|neg", "score": 0.73, "provider": "gemini-2.5-flash"},
  "tickers": ["FPT"],
  "category": "company",      // macro | company | sector | policy | earnings | m&a ...
  "entities": ["..."],        // optional NER
  "tags": ["..."],            // optional
  "score_eff": 0.31           // time-decayed score ready for agent
}
```

## 4.3 Risk & Compliance

* **rf_rate**: cấu hình trước (vd 2%/năm) → về sau lấy **SBV/T-Bill**.
* **Liquidity**: ước `ADV = EMA(20) (AdjClose * Volume)` → nếu < ngưỡng (vd 5e9 VND) → cap weight (illiquid cap).
* **Sector map**: `data/sector_map.csv` (ticker, sector) → enforce sector caps.
* **Restricted list**: theo sàn cảnh báo, UPCoM/ thanh khoản thấp, hoặc danh sách nội bộ.

# 5) Agents, Prompts & Debate

* **System prompt** chung: “chỉ trả JSON đúng schema, không text thừa”.
* **Sentiment prompt**: vào `news_summaries` (đã chuẩn hóa), hướng dẫn cách kết luận & confidence.
* **Valuation prompt**: vào `price_slice_info` (ann_return, vol, sharpe, max_dd), `rf_rate`, `constraints`.
* **Debate** (2-agent): Sentiment → Valuation tổng hợp **consensus JSON** `{final_recommendation, final_confidence, suggested_weight_pct}`.
* **Compliance**: hàm `apply_compliance()` chặn cap theo per-name & illiquid; có thể thêm sector cap.

# 6) Quy trình triển khai (end-to-end)

1. **Khởi tạo dự án & env**

   * Tạo cây thư mục (đã có script), `pip install -r requirements.txt`.
   * Đặt `.env` (OpenAI hoặc Gemini).
2. **Giá**: tải Parquet mỗi mã (CLI `scripts/fetch_prices.py` hoặc job n8n/cron).
3. **News**: chạy `python -m src.news.collector` theo **n8n** mỗi 30–60 phút trong giờ giao dịch.
4. **Chạy tác vụ**:

   * 1 mã: `python -m src.app --ticker FPT --risk_profile risk_neutral`
   * Backtest: `python -m src.backtest.run_backtest --universe FPT,VCB,VNM --start 2021-01-01 --end 2025-10-01 --freq W`
5. **Giám sát**: log collector (số bài, dedup), rate-limit, lỗi JSON LLM, số lần gán ticker.
6. **Bảo mật**: `.env` vào `.gitignore`, rotate key sau khi test, dùng secrets store khi deploy.

# 7) Lập lịch với n8n (khuyến nghị)

* **Schedule Trigger** (Cron 07:00–20:00 T2–T6) → **RSS Feed Read** (đa nguồn) → **Function Normalize** → **LLM Summarize+Sentiment** → **Tag tickers** → **Fan-out per ticker** → **Read+Merge+Dedup** → **Write JSON**.
* Tham số hóa qua ENV: `GEMINI_API_KEY`, `GEMINI_MODEL`, `COLLECTOR_MAX_ITEMS`, `COLLECTOR_SKIP_LLM`.

# 8) Kiểm thử & Đảm bảo chất lượng

* **Unit/Spot checks**:

  * parse JSON từ LLM bền vững (regex extract, strip markdown, fix dấu phẩy).
  * alias coverage: tỉ lệ bài có `tickers.length>0` cho top mã (FPT, VNM, VCB, HPG, MWG…).
* **Data tests** (Great Expectations/lightweight asserts):

  * `Adj Close` > 0, `Volume` ≥ 0, không NaN kéo dài.
  * `published_ts` trong 60 ngày gần nhất cho file news.
* **Backtest sanity**:

  * NAV không NaN; Max DD ∈ [−1, 0]; Sharpe hữu hạn.
  * Thử “chiến lược ngẫu nhiên” làm baseline.

# 9) Vận hành & Quan trắc

* **Logging**: collector & agents (số bài, sentiment mean, thời gian LLM).
* **Metrics**: coverage theo mã/ngày, tỉ lệ macro vs company, số lần JSON parse fallback.
* **Alert**: nguồn RSS im lìm > N giờ, lỗi LLM > X lần liên tiếp, không có file mới > N giờ.
* **Hiệu năng & chi phí**:

  * Tóm tắt trước khi vào agent để **giảm token**.
  * Có chế độ **skip LLM** (neutral) cho test/ngoài giờ.

# 10) Lộ trình mở rộng

* **Bật Fundamental Agent**:

  * Thu PDF BCTC/CBTT (HOSE/HNX/IR), OCR nếu cần → chunk & embed (Chroma) → RAG context vào prompt.
  * Bộ KPI: biên gộp, tăng trưởng doanh thu/lợi nhuận, đòn bẩy, vòng quay tiền.
* **Enrichment News**: NER (company/event), rules cho earnings/M&A/dividend; phân loại `category` chi tiết.
* **Risk nâng cao**:

  * rf động (SBV T-bill), ước beta (rolling OLS vs VNIndex), factor SMB/HML nội địa hóa.
  * Compliance theo **free-float**, **ownership limits** nếu có.
* **Portfolio**:

  * Tối ưu hóa đa ràng buộc (cvxpy/OSQP) khi danh mục lớn.
  * Transaction cost & slippage.
* **Triển khai**: Docker + cron/n8n; giám sát Prometheus/Grafana; Secret Manager cho keys.

# 11) Checklist nhanh

* [ ] `.env` (chọn **Gemini 2.5 Flash** hoặc OpenAI)
* [ ] `pip install -r requirements.txt` (+ `google-generativeai`)
* [ ] `data/prices/{TICKER}.parquet` được cập nhật
* [ ] `src/news/collector.py`: parser JSON robust + **siết alias** + ISO time
* [ ] `data/news/{TICKER}.json` có `category`, `published_ts`, `score_eff`
* [ ] Run `src.app` cho 1 mã → ra **consensus JSON** hợp lệ
* [ ] Backtest chạy, in Sharpe & Max DD
* [ ] n8n workflow hoạt động theo giờ giao dịch

---

Nếu bạn muốn, mình có thể:

* áp **patch alias chặt tay + ISO time + score_eff** trực tiếp vào `collector.py`,
* thêm **`COLLECTOR_SKIP_LLM`** chuẩn chỉ (ENV),
* và ghép sẵn **n8n workflow JSON** import-ready cho các nguồn RSS bạn đã chọn.
