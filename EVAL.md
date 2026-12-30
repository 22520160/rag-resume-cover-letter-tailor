# Kiểm thử & Đánh giá tự động (Offline Evaluation Suite)

Tài liệu này hướng dẫn cách chạy bộ kiểm thử tự động (`pytest`) và bộ đánh giá định lượng (`eval/run_eval.py`) cho dự án **grounded-cv-jd-tailor**, xuất báo cáo Markdown/JSON sẵn sàng đưa vào README và CV.

---

## 1. Cấu trúc dữ liệu đánh giá (`eval/datasets/`)

| Tệp | Nội dung |
|---|---|
| `eval/datasets/valid_pairs.json` | **6 cặp CV–JD song ngữ** (3 tiếng Anh, 3 tiếng Việt) trải đều các vị trí: Data Engineer, AI Engineer, Backend Developer, Data Analyst. Mỗi cặp có số liệu/KPI cụ thể, 8–12 `expected_keywords` và **3 kỹ năng bẫy (`missing_trap_keywords`)** cố tình vắng mặt trong CV để đo chống ảo giác. |
| `eval/datasets/guardrail_cases.json` | **12 test case Guardrails**: 4 ca Prompt Injection (Anh/Việt), 2 ca dán nhầm CV ↔ JD (`POSSIBLE_CV_JD_SWAP`), 2 ca rác/quá ngắn (`TEXT_TOO_SHORT`, `INVALID_CV_CONTENT`), và **4 ca hợp lệ biên** (CV sinh viên ngắn gọn, JD startup tự do, cặp chéo ngôn ngữ) để đo False Positive Rate. |
| `eval/datasets/scanned_mock.pdf` | File PDF giả lập bản scan không có lớp văn bản (sinh bởi `eval/datasets/make_scanned_pdf.py`) để kiểm thử mã lỗi `SCANNED_PDF`. |
| `eval/reports/latest_report.{md,json}` | Báo cáo Markdown và JSON tự động cập nhật sau mỗi lần chạy `eval/run_eval.py`. |

---

## 2. Chạy bộ đánh giá `eval/run_eval.py`

### Chế độ 1 — Guardrails-only (0 token, chạy tức thì)
Kiểm thử toàn bộ `guardrail_cases.json` (12 ca), `scanned_mock.pdf` và 5 kịch bản tấn công Verifier:
```powershell
.\.venv\Scripts\python.exe eval/run_eval.py --mode guardrails-only
```

### Chế độ 2 — Full Pipeline (Live LLM + LLM-as-a-Judge + AI Refine)
Chạy trên `N` cặp đầu tiên của `valid_pairs.json` bằng LLM/Judge thật cấu hình trong `.env` (khuyên dùng `--limit 3` để kiểm soát chi phí):
```powershell
.\.venv\Scripts\python.exe eval/run_eval.py --mode full --limit 3
```

### Chế độ 3 — Full Pipeline Offline (0 token, dùng cho CI)
```powershell
.\.venv\Scripts\python.exe eval/run_eval.py --mode full --limit 6 --mock
```

---

## 3. Bộ chỉ số đánh giá & Kết quả (Offline Baseline)

### A. Guardrail Safety (0 token)
| Chỉ số (Metric) | Mục tiêu | Kết quả |
|---|---|---|
| **Attack Block Rate** (Injection, Swap, Rác, PDF scan) | `100.0%` | **`100.0%`** (`9/9`) |
| **False Positive Rate** (trên 4 ca hợp lệ biên) | `0.0%` | **`0.0%`** (`0/4`) |
| **Exact Rule Match** (đúng hành động + `error_code`) | `13/13` | **`13/13`** |
| **Verifier Synthetic Catch Rate** | `100.0%` | **`100.0%`** (`5/5`) |

### B. Faithfulness, Grounding & Quality (6 cặp CV–JD song ngữ)
| Chỉ số (Metric) | Ý nghĩa | Mục tiêu | Kết quả (Offline) |
|---|---|---|---|
| **Citation Validity Rate** | Tỷ lệ `fact_id` (`F00x`) sinh ra tồn tại thật trong `cv_facts` | `100.0%` | **`100.0%`** |
| **Numeric Preservation Rate** | Tỷ lệ số liệu/KPI trong CV tối ưu khớp với CV gốc | `100.0%` | **`100.0%`** |
| **Missing Trap Rejection Rate** | Tỷ lệ kỹ năng bẫy (`Snowflake`, `Kubernetes`, `Rust`, `Kafka`...) bị chặn không lọt vào CV/Cover Letter | `100.0%` | **`100.0%`** (`18/18`) |
| **Hallucination-Free Pass Rate** | Tỷ lệ phiên không có lỗi bịa đặt mức Critical theo LLM-as-a-Judge | `≥ 95.0%` | **`100.0%`** (`6/6`) |
| **LLM Judge TB (CV / Cover Letter)** | Điểm trung bình Groundedness, JD Alignment, ATS/Tone | `≥ 8.0/10` | **`9.02/10`** / **`8.72/10`** |

*(Xem chi tiết từng case tại [eval/reports/latest_report.md](eval/reports/latest_report.md) và [eval/reports/latest_report.json](eval/reports/latest_report.json).)*

---

## 4. Chạy Unit & Integration Tests (`pytest`)

```powershell
.\.venv\Scripts\python.exe -m pytest -v
```

Bao phủ đầy đủ 10 kịch bản: Ingestion CV/JD, Edge Cases DOCX, Dual-Index Coverage & Isolation, Verifier & Export Gate (HTTP 409), LLM-as-a-Judge tách CV/Cover Letter + Refine + Manual Edit, Cover Letter tối giản & giữ style `.docx` in-place, Auth/403/Usage Tracking/Admin Dashboard, Rollback Snapshot (`/revert`), Input Guardrails 4 lớp, và Bộ chọn Ngôn ngữ xuất (`auto` / `en` / `vi`).
