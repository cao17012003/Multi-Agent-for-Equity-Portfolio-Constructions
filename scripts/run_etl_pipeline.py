import os
import re
import uuid
import time
import json
import nest_asyncio
from pathlib import Path
from typing import List, Dict, Any

# --- THƯ VIỆN XỬ LÝ VĂN BẢN ---
from llama_parse import LlamaParse
from langchain_text_splitters import MarkdownHeaderTextSplitter, RecursiveCharacterTextSplitter
from langchain.schema import Document

# --- THƯ VIỆN DB & AI ---
from qdrant_client import QdrantClient
from qdrant_client.http import models
from openai import OpenAI
from dotenv import load_dotenv

# ==============================================================================
# 1. CẤU HÌNH HỆ THỐNG (CONFIG)
# ==============================================================================

# Load biến môi trường
load_dotenv()

# Cấu hình Đường dẫn
DATA_ROOT = os.getenv("ETL_DATA_ROOT", r"D:\data")  # Thư mục gốc chứa các folder công ty
DEBUG_DIR = os.getenv("ETL_DEBUG_DIR", r"D:\data\debug_chunks")  # Nơi lưu file debug

# Cấu hình API Keys (từ biến môi trường .env)
# LƯU Ý: Đảm bảo đã cấu hình trong file .env
LLAMA_CLOUD_API_KEY = os.getenv("LLAMA_CLOUD_API_KEY")
OPENAI_API_KEY = os.getenv("OPENAI_API_KEY")

if LLAMA_CLOUD_API_KEY:
    os.environ["LLAMA_CLOUD_API_KEY"] = LLAMA_CLOUD_API_KEY

# Cấu hình Qdrant
QDRANT_URL = os.getenv("QDRANT_URL", "http://localhost:6333")
COLLECTION_NAME = os.getenv("QDRANT_COLLECTION", "rag_bctc")
VECTOR_SIZE = 1536  # Kích thước vector của text-embedding-3-small

# Fix lỗi asyncio cho LlamaParse
nest_asyncio.apply()

# Khởi tạo Clients
if not OPENAI_API_KEY:
    print("⚠️ CẢNH BÁO: Bạn chưa điền OPENAI_API_KEY trong file .env!")

openai_client = OpenAI(api_key=OPENAI_API_KEY)
qdrant_client = QdrantClient(url=QDRANT_URL)

# ==============================================================================
# 2. CÁC HÀM HỖ TRỢ (UTILS)
# ==============================================================================

def extract_metadata_from_filename(filename: str, parent_folder: str) -> Dict[str, Any]:
    """
    Tự động đoán Ticker, Năm, Loại báo cáo từ tên file.
    VD: '2025_FPT_BCTC_BanNien.pdf' -> {'year': 2025, 'ticker': 'FPT', 'type': 'BCTC'}
    """
    meta = {
        "ticker": parent_folder.upper(), # Lấy mã từ tên thư mục cha
        "source_filename": filename,
        "year": None,
        "report_type": "unknown"
    }
    
    # 1. Trích xuất Năm (4 số đầu tiên tìm thấy)
    match_year = re.search(r"20\d{2}", filename)
    if match_year:
        meta["year"] = int(match_year.group(0))
    
    # 2. Trích xuất Loại báo cáo (Heuristic cơ bản)
    filename_lower = filename.lower()
    if "bctc" in filename_lower or "tai chinh" in filename_lower:
        meta["report_type"] = "BCTC"
    elif "thuong nien" in filename_lower or "annual" in filename_lower:
        meta["report_type"] = "BCTN"
    elif "nghi quyet" in filename_lower or "dhdcd" in filename_lower:
        meta["report_type"] = "NghiQuyet"
        
    return meta

def get_embedding(text: str) -> List[float]:
    """Gọi OpenAI để tạo Vector"""
    text = text.replace("\n", " ")
    return openai_client.embeddings.create(input=[text], model="text-embedding-3-small").data[0].embedding

# ==============================================================================
# 3. MODULE PARSING (PDF -> MARKDOWN)
# ==============================================================================

def parse_pdf_to_markdown(pdf_path: str) -> str:
    """
    Dùng LlamaParse (Premium) để chuyển PDF sang Markdown.
    Có cơ chế Cache: Nếu file .md đã có thì dùng luôn.
    """
    md_path = pdf_path.replace(".pdf", ".md")
    
    if os.path.exists(md_path):
        print(f"   ⏩ Đã tìm thấy file Markdown cache: {os.path.basename(md_path)}")
        with open(md_path, "r", encoding="utf-8") as f:
            return f.read()
            
    print(f"   🚀 Đang gọi LlamaParse cho: {os.path.basename(pdf_path)}...")
    
    parser = LlamaParse(
        result_type="markdown",
        verbose=True,
        language="vi",
        premium_mode=True, # QUAN TRỌNG: Xử lý bảng biểu tốt nhất
    )

    try:
        documents = parser.load_data(pdf_path)
        full_markdown = "\n\n".join([doc.text for doc in documents])
        
        # Lưu cache ngay lập tức
        with open(md_path, "w", encoding="utf-8") as f:
            f.write(full_markdown)
            
        return full_markdown
    except Exception as e:
        print(f"   ❌ Lỗi LlamaParse: {e}")
        return ""

# ==============================================================================
# 4. MODULE CHUNKING & CONTEXT INJECTION
# ==============================================================================

def process_markdown_to_chunks(markdown_text: str, file_meta: dict) -> List[Dict]:
    """
    Cắt nhỏ Markdown và tạo cấu trúc dữ liệu tối ưu cho Qdrant.
    Trả về list các dict (payload) chuẩn bị upsert.
    """
    if not markdown_text:
        return []

    print(f"   🔪 Đang Chunking thông minh...")
    
    # A. Cắt theo Header (Giữ cấu trúc mục lục)
    headers_to_split_on = [("#", "H1"), ("##", "H2"), ("###", "H3")]
    md_splitter = MarkdownHeaderTextSplitter(headers_to_split_on=headers_to_split_on, strip_headers=False)
    header_splits = md_splitter.split_text(markdown_text)

    # B. Cắt mịn (Recursive) nếu chunk quá dài
    text_splitter = RecursiveCharacterTextSplitter(
        chunk_size=2000,
        chunk_overlap=400, # Overlap lớn để giữ tiêu đề bảng
        separators=["\n\n", "\n", " ", ""],
        keep_separator=True
    )
    final_docs = text_splitter.split_documents(header_splits)

    # C. Chế biến Payload (Tạo Search Text vs Display Text)
    processed_chunks = []
    
    for idx, doc in enumerate(final_docs):
        # 1. Tạo Breadcrumbs (Ngữ cảnh)
        h1 = doc.metadata.get("H1", "")
        h2 = doc.metadata.get("H2", "")
        h3 = doc.metadata.get("H3", "")
        breadcrumbs_list = [h for h in [h1, h2, h3] if h]
        breadcrumbs_str = " > ".join(breadcrumbs_list) if breadcrumbs_list else "Tài liệu chung"
        
        # 2. Tạo Search Text (Dùng để Embed & Tìm kiếm)
        # Bơm thêm metadata vào nội dung để tìm chính xác hơn
        search_text = (
            f"Tài liệu: {file_meta['source_filename']}\n"
            f"Ngữ cảnh: {breadcrumbs_str}\n"
            f"Nội dung chi tiết:\n{doc.page_content}"
        )
        
        # 3. Tạo Display Text (Dùng để hiển thị cho Agent đọc)
        display_text = doc.page_content
        
        # 4. Đóng gói Payload
        chunk_payload = {
            # --- Nhóm Filter ---
            "ticker": file_meta["ticker"],
            "year": file_meta["year"],
            "report_type": file_meta["report_type"],
            "source": file_meta["source_filename"],
            
            # --- Nhóm Nội dung ---
            "search_text": search_text,      # Dùng để Embed
            "display_text": display_text,    # Dùng để đọc
            "breadcrumbs": breadcrumbs_str,  # Dùng để debug/citation
            
            # --- Nhóm Meta ---
            "chunk_index": idx
        }
        processed_chunks.append(chunk_payload)
        
    return processed_chunks

# ==============================================================================
# 5. MODULE UPSERT (ĐẨY LÊN QDRANT)
# ==============================================================================

def init_qdrant_collection():
    """Khởi tạo Collection và Index tối ưu"""
    if not qdrant_client.collection_exists(COLLECTION_NAME):
        print(f"🛠️ Đang tạo mới collection: {COLLECTION_NAME}")
        qdrant_client.create_collection(
            collection_name=COLLECTION_NAME,
            vectors_config=models.VectorParams(size=VECTOR_SIZE, distance=models.Distance.COSINE),
        )
        
        # TẠO INDEX CHO CÁC TRƯỜNG FILTER (Quan trọng để chạy nhanh)
        print("   -> Đang tạo Payload Index...")
        qdrant_client.create_payload_index(COLLECTION_NAME, "ticker", models.PayloadSchemaType.KEYWORD)
        qdrant_client.create_payload_index(COLLECTION_NAME, "year", models.PayloadSchemaType.INTEGER)
        qdrant_client.create_payload_index(COLLECTION_NAME, "report_type", models.PayloadSchemaType.KEYWORD)
        print("   ✅ Đã tạo xong Index.")
    else:
        print(f"✅ Collection {COLLECTION_NAME} đã tồn tại.")

def upsert_batches(payloads: List[Dict]):
    """Embed và đẩy lên Qdrant theo lô (Batch)"""
    print(f"   📦 Chuẩn bị đẩy {len(payloads)} chunks lên Qdrant...")
    
    points = []
    for item in payloads:
        try:
            # 1. Embed trên search_text
            vector = get_embedding(item["search_text"])
            
            # 2. Tạo ID (UUID v5) dựa trên nội dung để tránh trùng lặp (Idempotency)
            unique_str = f"{item['source']}_{item['chunk_index']}_{item['search_text'][:50]}"
            point_id = str(uuid.uuid5(uuid.NAMESPACE_DNS, unique_str))
            
            # 3. Tạo Point
            points.append(models.PointStruct(id=point_id, vector=vector, payload=item))
            
        except Exception as e:
            print(f"   ⚠️ Lỗi Embed/Process chunk {item['chunk_index']}: {e}")

    # 4. Upsert Batch (Mỗi lần 50 điểm)
    BATCH_SIZE = 50
    total_upserted = 0
    
    for i in range(0, len(points), BATCH_SIZE):
        batch = points[i : i + BATCH_SIZE]
        if batch:
            qdrant_client.upsert(collection_name=COLLECTION_NAME, points=batch)
            total_upserted += len(batch)
            print(f"      -> Đã đẩy batch {i//BATCH_SIZE + 1} ({len(batch)} điểm)")
            
    print(f"   ✅ Hoàn tất! Tổng cộng {total_upserted} điểm đã vào Qdrant.")

# ==============================================================================
# 6. MAIN PIPELINE CONTROLLER
# ==============================================================================

def run_etl_pipeline():
    print("="*60)
    print("🚀 BẮT ĐẦU ETL PIPELINE: PDF -> QDRANT")
    print("="*60)
    
    # 1. Chuẩn bị hạ tầng
    init_qdrant_collection()
    os.makedirs(DEBUG_DIR, exist_ok=True)
    
    # 2. Duyệt cây thư mục (D:\data)
    #for company_folder in os.listdir(DATA_ROOT):
    # 2. Duyệt cây thư mục (CHỈ FPT)
    target_list = ["ELC"]
    
    for company_folder in target_list:
        company_path = os.path.join(DATA_ROOT, company_folder)
        
        # Bỏ qua nếu không phải thư mục hoặc là thư mục hệ thống
        if not os.path.isdir(company_path) or company_folder in ["prices", "news", "rag", "debug_chunks"]:
            continue
            
        print(f"\n🏢 ĐANG XỬ LÝ CÔNG TY: {company_folder.upper()}")
        
        # Duyệt file PDF trong thư mục công ty
        for filename in os.listdir(company_path):
            if not filename.lower().endswith(".pdf"):
                continue
                
            pdf_path = os.path.join(company_path, filename)
            
            # --- KIỂM TRA FILE ĐÃ XỬ LÝ CHƯA (SKIP LOGIC) ---
            debug_path = os.path.join(DEBUG_DIR, f"{filename}_DEBUG.txt")
            if os.path.exists(debug_path):
                print(f"\n   ⏩ SKIPPING: {filename} (Đã xử lý xong).")
                continue
            # ----------------------------------------------

            print(f"\n   📄 File: {filename}")
            
            try:
                # Bước 1: Parse PDF -> Markdown (LlamaParse)
                markdown_text = parse_pdf_to_markdown(pdf_path)
                if not markdown_text: 
                    print("   ⚠️ Không lấy được nội dung Markdown. Bỏ qua.")
                    continue

                # Bước 2: Metadata & Chunking
                meta = extract_metadata_from_filename(filename, company_folder)
                chunks_payload = process_markdown_to_chunks(markdown_text, meta)
                
                if not chunks_payload:
                    print("   ⚠️ Không tạo được chunk nào (File rỗng?)")
                    continue
                
                # (Optional) Lưu file debug txt để con người kiểm tra
                # Việc lưu file này cũng đánh dấu là file đã xử lý xong cho lần chạy sau
                with open(debug_path, "w", encoding="utf-8") as f:
                    for c in chunks_payload:
                        f.write(f"--- CHUNK {c['chunk_index']} ---\n")
                        f.write(f"CTX: {c['breadcrumbs']}\n")
                        f.write(c['display_text'] + "\n\n")
                print(f"   💾 Đã lưu file debug tại: {debug_path}")

                # Bước 3: Upsert vào Qdrant
                upsert_batches(chunks_payload)
                
            except Exception as e:
                print(f"   ❌ Lỗi nghiêm trọng khi xử lý file {filename}: {e}")
                # Nếu lỗi, xóa file debug (nếu có) để lần sau chạy lại
                if os.path.exists(debug_path):
                    os.remove(debug_path)
                
    print("\n" + "="*60)
    print("🎉 PIPELINE HOÀN TẤT! HỆ THỐNG ĐÃ SẴN SÀNG PHỤC VỤ.")
    print("="*60)

if __name__ == "__main__":
    run_etl_pipeline()