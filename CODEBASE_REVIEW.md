# Đánh Giá Codebase: Agents, Data, & Tools

Tài liệu này phân tích chi tiết mã nguồn của dự án Autogen AlphaAgents, tập trung vào 3 khía cạnh cốt lõi: **Agents**, **Dữ liệu (Data)**, và **Công cụ (Tools)**. Đánh giá dựa trên việc xem xét các file source code chính trong thư mục `src/`.

## 1. Agents (Tác tử AI)

**Files chính:** `src/agents/debate.py`, `src/agents/roles.py`, `src/agents/prompts.py`

### ✅ Điểm Mạnh

1.  **Kiến trúc Multi-Round Debate (Tranh luận đa vòng):**
    *   **Logic AlphaAgents:** Triển khai đúng tinh thần của bài báo AlphaAgents với cơ chế chia round rõ ràng.
    *   **Chống "Echo Chamber" (Vòng lặp đồng thuận giả):** Round 1 được thiết kế chạy song song (`_execute_round1_parallel`), đảm bảo các agent đưa ra ý kiến độc lập trước khi bị ảnh hưởng bởi người khác.
    *   **Cơ chế Hội tụ (Convergence):** Hàm `check_convergence` được cài đặt tốt, hỗ trợ cả đồng thuận tuyệt đối (3/3) và đa số ổn định (2/3 stable majority).

2.  **Phân vai rõ ràng (Specialized Roles):**
    *   Hệ thống phân chia rõ ràng 3 chuyên gia: **Sentiment** (Cảm xúc thị trường), **Valuation** (Định giá/Kỹ thuật), và **Fundamental** (Cơ bản).
    *   Mỗi agent có `system_message` riêng biệt và chuyên sâu, không bị chồng chéo nhiệm vụ.

3.  **Prompt Engineering Chất lượng cao:**
    *   **Single Source of Truth:** Tất cả prompt được quản lý tập trung tại `src/agents/prompts.py`.
    *   **Định lượng hóa:** Các prompt chứa quy tắc định lượng cụ thể (VD: "Sortino > 1.5: Strong BUY", "ROE > 15%"). Điều này giúp giảm thiểu sự "ảo giác" (hallucination) và tăng tính nhất quán.
    *   **Few-Shot Learning:** Prompt cho Fundamental Agent có kèm các ví dụ (Few-shot examples) giúp LLM hiểu rõ format đầu ra mong muốn.

4.  **Orchestration (Điều phối):**
    *   Sử dụng `RoundRobinGroupChat` đảm bảo thứ tự nói chuyện cố định, tránh việc một agent nói quá nhiều hoặc bị bỏ qua.

### ⚠️ Hạn chế

1.  **Độ phức tạp của Prompt:**
    *   Các prompt rất dài và chứa nhiều quy tắc cứng. Điều này tiêu tốn nhiều token và có thể khiến các model nhỏ hơn (hoặc context window nhỏ) bị "tràn" hoặc quên chỉ dẫn ở đầu.
    *   Các ngưỡng (threshold) như "Sortino > 1.5" được hard-code trong prompt. Nếu thị trường thay đổi (VD: giai đoạn lãi suất cao), các quy tắc này có thể cần điều chỉnh thủ công.

2.  **Phụ thuộc vào khả năng tuân thủ JSON:**
    *   Logic code phụ thuộc hoàn toàn vào việc LLM trả về đúng định dạng JSON (`_extract_json`). Mặc dù có regex fallback, nhưng nếu LLM trả về JSON lỗi hoặc kèm lời dẫn dài dòng, việc parse có thể thất bại, dẫn đến việc dùng `fallback_response`.

## 2. Dữ liệu (Data)

**Files chính:** `src/datafeed/vn_prices.py`, `src/services/fundamental_service.py`

### ✅ Điểm Mạnh

1.  **Chiến lược Đa nguồn & Fallback (Robustness):**
    *   Hệ thống `fetch_vn_prices` có cơ chế fallback rất tốt: Ưu tiên `yfinance` (cho US) -> `vnstock Quote` (VCI) -> `vnstock3` -> `vnstock legacy` -> `Alpha Vantage`.
    *   Giảm thiểu rủi ro khi một nguồn dữ liệu bị lỗi (điều thường xuyên xảy ra với các thư viện free như vnstock).

2.  **Cơ chế Caching & Persistance:**
    *   **Parquet:** Lưu trữ dữ liệu dưới dạng Parquet giúp đọc/ghi nhanh và tiết kiệm dung lượng.
    *   **Metadata Sidecar:** Mỗi file dữ liệu đi kèm một file `.meta.json` giúp truy xuất nguồn gốc và thời gian cập nhật dễ dàng.
    *   **Database Option:** Code có sẵn hàm `_store_in_database` để lưu vào PostgreSQL, tạo tiền đề cho hệ thống production lớn hơn.

3.  **Kiến trúc Hybrid cho Dữ liệu Cơ bản:**
    *   `FundamentalService` kết hợp thông minh giữa dữ liệu số (Financial Metrics từ API) và dữ liệu văn bản (Narrative từ RAG/PDF). Đây là mô hình "3+1" (3 năm lịch sử + 1 năm hiện tại/dự phóng) rất tiên tiến.

### ⚠️ Hạn chế

1.  **Rủi ro từ thư viện bên thứ 3:**
    *   Dự án phụ thuộc nhiều vào `vnstock`. Thư viện này thường xuyên thay đổi API hoặc bị chặn, dẫn đến code phải cập nhật liên tục (như thấy trong các block `try...except` dày đặc).

2.  **Tính nhất quán dữ liệu:**
    *   Việc fallback giữa các nguồn (VD: từ VCI sang TCBS) có thể dẫn đến lệch số liệu (do cách điều chỉnh giá, chia cổ tức khác nhau giữa các nguồn), ảnh hưởng đến các chỉ báo kỹ thuật nhạy cảm.

## 3. Công cụ (Tools)

**Files chính:** `src/agents/agent_tools.py`

### ✅ Điểm Mạnh

1.  **Thiết kế chuẩn AutoGen FunctionTool:**
    *   Các tools được wrap gọn gàng trong `FunctionTool`, dễ dàng tích hợp vào agent.
    *   Phân chia tool theo nhóm agent (`SENTIMENT_AGENT_TOOLS`, `VALUATION_AGENT_TOOLS`, v.v.) rất khoa học.

2.  **Xử lý lỗi tại nguồn:**
    *   Các hàm tool (như `get_sentiment_data`, `get_price_stats`) đều có try-catch và trả về dict chứa key `error` thay vì crash chương trình. Điều này giúp Agent nhận biết lỗi và tự xử lý (hoặc báo cáo lại) mà không làm sập luồng hội thoại.

3.  **Tích hợp RAG:**
    *   Tool `query_rag_reports` cho phép agent truy vấn dữ liệu phi cấu trúc từ vector database, mở rộng khả năng phân tích sang các tài liệu PDF/Báo cáo thường niên.

### ⚠️ Hạn chế

1.  **Phản hồi lỗi cho LLM:**
    *   Khi tool trả về lỗi (VD: `{"error": "..."}`), prompt hiện tại chưa có hướng dẫn cụ thể cho LLM cách phản ứng với lỗi này (ví dụ: nên thử lại, hay nên bỏ qua và dùng dữ liệu khác, hay dừng luôn). Agent có thể vẫn cố "bịa" ra phân tích dựa trên thông báo lỗi.

2.  **Latency:**
    *   Tool `analyze_fundamental` thực hiện nhiều tác vụ nặng (API call + RAG query). Trong môi trường thực tế, việc này có thể gây timeout cho request của LLM nếu không xử lý bất đồng bộ tốt.

---

## Tổng kết

**Codebase hiện tại có chất lượng tốt, kiến trúc rõ ràng và tư duy thiết kế hệ thống (system design) mạch lạc.**

*   **Điểm sáng nhất:** Cơ chế Debate chống Echo Chamber và chiến lược dữ liệu đa nguồn fallback.
*   **Điểm cần cải thiện:** Tối ưu hóa độ dài prompt và tăng cường khả năng xử lý lỗi (error handling/recovery) trong logic của Agent khi tool thất bại.
