# Hướng dẫn Deploy Production (Supabase + Render + Vercel + Google OAuth)

Tài liệu hướng dẫn deploy trọn bộ **grounded-cv-jd-tailor** lên Production miễn phí/tiết kiệm mà không ảnh hưởng tới môi trường chạy local.

---

## Bước 1 — Tạo Database trên Supabase (PostgreSQL + `pgvector`)

1. Tạo project mới trên [Supabase](https://supabase.com/).
2. Vào **Database → Extensions**, tìm `vector` (`pgvector`) và bật **Enable** *(backend cũng tự chạy `CREATE EXTENSION IF NOT EXISTS vector` và tự thiết lập `search_path TO public, extensions`)*.
3. Vào **Project Settings → Database → Connection string → URI**, chọn **Transaction Pooler (port `6543`)** hoặc **Session Pooler (port `5432`)** (tương thích IPv4 trên Render):
   ```text
   postgresql://postgres.<project-ref>:<DB_PASSWORD>@aws-0-<region>.pooler.supabase.com:6543/postgres?sslmode=require
   ```
   *(Backend tự động thêm `sslmode=require` và tắt prepared statements `prepare_threshold=None` nên tương thích hoàn toàn với Transaction Pooler 6543.)*

---

## Bước 2 — Deploy Backend (FastAPI) lên Render

Repo đã chuẩn bị sẵn [Dockerfile](Dockerfile) (cài sẵn `fonts-dejavu-core` + `fonts-liberation` để xuất PDF tiếng Việt có dấu trên Linux) và [render.yaml](render.yaml).

1. Trên [Render](https://render.com/), chọn **New → Web Service** (hoặc **New → Blueprint** chọn repo GitHub này để đọc tự động `render.yaml`).
2. Nếu tạo thủ công:
   - **Runtime:** `Docker` (Dockerfile Path: `./Dockerfile`)
   - **Health Check Path:** `/health`
3. Điền các **Environment Variables** trên Render:

| Biến môi trường | Giá trị mẫu |
|---|---|
| `LLM_PROVIDER` | `deepseek` |
| `DEEPSEEK_API_KEY` | `sk-...` |
| `DEEPSEEK_MODEL` | `deepseek-chat` |
| `DEEPSEEK_BASE_URL` | `https://api.deepseek.com` |
| `EMBEDDING_PROVIDER` | `local` |
| `EMBEDDING_MODEL` | `local-hybrid-768` |
| `EMBEDDING_DIM` | `768` |
| `JUDGE_PROVIDER` | `auto` |
| `JUDGE_MODEL` | `deepseek-reasoner` |
| `USE_MOCK_LLM` | `false` |
| `STORAGE_BACKEND` | `pgvector` |
| `DATABASE_URL` | Connection string Supabase ở Bước 1 |
| `FRONTEND_URL` | `https://<ten-app-vercel>.vercel.app` *(cập nhật sau Bước 3, KHÔNG có `/` cuối)* |
| `CORS_ORIGINS` | *(Tùy chọn)* danh sách domain phụ cách nhau dấu phẩy |
| `COOKIE_SECURE` | `true` |
| `JWT_SECRET_KEY` | Chuỗi bí mật ngẫu nhiên dài ≥ 32 ký tự |
| `GOOGLE_CLIENT_ID` | Google OAuth Client ID |
| `GOOGLE_CLIENT_SECRET` | Google OAuth Client Secret |
| `GOOGLE_REDIRECT_URI` | `https://<ten-api-render>.onrender.com/api/auth/google/callback` |
| `ADMIN_EMAILS` | `email_admin_cua_ban@gmail.com` |

4. Sau khi deploy xong, kiểm tra `https://<ten-api-render>.onrender.com/health` trả về `{"status": "ok", ...}`.

---

## Bước 3 — Deploy Frontend (React + Vite) lên Vercel

Repo đã có sẵn [frontend/vercel.json](frontend/vercel.json) để rewrite SPA (`/(.*) → /index.html`), giúp F5 trực tiếp tại `/login`, `/admin`, `/privacy` không bị 404.

1. Trên [Vercel](https://vercel.com/), chọn **Add New → Project** và import repo GitHub.
2. Cấu hình Build:
   - **Root Directory:** `frontend`
   - **Framework Preset:** `Vite`
   - **Build Command:** `npm run build`
   - **Output Directory:** `dist`
3. Thêm **Environment Variable** trên Vercel:
   - `VITE_API_BASE_URL` = `https://<ten-api-render>.onrender.com` *(KHÔNG có `/` ở cuối)*
4. Bấm **Deploy** → lấy URL production `https://<ten-app-vercel>.vercel.app` và quay lại cập nhật biến `FRONTEND_URL` trên Render (Bước 2).

---

## Bước 4 — Cấu hình Google OAuth (Google Cloud Console)

1. Vào **Google Cloud Console → APIs & Services → OAuth consent screen**:
   - **Application home page:** `https://<ten-app-vercel>.vercel.app`
   - **Privacy policy link:** `https://<ten-app-vercel>.vercel.app/privacy` *(ứng dụng đã tạo sẵn trang `/privacy` công khai)*
   - **Authorized domains:** thêm `vercel.app` và `onrender.com` (hoặc custom domain nếu có).
2. Vào **Credentials → OAuth 2.0 Client ID**:
   - **Authorized JavaScript origins:**
     - `http://localhost:5173`
     - `https://<ten-app-vercel>.vercel.app`
   - **Authorized redirect URIs:**
     - `http://localhost:5173/api/auth/google/callback` *(chạy local)*
     - `https://<ten-api-render>.onrender.com/api/auth/google/callback` *(chạy production)*

---

## Lưu ý kỹ thuật đã được xử lý sẵn cho Production
- **Cross-site Auth (Vercel ↔ Render):** Tự động bật `SameSite=None; Secure; HttpOnly` cookie khi `FRONTEND_URL` dùng HTTPS, kết hợp **Bearer Token fallback** (trả qua URL fragment `#token=...` khi Google callback và xóa ngay khỏi thanh địa chỉ) nên hoạt động ổn định trên cả Chrome, Safari, iOS và chế độ ẩn danh chặn 3rd-party cookie.
- **OAuth CSRF State chống lỗi trên Safari:** Tham số `state` của Google OAuth được ký HMAC-SHA256 kèm thời hạn 10 phút bên cạnh state cookie.
- **Render Free Tier Cold Start:** Nếu không có truy cập sau 15 phút, Render sẽ sleep instance; request đầu tiên có thể mất ~20–30 giây để khởi động lại.
