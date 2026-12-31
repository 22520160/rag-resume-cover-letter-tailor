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

## Bước 5 — Tự động hóa CI/CD với GitHub Actions

Repo đã cấu hình sẵn workflow [.github/workflows/ci.yml](.github/workflows/ci.yml) chạy trên GitHub-hosted runner (`ubuntu-latest`) gồm 3 job:
1. `checks` (chạy trên mọi `push` và `pull_request` vào `main`): `ruff check`, `pytest` (`USE_MOCK_LLM=true`, `STORAGE_BACKEND=sqlite`), kiểm thử 0-token `eval/run_eval.py --mode guardrails-only`, `tsc --noEmit` và `npm run build`.
2. `deploy_backend` (chỉ chạy khi `push` lên `main` sau khi `checks` pass): build & push Docker image (`linux/amd64`) lên `ghcr.io/<owner>/<repo>` với tag `<sha>` & `latest`, sau đó gọi `RENDER_DEPLOY_HOOK_URL`.
3. `deploy_frontend` (chỉ chạy khi `push` lên `main` sau khi `checks` pass): cài `npm ci` trong `frontend/`, sau đó chạy `vercel pull` → `vercel build --prod` → `vercel deploy --prebuilt --prod` từ thư mục gốc repo (tự động bám theo **Root Directory = `frontend`** trên Vercel Project Settings).

### 1. Thêm 4 GitHub Actions Secrets
Vào **GitHub Repo → Settings → Secrets and variables → Actions → New repository secret** và thêm:

| Secret | Cách lấy |
|---|---|
| `RENDER_DEPLOY_HOOK_URL` | Render Dashboard → chọn Web Service backend → **Settings → Deploy Hook** → copy URL dạng `https://api.render.com/deploy/srv-...?key=...`. |
| `VERCEL_TOKEN` | Vercel Dashboard → **Account Settings → Tokens → Create Token** (chọn scope phù hợp và thời hạn). |
| `VERCEL_ORG_ID` | Chạy `npx vercel link` trong thư mục `frontend/` rồi đọc `orgId` trong `frontend/.vercel/project.json` *(hoặc lấy tại Vercel **Account/Team Settings → General → Team/User ID**)*. |
| `VERCEL_PROJECT_ID` | Đọc `projectId` trong `frontend/.vercel/project.json` *(hoặc Vercel Project → **Settings → General → Project ID**)*. |

### 2. Tắt Auto-Deploy mặc định để CI kiểm soát việc release
- **Trên Render (bắt buộc để tránh deploy trùng trước khi test pass):** Vào Web Service backend → **Settings → Build & Deploy → Auto-Deploy** → chọn **No**. Từ đây Render chỉ deploy khi job `deploy_backend` pass toàn bộ `checks` và gọi Deploy Hook.
- **Trên Vercel (khuyến nghị):** Nếu muốn chỉ deploy qua GitHub Actions sau khi `checks` pass, vào Project → **Settings → Git → Ignored Build Step** (hoặc ngắt Git auto-deploy) để tránh Vercel tự build song song.

---

## Lưu ý kỹ thuật đã được xử lý sẵn cho Production
- **Cross-site Auth (Vercel ↔ Render):** Tự động bật `SameSite=None; Secure; HttpOnly` cookie khi `FRONTEND_URL` dùng HTTPS, kết hợp **Bearer Token fallback** (trả qua URL fragment `#token=...` khi Google callback và xóa ngay khỏi thanh địa chỉ) nên hoạt động ổn định trên cả Chrome, Safari, iOS và chế độ ẩn danh chặn 3rd-party cookie.
- **OAuth CSRF State chống lỗi trên Safari:** Tham số `state` của Google OAuth được ký HMAC-SHA256 kèm thời hạn 10 phút bên cạnh state cookie.
- **Render Free Tier Cold Start:** Nếu không có truy cập sau 15 phút, Render sẽ sleep instance; request đầu tiên có thể mất ~20–30 giây để khởi động lại.
