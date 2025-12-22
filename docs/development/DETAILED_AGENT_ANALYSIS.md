# Phân Tích Chi Tiết Các Agent

Tài liệu này đi sâu vào phân tích từng Agent trong hệ thống AlphaAgents, đánh giá logic nội tại, prompt engineering, và các công cụ hỗ trợ.

## 1. Sentiment Agent (Phân tích Cảm xúc & Tin tức)

**Nhiệm vụ:** Phân tích tin tức thị trường, đánh giá cảm xúc, và phát hiện sự kiện tác động đến giá cổ phiếu.

### 🧠 Logic & Thuật toán (`src/agents/tools.py`)
*   **Time-Decay Sentiment:** Sử dụng công thức `score * (0.5 ^ (age_days / 7))` để giảm trọng số của tin tức cũ. Đây là điểm mạnh lớn giúp agent tập trung vào tin tức mới nhất.
*   **Source Credibility:** Tích hợp `get_news_source_credibility` để đánh trọng số cao hơn cho các nguồn tin uy tín (Tier 1).
*   **Event Detection:** Có module `detect_events` để nhận diện các sự kiện cụ thể (Earnings, Dividend, M&A) thay vì chỉ dựa vào điểm số sentiment chung chung.

### ✅ Điểm Mạnh
1.  **Xử lý dữ liệu đa chiều:** Không chỉ nhìn vào "tích cực/tiêu cực", agent còn xét đến **độ tin cậy nguồn tin** và **tính thời sự** (time-decay).
2.  **Khả năng phát hiện sự kiện:** Việc tách biệt "Event Analysis" trong prompt giúp agent nhận diện được các cú hích (catalysts) cụ thể, ví dụ: "Earnings tích cực" có impact weight rõ ràng.
3.  **Momentum Detection:** Logic so sánh `recent_avg` (7 ngày) với `avg_sentiment` (60 ngày) giúp phát hiện xu hướng thay đổi cảm xúc đám đông (`accelerating_positive`/`deteriorating`).

### ⚠️ Điểm Yếu & Hạn chế
1.  **Phụ thuộc dữ liệu đầu vào:** Nếu không có tin tức trong database (`news_data` table) hoặc file JSON, agent sẽ trả về `confidence: 0.0` và không thể đưa ra nhận định. Hệ thống hiện tại chưa có cơ chế tự động search Google/Web nếu thiếu tin nội bộ.
2.  **Ngưỡng Sentiment cứng nhắc:** Prompt quy định `Weighted sentiment > 0.3` là BUY. Trong các giai đoạn thị trường hưng phấn (bull run), sentiment trung bình có thể luôn cao, dẫn đến tín hiệu BUY liên tục dù giá đã quá cao.
3.  **Rủi ro "Noise":** Nếu bộ lọc tin rác không tốt, các tin tức spam trên diễn đàn có thể làm nhiễu chỉ số `recent_trend`, dù đã có cơ chế credibility weighting nhưng chưa triệt để loại bỏ.

---

## 2. Valuation Agent (Định giá & Kỹ thuật)

**Nhiệm vụ:** Phân tích dữ liệu giá/khối lượng, tính toán các chỉ số rủi ro (Risk Metrics) và xác định trạng thái thị trường (Market Regime).

### 🧠 Logic & Thuật toán (`src/agents/tools.py`)
*   **Advanced Risk Metrics:** Tính toán được Sortino, Calmar, VaR (Value at Risk), CVaR (Conditional VaR). Đây là các chỉ số chuyên sâu thường chỉ có trong các quỹ định lượng.
*   **Market Regime Detection:** Phân loại thị trường thành BULL/BEAR/SIDEWAYS dựa trên MA50 và MA200.
*   **Volume Analysis:** Có logic phát hiện phân kỳ giá/khối lượng (Divergence) và dòng tiền thông minh (OBV - On Balance Volume).

### ✅ Điểm Mạnh
1.  **Tư duy Quản trị Rủi ro (Risk-First):** Khác với các bot thông thường chỉ tìm điểm mua, agent này ưu tiên đánh giá rủi ro (Downside risk) thông qua Sortino và VaR.
2.  **Nhận diện Chế độ Thị trường:** Logic `Market Regime` giúp agent thay đổi chiến lược: Aggressive trong Bull market và Defensive trong Bear market.
3.  **Phát hiện Phân kỳ:** Khả năng phát hiện `BEARISH divergence` (giá tăng, vol giảm) là một tín hiệu cảnh báo sớm rất giá trị mà ít hệ thống cơ bản có được.

### ⚠️ Điểm Yếu & Hạn chế
1.  **Độ trễ (Lagging Indicators):** Hầu hết các chỉ báo (MA, Sharpe, Volatility) đều dựa trên dữ liệu quá khứ. Agent có thể phản ứng chậm tại các điểm đảo chiều xu hướng (Trend Reversal).
2.  **Ngưỡng cố định (Hardcoded Thresholds):** Prompt quy định `Sortino > 1.5` là Strong BUY. Tuy nhiên, mức này rất khó đạt được trong thị trường biến động mạnh (High Volatility Regime). Cần cơ chế ngưỡng động (Dynamic Thresholds) dựa trên VIX hoặc Volatility của Sector.
3.  **Thiếu Context ngành:** Agent so sánh các chỉ số (VD: P/E, Sharpe) một cách tuyệt đối, không so sánh với trung bình ngành (Sector Peers). P/E 20 có thể là rẻ với Tech nhưng là đắt với Bank.

---

## 3. Fundamental Agent (Phân tích Cơ bản)

**Nhiệm vụ:** Đánh giá sức khỏe tài chính doanh nghiệp qua Báo cáo tài chính (BCTC) và dữ liệu phi cấu trúc (PDF/Text).

### 🧠 Logic & Thuật toán (`src/services/fundamental_service.py`)
*   **Hybrid Approach (3+1):** Kết hợp dữ liệu số từ API (vnstock) và dữ liệu văn bản từ RAG (Qdrant).
*   **Multi-Year Analysis:** Luôn phân tích chuỗi dữ liệu 4 năm (2022-2025) để nhìn ra xu hướng tăng trưởng (Growth Trend) thay vì chỉ nhìn 1 quý.
*   **Checklist Định lượng:** Prompt yêu cầu kiểm tra 6 khía cạnh: Tăng trưởng, Sinh lời, Đòn bẩy, Thanh khoản, Dòng tiền, Định giá.

### ✅ Điểm Mạnh
1.  **Phân tích Dòng tiền (Cash Flow Focus):** Prompt nhấn mạnh `OCF/Net Income` và `FCF`. Đây là tư duy của nhà đầu tư chuyên nghiệp, giúp tránh bẫy lợi nhuận ảo (Accounting Tricks).
2.  **Kết hợp RAG:** Khả năng đọc hiểu "Narrative" từ báo cáo thường niên giúp agent hiểu được bối cảnh kinh doanh, chiến lược ban lãnh đạo - những thứ không thể thấy qua các con số.
3.  **Tính minh bạch (Evidence-Based):** Prompt yêu cầu trích dẫn số liệu cụ thể cho mọi nhận định, giảm thiểu hallucination.

### ⚠️ Điểm Yếu & Hạn chế
1.  **Phụ thuộc vào vnstock:** Đây là điểm yếu chí tử. Nếu API vnstock lỗi hoặc đổi cấu trúc dữ liệu, agent sẽ mất hoàn toàn khả năng phân tích định lượng.
2.  **Độ phức tạp của RAG:** Việc duy trì pipeline RAG (Ingest PDF -> Chunking -> Embedding -> Qdrant) rất tốn kém tài nguyên và dễ lỗi ở khâu trích xuất text từ PDF tiếng Việt (lỗi font, layout).
3.  **Thiếu định giá chuyên sâu:** Agent chủ yếu so sánh P/E, P/B quá khứ. Chưa có khả năng chạy các mô hình định giá phức tạp như DCF (Discounted Cash Flow) hay RIM (Residual Income Model) để tìm ra giá trị thực (Intrinsic Value).

---

## 4. Debate Orchestrator (Điều phối Tranh luận)

**Nhiệm vụ:** Điều phối luồng tranh luận, tổng hợp ý kiến và đưa ra quyết định cuối cùng (Consensus).

### ✅ Điểm Mạnh
1.  **Cấu trúc tranh luận chặt chẽ:** Quy trình Round 1 (Độc lập) -> Round 2 (Phản biện) -> Round 3 (Đồng thuận) giúp loại bỏ thiên kiến xác nhận (Confirmation Bias).
2.  **Cơ chế chấm điểm đồng thuận:** Logic tính `Consensus Score` (1.0, 0.67, 0.33) giúp định lượng mức độ tự tin của quyết định cuối cùng.

### ⚠️ Điểm Yếu & Hạn chế
1.  **Token Limit:** Với lịch sử tranh luận dài (nhiều round, nhiều message), context window của LLM có thể bị tràn, dẫn đến việc Orchestrator "quên" mất các luận điểm quan trọng ở round đầu.
2.  **Quyền lực của Orchestrator:** Nếu Orchestrator (thường là model giống các agent con) không đủ thông minh, nó có thể đưa ra kết luận sai lệch so với ý kiến của các chuyên gia, hoặc bị thiên vị theo agent nói cuối cùng (Recency Bias).
