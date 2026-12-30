# grounded-cv-jd-tailor

Hệ thống **Dual-Index RAG Resume Tailor & Cover Letter Generator** giúp tối ưu CV và soạn thư giới thiệu (Cover Letter) bám sát Job Description (JD) và **tuyệt đối trung thực với sự thật trong CV gốc** — hạn chế tối đa ảo giác (hallucination) nhờ trích dẫn chứng cứ bắt buộc và bộ kiểm chứng hậu sinh (Post-Generation Verifier).

> **Trạng thái:** Hoàn thiện MVP (Phase 1–4) · Đã kiểm thử bằng `pytest` và bộ đánh giá chống bịa đặt (`eval/run_eval.py`)

---

## Tại sao cần dự án này?

Đa số công cụ sửa CV bằng LLM chỉ nhồi toàn bộ CV và JD vào một prompt rồi yêu cầu "viết lại cho khớp", dễ dẫn đến **tự bịa kỹ năng, thổi phồng số liệu/KPI và thêm chứng chỉ không có thật**.

**`grounded-cv-jd-tailor`** giải quyết bài toán này bằng 4 nguyên tắc cốt lõi:
1. **Dual-Index RAG:** Tách biệt hoàn toàn 2 nguồn tri thức — `cv_facts` (nguồn sự thật từ CV gốc) và `jd_reqs` (yêu cầu mục tiêu từ JD).
2. **Phân loại Coverage & Hard Context Isolation:** Chấm từng yêu cầu JD thành `matched` | `adjacent` | `missing`. Các yêu cầu `missing` bị **cách ly hoàn toàn** khỏi bước viết nháp và chỉ đưa ra dưới dạng câu hỏi Skill Gap cho người dùng.
3. **Citation-Backed Drafting:** Mọi bullet CV đề xuất sửa (`DiffItem`) và đoạn thân bài Cover Letter (`CoverLetterBlock`) đều bắt buộc gắn `source_fact_ids` hợp lệ từ `cv_facts`.
4. **Post-Generation Verifier & Human-in-the-Loop:** Tự động kiểm tra ngược citation, số liệu/KPI, mốc năm, công nghệ/kỹ năng và chặn xuất file nếu mục đã duyệt vẫn còn lỗi xác thực.

---

## Kiến trúc hệ thống

```text
[CV gốc (PDF / DOCX / MD / TXT)]      [Job Description (Text)]
               │                                 │
               ▼                                 ▼
   Tách Atomic Facts (cv_facts)       Tách Requirements (jd_reqs)
               │                                 │
               └────────────────┬────────────────┘
                                ▼
  Hybrid Retrieval (PostgreSQL pgvector + tsvector FTS + RRF)
         (có fallback SQLite FTS5 + Vector cho test/offline)
                                │
                                ▼
             Phân loại Coverage & Skill Gap
        (matched | adjacent | missing + câu hỏi gợi ý)
                                │
                                ▼
    Citation-Backed Drafting (CV Diff + Cover Letter Blocks)
              [Loại bỏ hoàn toàn các mục missing]
                                │
                                ▼
       Post-Generation Verifier (Rule-based + LLM NLI)
                                │
                                ▼
  Frontend Streamlit 3 cột (Accept / Reject → Xuất MD/DOCX/PDF)
```

---

## Tính năng chính

- **Structured Ingestion:** Đọc `.pdf` (`pymupdf` có sắp xếp block theo tọa độ + phát hiện PDF scan ít chữ), `.docx` (`python-docx`), `.md`/`.txt`; tách thành `CvFact` (`fact_id`, `section`, `role`, `period`, `content`, `metrics`, `entities`) và `JdReq` (`must_have`, `nice_to_have`, `responsibility`).
- **Dual-Index Hybrid Search:** Kết hợp tìm kiếm ngữ nghĩa (`pgvector` cosine `<=>`) và tìm kiếm từ khóa (`tsvector` / `SQLite FTS5`) bằng thuật toán **Reciprocal Rank Fusion (RRF)** theo từng `session_id`.
- **Coverage & Skill Gap Analysis:**
  - `matched`: Có bằng chứng trực tiếp trong CV.
  - `adjacent`: Có kinh nghiệm tương đương/liền kề (VD: CV có RabbitMQ, JD cần Kafka) — diễn đạt thận trọng, không phóng đại.
  - `missing`: **Cấm đưa vào CV/Cover Letter**, hiển thị câu hỏi gợi ý để người dùng tự xác nhận/bổ sung.
- **Post-Generation Verifier 2 tầng:**
  - *Tầng 1 (Deterministic):* Khóa số liệu/KPI, khóa mốc năm, kiểm tra `source_fact_ids` hợp lệ, phát hiện rò rỉ từ khóa `missing` và công cụ không có trong CV gốc.
  - *Tầng 2 (Semantic NLI):* Dùng LLM kiểm tra chéo tuyên bố bị thổi phồng khi chạy live mode.
- **Frontend 3 cột & Export Gate:** Duyệt Accept / Reject từng `DiffItem` và từng block Cover Letter trên Frontend; chỉ xuất `.md`, `.docx`, `.pdf` (qua `fpdf2`, hỗ trợ font Unicode tiếng Việt trên Windows) cho các mục đã `accepted` và chặn xuất (HTTP 409) nếu còn lỗi `error` chưa xử lý.

---

## Công nghệ sử dụng

- **Backend:** Python 3.11+, FastAPI, Pydantic v2 (`extra="forbid"`)
- **Frontend:** React + TypeScript + Vite + Tailwind CSS (bố cục 3 cột phong cách Linear/Vercel, mặc định Light Mode có nút chuyển Dark Mode, phím tắt `J`/`K`/`A`/`R` và Evidence Popover)
- **LLM & Embedding:** **DeepSeek API** (mặc định `deepseek-chat` qua `https://api.deepseek.com`) + **Local Hybrid Embedding 768 chiều** (không cần API key phụ, không dính rate limit 429), kèm adapter Gemini / OpenAI-compatible và `MockLLMClient` để test offline.
- **Database & Retrieval:** PostgreSQL + `pgvector` + `tsvector` FTS (kèm `SQLite FTS5` fallback cho unit test).
- **Parsing & Export:** `pymupdf`, `python-docx`, `fpdf2` (thuần Python, không cần cài GTK/Cairo trên Windows).

---

## Cấu trúc thư mục

```text
rag-resume-cover-letter-tailor/
├── app/                             # Backend (FastAPI + RAG pipeline)
│   ├── main.py                      # FastAPI entrypoint, CORS, lifespan, /health
│   ├── config.py                    # Cấu hình Pydantic Settings đọc từ .env
│   ├── api/
│   │   ├── deps.py                  # Dependency container (LLM, Embedder, Store, Retriever)
│   │   ├── routes_ingest.py         # POST /ingest/cv, /ingest/cv/text, /ingest/jd
│   │   ├── routes_tailor.py         # GET /sessions/{id}, POST /analyze, /draft, /verify
│   │   └── routes_export.py         # PATCH /sessions/{id}/decisions, POST /export/{md|docx|pdf}
│   ├── schemas/
│   │   ├── facts.py                 # CvFact, JdReq
│   │   ├── tailoring.py             # CoverageItem, DiffItem, CoverLetterBlock
│   │   └── verification.py          # VerificationIssue, VerificationReport, SessionState
│   ├── llm/
│   │   ├── base.py                  # Interface LLMClient & EmbeddingClient
│   │   ├── providers.py             # Gemini & OpenAI-compatible adapters (kèm retry/backoff)
│   │   └── mock_client.py           # MockLLMClient & MockEmbeddingClient chạy offline
│   ├── ingestion/
│   │   ├── file_parser.py           # Đọc PDF / DOCX / Markdown / TXT
│   │   ├── cv_extractor.py          # Tách CV -> atomic CvFact
│   │   └── jd_extractor.py          # Tách JD -> structured JdReq
│   ├── retrieval/
│   │   ├── base.py                  # Interface DualIndexStore
│   │   ├── pgvector_store.py        # PostgreSQL + pgvector + tsvector FTS
│   │   ├── sqlite_store.py          # SQLite FTS5 + Vector fallback
│   │   └── hybrid_retriever.py      # HybridRetriever (RRF)
│   ├── pipeline/
│   │   ├── coverage.py              # Coverage Classifier (matched | adjacent | missing)
│   │   ├── drafter.py               # Citation-Backed Drafter (hard isolation)
│   │   └── verifier.py              # Post-Generation Verifier 2 tầng
│   ├── export/
│   │   ├── markdown_exporter.py     # Lắp ráp bản đã Accept + Export Gate + xuất .md
│   │   ├── docx_exporter.py         # Xuất .docx (python-docx)
│   │   └── pdf_exporter.py          # Xuất .pdf Unicode (fpdf2)
│   └── utils/
│       └── text.py                  # Chuẩn hóa tech alias, trích xuất metrics/years/entities
├── frontend/                        # Frontend (Vite + React + TypeScript + Tailwind CSS, tiếng Việt)
│   ├── src/
│   │   ├── components/              # TopBar, Tutorial 4 bước, EmptyState, Skeleton, 3 cột (JD | CV Diff | Cover & Verify)
│   │   ├── lib/                     # FastAPI client
│   │   └── types/                   # TypeScript types khớp Pydantic schemas
│   └── package.json
├── ui/                              # Prototype Streamlit (tùy chọn)
│   └── streamlit_app.py
├── eval/                            # Bộ đánh giá chống ảo giác (chi tiết xem EVAL.md)
│   ├── fixtures/sample_cv.md
│   ├── cases/trap_jds.json
│   └── run_eval.py
├── tests/
│   └── test_pipeline.py
├── docker-compose.yml               # Khởi chạy nhanh PostgreSQL + pgvector (pg16)
├── EVAL.md                          # Hướng dẫn kiểm thử & kết quả eval
├── pytest.ini
├── requirements.txt
├── .env.example
└── README.md
```

---

## Hướng dẫn cài đặt & chạy

### 1. Thiết lập môi trường ảo `.venv` *(chỉ cần làm 1 lần đầu; nếu máy bạn đã có sẵn `.venv` và đã cài đủ thư viện thì bỏ qua bước này)*
```powershell
python -m venv .venv
.\.venv\Scripts\Activate.ps1        # Windows PowerShell
# source .venv/bin/activate         # macOS / Linux

pip install -r requirements.txt
```

### 2. Khởi chạy PostgreSQL (`pgvector`)
- **Cách A — Chưa có container Postgres:** Dùng file `docker-compose.yml` đi kèm:
  ```powershell
  docker compose up -d
  ```
- **Cách B — Đã có container `pgvector/pgvector:pg16` sẵn:** Tạo database riêng `cv_tailor`:
  ```powershell
  docker exec -it <ten_container> psql -U <user> -d postgres -c "CREATE DATABASE cv_tailor;"
  ```

### 3. Cấu hình file `.env`
Sao chép từ `.env.example` thành `.env` và điền thông tin:
```env
LLM_PROVIDER=deepseek
DEEPSEEK_API_KEY=your_deepseek_api_key_here
DEEPSEEK_MODEL=deepseek-chat
DEEPSEEK_BASE_URL=https://api.deepseek.com

EMBEDDING_PROVIDER=local
EMBEDDING_MODEL=local-hybrid-768
EMBEDDING_DIM=768

USE_MOCK_LLM=false

STORAGE_BACKEND=pgvector
DATABASE_URL=postgresql://postgres:postgres@localhost:5432/cv_tailor
```
*(Mẹo: Đặt `STORAGE_BACKEND=sqlite` nếu muốn chạy thử nhanh không cần bật Docker; đặt `USE_MOCK_LLM=true` nếu muốn test offline không tốn quota API.)*

### 4. Khởi động Backend & Frontend
Mở **2 terminal** chạy song song:

- **Terminal 1 — Backend (FastAPI, cổng `8001`):**
  ```powershell
  # Chưa kích hoạt .venv (gọi trực tiếp từ .venv)
  .\.venv\Scripts\uvicorn.exe app.main:app --reload --port 8001

  # Hoặc nếu đã kích hoạt .venv (terminal hiện (.venv))
  uvicorn app.main:app --reload --port 8001
  ```

- **Terminal 2 — Frontend (React + Vite + Tailwind, cổng `5173`):**
  ```powershell
  cd frontend
  npm install       # Chỉ cần chạy lần đầu
  npm run dev
  ```

Sau khi cả 2 chạy xong:
- **Frontend (sử dụng app):** `http://localhost:5173` *(có sẵn thanh **Quy trình sử dụng nhanh 4 bước** và nút **Hướng dẫn** tương tác trên góc phải)*
- **Backend Healthcheck:** `http://127.0.0.1:8001/health`
- **Backend Swagger API Docs:** `http://127.0.0.1:8001/docs`

---

## License

MIT License.
