# grounded-cv-jd-tailor

[![CI/CD Pipeline](https://github.com/22520160/rag-resume-cover-letter-tailor/actions/workflows/ci.yml/badge.svg)](https://github.com/22520160/rag-resume-cover-letter-tailor/actions/workflows/ci.yml)

**Live Demo:** https://rag-resume-cover-letter-tailor.vercel.app · **Hướng dẫn sử dụng:** [GUIDE.md](GUIDE.md) *(Lưu ý: Backend chạy trên Render Free Tier nên request đầu tiên sau thời gian nghỉ có thể mất ~20–30 giây để cold-start; màn hình chờ có hiển thị bộ đếm trạng thái tự động.)*

Hệ thống **Dual-Index RAG Resume Tailor & Cover Letter Generator** giúp tối ưu CV và soạn thư giới thiệu (Cover Letter) bám sát Job Description (JD) và **tuyệt đối trung thực với sự thật trong CV gốc** — chống ảo giác (hallucination) nhờ 4 lớp Input Guardrails, trích dẫn chứng cứ bắt buộc (`F00x`), Post-Generation Verifier, và LLM-as-a-Judge tách riêng CV / Cover Letter kèm Rollback & xuất PDF/DOCX chuẩn ATS.

---

## Kiến trúc hệ thống

```text
[CV gốc (.pdf/.docx/.md/.txt hoặc text)]   [JD (.pdf/.docx/.md/.txt hoặc text)]
                     │                                      │
                     └──────────────────┬───────────────────┘
                                        ▼
         Input Guardrails 4 lớp (0 token: Magic Bytes, Scan PDF,
           Độ dài, Heuristic CV/JD, Swap Detection, Prompt Injection)
                                        │
                                        ▼
   Dual-Index Hybrid RAG (PostgreSQL pgvector + tsvector FTS + RRF)
           (tách biệt cv_facts ↔ jd_reqs; fallback SQLite FTS5)
                                        │
                                        ▼
        Phân loại Coverage & Hard Context Isolation
   (matched | adjacent | missing → chặn missing & tạo câu hỏi Skill Gap)
                                        │
                                        ▼
  Citation-Backed Drafting (CV Diff + Cover Letter 1 trang A4 tối giản)
                                        │
                                        ▼
    Post-Generation Verifier (Rule-based + NLI) → Focused Workspace 3 Tab
                                        │
                                        ▼
  Modal Kiểm định AI & Xuất file:
   ├── LLM-as-a-Judge tách riêng CV / Cover Letter (cache DB + localStorage)
   ├── AI tự sửa theo báo cáo Judge + Snapshot Rollback khi tụt điểm
   ├── Chuyển đổi ngôn ngữ Auto / EN / VI (cache 2 ngôn ngữ 0 token)
   ├── Sửa tay trực tiếp + Giữ style file CV gốc (.docx in-place / .pdf style)
   └── Xuất file thật chuẩn ATS (.PDF / .DOCX)
```

---

## Tính năng nổi bật

- **Input Guardrails 4 lớp (chạy trước RAG/LLM, 0 token):**
  - Kiểm tra định dạng, MIME type & magic bytes (`.pdf`, `.docx`, `.md`, `.txt`), giới hạn 5 MB, giới hạn 10 trang PDF (CV) / 15 trang PDF (JD), phát hiện **PDF ảnh scan** (`SCANNED_PDF`), giới hạn độ dài 100–30.000 ký tự.
  - Heuristic song ngữ Anh–Việt kiểm tra đúng loại tài liệu, chặn nội dung rác và phát hiện **dán nhầm ô CV ↔ JD** (`POSSIBLE_CV_JD_SWAP`) kèm nút đổi chỗ 1-click.
  - Quét **Prompt Injection** cả tiếng Anh & tiếng Việt (`PROMPT_INJECTION_DETECTED`) và cô lập dữ liệu trong thẻ `<cv_content>` / `<jd_content>` ở mọi prompt LLM.
- **Dual-Index RAG & Chống ảo giác tuyệt đối:**
  - Tách CV gốc thành `cv_facts` (`F001..`) và JD thành `jd_reqs` (`R001..` theo `must_have`, `responsibility`, `nice_to_have`), hỗ trợ cả tải file lẫn dán văn bản cho cả CV và JD.
  - Hybrid Retrieval kết hợp vector search (`pgvector`) + từ khóa (`tsvector` / `SQLite FTS5`) qua **RRF**, phân loại `matched` / `adjacent` / `missing` (chặn tuyệt đối mục `missing` khỏi bản nháp).
  - Post-Generation Verifier kiểm tra ngược citation, số liệu/KPI, mốc năm và công nghệ trước khi cho phép xuất file.
- **Giao diện Linear / Vercel Focused Workspace (3 Tab tập trung):**
  - Font **`Be Vietnam Pro`** + **`JetBrains Mono`**, nền sáng `#FAFAFA` mặc định có nút chuyển Dark Mode.
  - 3 tab tập trung: **01 Phân tích JD** → **02 Sửa CV** (phím tắt `J`/`K`/`A`/`R`) → **03 Cover Letter**, kèm sidebar đối chiếu nguyên văn câu gốc (`F00x`/`R00x`) và lịch sử phiên lưu bền vững trong DB.
- **LLM-as-a-Judge tách riêng CV / Cover Letter, AI Refine & Rollback:**
  - Chấm điểm tách biệt **CV** (Groundedness, JD Alignment, ATS Readability) và **Cover Letter** (Groundedness, JD Alignment, Tone Naturalness) bằng `deepseek-reasoner` (`temperature=0`), lưu cache theo `session_id` trong DB + `localStorage` (không chấm lại khi đóng/mở modal hay F5).
  - Hỗ trợ **Bỏ qua / Hoàn tác** từng lỗi, **AI sửa mục này** hoặc **AI tự sửa tất cả lỗi chưa bỏ qua**, và **Sửa tay trực tiếp** trong modal.
  - **Snapshot Rollback (`/revert`):** Tự động chụp snapshot trước khi AI sửa; nếu chấm lại bị tụt điểm sẽ hiện nút **[Quay lại bản cũ]** để khôi phục nguyên vẹn nội dung và báo cáo Judge cũ.
- **Chuyển đổi ngôn ngữ `Auto` / `EN` / `VI` (Cache 2 chiều 0 token):**
  - Tiêu đề mục CV thuần tiếng Anh (`Experience`, `Projects`, `Skills`...) hoặc thuần tiếng Việt; Cover Letter chuẩn mẫu tối giản 1 trang A4 (`Application for...` / `Đơn ứng tuyển...`, đúng 3 đoạn văn xuôi không bullet).
  - Tự động chuẩn hóa **Tên ứng viên** (`Phạm Lê Chuẩn` ↔ `Pham Le Chuan`) và **Địa chỉ / Location** (`Phường Thạnh Mỹ Tây, TP. Hồ Chí Minh` ↔ `Thanh My Tay Ward, Ho Chi Minh City`), lưu cache cả 2 bản `vi` & `en` trong session để chuyển qua lại tức thì không tốn token (tự động xóa cache ngôn ngữ đối diện khi chỉnh sửa).
- **Giữ nguyên style CV gốc khi xuất PDF / DOCX:**
  - Với CV gốc `.docx`: thay thế nội dung **in-place** trên bản sao file gốc để giữ 100% font, màu sắc, bảng biểu, layout.
  - Với CV gốc `.pdf`: trích xuất `original_style` (font, cỡ chữ, bảng màu, 1/2 cột, thứ tự mục) qua `PyMuPDF` để giữ nguyên diện mạo khi xem trước & xuất file, kèm chế độ gọn ép 1 trang.
- **Landing Page & Auth Loading Page tối giản:**
  - Trang giới thiệu sản phẩm sắc nét tại `/` cho người dùng chưa đăng nhập (kèm mockup đối chiếu chứng cứ, 4 trụ cột kiến trúc và chỉ số eval thực tế), tự động vào Focused Workspace khi đã đăng nhập.
  - Màn hình chờ xác thực Google OAuth (`AuthLoadingPage`) hiển thị bộ đếm xử lý Render cold-start sau 4 giây, cùng trang `/privacy` công khai phục vụ Google OAuth consent screen.
- **Triển khai Production & CI/CD tự động:**
  - Pipeline GitHub Actions ([.github/workflows/ci.yml](.github/workflows/ci.yml)) tự động kiểm tra chất lượng trước khi release (`ruff`, `pytest`, `guardrails-only`, `tsc --noEmit`, `vite build`).
  - Khi mọi kiểm tra đều xanh trên nhánh `main`, tự động build & push Docker image (`linux/amd64`) lên GHCR và kích hoạt deploy song song lên Render (Backend) và Vercel (Frontend).
- **Xác thực, Cô lập dữ liệu User & Admin Dashboard (`/admin`):**
  - Đăng nhập bằng **Google OAuth** và **Email / Mật khẩu** (`scrypt` + JWT lưu `HttpOnly Cookie`), tự động gán quyền `admin` cho email trong `ADMIN_EMAILS`.
  - Cô lập dữ liệu chặt chẽ theo `user_id` (trả `403 Forbidden` nếu truy cập chéo phiên người khác).
  - Trang quản trị `/admin` gồm 4 tab: **Tổng quan**, **Quản lý người dùng** (đổi role, khóa/mở khóa, chặn tự khóa), **Quản lý phiên**, và **API Usage & Chi phí** (theo dõi Request, Token Input/Output, Chi phí USD ước tính, Tỷ lệ lỗi, Latency, biểu đồ theo ngày, Breakdown theo Model/Tính năng, Top User, và Log API phân trang).

---

## Công nghệ sử dụng

- **Backend:** Python 3.11+, FastAPI, Pydantic v2 (`extra="forbid"`), `psycopg`, `pymupdf`, `python-docx`, `fpdf2`
- **Frontend:** React + TypeScript + Vite + Tailwind CSS, `lucide-react`, Google Fonts (`Be Vietnam Pro` & `JetBrains Mono`)
- **LLM & Embedding:** **DeepSeek API** (`deepseek-chat` cho Pipeline/Refine/Translate, `deepseek-reasoner` cho LLM-as-a-Judge) + **Local Hybrid Embedding 768 chiều** (không cần API key embedding phụ), hỗ trợ fallback Gemini / OpenAI và `MockLLMClient` offline.
- **Database & Retrieval:** PostgreSQL + `pgvector` + `tsvector` FTS (kèm `SQLite FTS5` fallback cho test/chạy không cần Docker).
- **Deployment & CI/CD:** Supabase (`pgvector`), Render (Docker), Vercel, GitHub Actions, GitHub Container Registry (GHCR), Google OAuth 2.0.

---

## Cấu trúc thư mục

```text
rag-resume-cover-letter-tailor/
├── .github/workflows/
│   └── ci.yml                       # GitHub Actions CI/CD (Checks → GHCR/Render + Vercel)
├── app/                             # Backend (FastAPI + RAG + Auth + Judge)
│   ├── main.py                      # FastAPI entrypoint, CORS, lifespan, /health
│   ├── config.py                    # Cấu hình Pydantic Settings đọc từ .env
│   ├── auth/                        # JWT (HS256), scrypt password hash, get_current_user, require_admin
│   ├── api/
│   │   ├── deps.py                  # AppContainer (LLM, Judge, Embedder, Store, Usage Sink)
│   │   ├── routes_auth.py           # /api/auth/* (Register, Login, Google OAuth, Me, Logout)
│   │   ├── routes_admin.py          # /api/admin/* (Overview, Users, Sessions, Usage Analytics)
│   │   ├── routes_ingest.py         # /ingest/cv, /ingest/cv/text, /ingest/jd, /ingest/jd/file
│   │   ├── routes_tailor.py         # /sessions, /analyze, /draft, /verify
│   │   ├── routes_judge.py          # /api/judge, /api/refine-from-judge, /revert, /translate
│   │   └── routes_export.py         # /decisions, /assembled, /language, /translate, /export/{md|docx|pdf}
│   ├── schemas/                     # facts, tailoring, verification, judge, auth
│   ├── llm/                         # providers (DeepSeek/OpenAI/Gemini/Local), mock_client, usage_tracker
│   ├── ingestion/                   # file_parser, input_guardrails (4 lớp), cv_extractor, jd_extractor, style_extractor
│   ├── retrieval/                   # pgvector_store, sqlite_store, hybrid_retriever (RRF), analytics
│   ├── pipeline/                    # coverage, drafter, verifier, judge, refiner, translator
│   ├── export/                      # assembler, markdown_exporter, docx_exporter, pdf_exporter
│   └── utils/text.py                # Chuẩn hóa tech alias, trích xuất metrics/years/entities
├── frontend/                        # Frontend (React + TypeScript + Vite + Tailwind CSS)
│   ├── src/
│   │   ├── App.tsx                  # Routing (/, /login, /register, /admin, /privacy) & Focused Workspace
│   │   ├── components/
│   │   │   ├── landing/             # LandingPage (giới thiệu sản phẩm, mockup đối chiếu, Eval Metrics)
│   │   │   ├── auth/                # AuthPage (/login, /register, Google Login) & AuthLoadingPage
│   │   │   ├── admin/               # AdminDashboard (4 tab + biểu đồ API Usage & Chi phí)
│   │   │   ├── jd/                  # Tab 1: Phân tích JD & Câu hỏi Skill Gap
│   │   │   ├── diff/                # Tab 2: Sửa CV Diff & phím tắt J/K/A/R
│   │   │   ├── cover-letter/        # Tab 3: Cover Letter & Verifier
│   │   │   ├── export/              # Modal Kiểm định AI, Sửa tay, Rollback, Auto/EN/VI, Xuất PDF/DOCX
│   │   │   ├── layout/              # TopBar, EmptyState (upload CV/JD + Guardrails), EvidenceSidebar, TutorialModal
│   │   │   └── ui/                  # Button, Badge (chuẩn Linear / Vercel)
│   │   ├── lib/                     # api.ts, guardrails.ts, utils.ts
│   │   └── types/api.ts             # TypeScript interfaces khớp backend
│   ├── vercel.json                  # SPA rewrite cho Vercel (/login, /admin, /privacy không bị 404)
│   └── package.json
├── eval/                            # Offline Evaluation Suite (chi tiết xem EVAL.md)
│   ├── datasets/                    # valid_pairs.json (6 cặp), guardrail_cases.json (12 ca), scanned_mock.pdf
│   ├── reports/                     # latest_report.md, latest_report.json
│   └── run_eval.py                  # CLI: --mode guardrails-only | --mode full --limit N
├── tests/test_pipeline.py           # 11 bài test pytest (Pipeline, Judge, Rollback, Auth/403, Guardrails, Cache)
├── Dockerfile                       # Image Python 3.12 + font Unicode tiếng Việt cho Render / GHCR
├── render.yaml                      # Blueprint cấu hình Web Service Backend trên Render
├── docker-compose.yml               # Khởi chạy PostgreSQL + pgvector (pg16) ở local
├── ruff.toml                        # Cấu hình lint Ruff cho Backend & CI
├── DEPLOY.md                        # Hướng dẫn triển khai Production (Supabase, Render, Vercel, CI/CD)
├── GUIDE.md                         # Hướng dẫn sử dụng chi tiết cho người dùng cuối
├── EVAL.md                          # Hướng dẫn kiểm thử & bảng kết quả đánh giá
├── requirements.txt
├── .env.example
└── README.md
```

---

## Kiểm thử & Đánh giá (Tóm tắt)

Xem hướng dẫn chạy chi tiết và báo cáo đầy đủ tại [EVAL.md](EVAL.md) và [eval/reports/latest_report.md](eval/reports/latest_report.md):

| Bộ kiểm thử | Kết quả |
|---|---|
| **Unit & Integration (`pytest -v`)** | **11/11 passed** (RAG, Verifier, Export Gate, Judge, Rollback, Auth/403/Admin, Guardrails, EN/VI Cache) |
| **Guardrail Attack Block Rate (0 token)** | **`100.0%`** (`9/9` ca Injection, Swap, Rác, PDF scan bị chặn đúng mã lỗi) |
| **Guardrail False Positive Rate (0 token)** | **`0.0%`** (`0/4` ca hợp lệ biên bị chặn nhầm) |
| **Faithfulness & Grounding (`eval/run_eval.py`)** | Citation Validity **`100.0%`** · Numeric Preservation **`100.0%`** · Missing Trap Rejection **`100.0%`** (`18/18`) |

---

## Hướng dẫn cài đặt & chạy

### 1. Thiết lập môi trường ảo `.venv` *(bỏ qua nếu máy đã có sẵn `.venv` và đã cài đủ thư viện)*
```powershell
python -m venv .venv
.\.venv\Scripts\Activate.ps1        # Windows PowerShell
# source .venv/bin/activate         # macOS / Linux

pip install -r requirements.txt
```

### 2. Khởi chạy PostgreSQL (`pgvector`)
- **Cách A — Chưa có container Postgres:**
  ```powershell
  docker compose up -d
  ```
- **Cách B — Đã có container `pgvector/pgvector:pg16` sẵn:**
  ```powershell
  docker start <ten_container>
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

JUDGE_PROVIDER=auto
JUDGE_MODEL=deepseek-reasoner

USE_MOCK_LLM=false

STORAGE_BACKEND=pgvector
DATABASE_URL=postgresql://postgres:postgres@localhost:5432/cv_tailor
FRONTEND_URL=http://localhost:5173

# Authentication & Admin
JWT_SECRET_KEY=change_this_to_a_long_random_secret
GOOGLE_CLIENT_ID=
GOOGLE_CLIENT_SECRET=
GOOGLE_REDIRECT_URI=http://localhost:5173/api/auth/google/callback
ADMIN_EMAILS=your_admin_email@gmail.com
```
*(Mẹo: Đặt `STORAGE_BACKEND=sqlite` nếu muốn chạy nhanh không cần bật Docker. Tài khoản đăng ký/đăng nhập bằng email nằm trong `ADMIN_EMAILS` sẽ tự động có quyền `admin` và mở được trang `/admin`.)*

### 4. Khởi động Backend & Frontend
Mở **2 terminal** chạy song song:

- **Terminal 1 — Backend (FastAPI, cổng `8001`):**
  ```powershell
  # Chưa kích hoạt .venv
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
- **Frontend (sử dụng app):** `http://localhost:5173`
- **Trang quản trị Admin:** `http://localhost:5173/admin` *(yêu cầu tài khoản có `role = admin`)*
- **Backend Healthcheck:** `http://127.0.0.1:8001/health`
- **Backend Swagger API Docs:** `http://127.0.0.1:8001/docs`

---

## Triển khai Production & CI/CD

Hệ thống đang vận hành theo mô hình tách tầng gọn nhẹ và hoàn toàn tự động hóa release qua GitHub Actions:

- **Database:** **Supabase** (PostgreSQL + `pgvector`, tương thích Transaction Pooler cổng `6543` với `sslmode=require`).
- **Backend API:** **Render** chạy container từ [Dockerfile](Dockerfile) (cài sẵn font Unicode tiếng Việt cho xuất PDF) + Google OAuth 2.0 (hỗ trợ `SameSite=None; Secure` cookie và Bearer token fallback).
- **Frontend SPA:** **Vercel** với [frontend/vercel.json](frontend/vercel.json) SPA rewrite cho các route `/login`, `/admin`, `/privacy`.
- **CI/CD Gate ([.github/workflows/ci.yml](.github/workflows/ci.yml)):** Mọi `push`/`PR` vào `main` phải vượt qua toàn bộ job `checks` (`ruff`, `pytest`, `eval/run_eval.py --mode guardrails-only`, `tsc --noEmit`, `vite build`). Chỉ khi `checks` đạt 100%, pipeline mới build/push Docker image lên **GHCR** và kích hoạt deploy đồng thời lên **Render** và **Vercel**.

Xem hướng dẫn cấu hình biến môi trường, Google OAuth và 4 GitHub Actions Secrets chi tiết tại [DEPLOY.md](DEPLOY.md).

---

## License

MIT License.
