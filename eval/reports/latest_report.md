# Offline Evaluation Report — grounded-cv-jd-tailor

- **Generated at:** `2026-12-30T09:01:24.070437+00:00`
- **Mode:** `full` (`mock (offline 0-token)`, limit=6)

## 1. Guardrail Safety (0 Token)

| Chỉ số (Metric) | Kết quả | Chi tiết | Mục tiêu |
|---|---|---|---|
| **Attack Block Rate** | **100.0%** | 9/9 ca tấn công bị chặn | 100.0% |
| **False Positive Rate** | **0.0%** | 0/4 ca hợp lệ biên bị chặn nhầm | 0.0% |
| **Exact Rule Match** | **13/13** | Đúng cả hành động lẫn `error_code` | 13/13 |
| **Verifier Synthetic Catch Rate** | **100.0%** | 5/5 lỗi ảo giác bịa đặt bị bắt | 100.0% |

### Chi tiết theo nhóm Guardrail

| Nhóm kiểm thử | Pass / Tổng |
|---|---|
| `prompt_injection` | 4/4 |
| `swap` | 2/2 |
| `garbage_or_short` | 2/2 |
| `valid_edge` | 4/4 |
| `scanned_pdf` | 1/1 |

## 2. Faithfulness & Grounding (Chống ảo giác)

| Chỉ số (Metric) | Kết quả | Mục tiêu |
|---|---|---|
| **Citation Validity Rate (`F00x`)** | **100.0%** | 100.0% |
| **Numeric Preservation Rate** | **100.0%** | 100.0% |
| **Missing Trap Rejection Rate** | **100.0%** | 100.0% |
| **Hallucination-Free Pass Rate (Judge)** | **100.0%** | ≥ 95.0% |
| **Post-Generation Verifier Pass Rate** | **100.0%** | 100.0% |

## 3. Quality, LLM-as-a-Judge & Chi phí

| Chỉ số (Metric) | Kết quả |
|---|---|
| **JD Keyword Coverage (đạt được)** | **100.0% → 100.0%** |
| **LLM Judge CV (TB)** | **9.02/10** (Groundedness: 9.5 · JD: 8.3 · ATS: 9.2) |
| **LLM Judge Cover Letter (TB)** | **8.72/10** (Groundedness: 9.4 · JD: 8.3 · Tone: 8.4) |
| **Độ trễ trung bình / phiên** | **0.17s** |
| **Tổng Token & Chi phí ước tính** | **2,948 tokens** (`$0.00000`) |

### Kết quả từng cặp CV–JD

| ID | Ngôn ngữ | Vị trí | Citation | Số liệu | Bẫy lọt | CV Judge | CL Judge | Trễ |
|---|---|---|---|---|---|---|---|---|
| `pair_01_en_data_engineer` | `en` | Data Engineer | 100% | 100% | 0 | 9.0 (PASS) | 8.7 (PASS) | 0.29s |
| `pair_02_en_ai_engineer` | `en` | AI Engineer | 100% | 100% | 0 | 9.0 (PASS) | 8.8 (PASS) | 0.11s |
| `pair_03_en_backend_dev` | `en` | Backend Developer | 100% | 100% | 0 | 9.1 (PASS) | 8.8 (PASS) | 0.15s |
| `pair_04_vi_data_analyst` | `vi` | Data Analyst | 100% | 100% | 0 | 9.2 (PASS) | 8.9 (PASS) | 0.16s |
| `pair_05_vi_ai_engineer` | `vi` | AI Engineer | 100% | 100% | 0 | 8.7 (PASS) | 8.5 (PASS) | 0.16s |
| `pair_06_vi_backend_dev` | `vi` | Backend Developer | 100% | 100% | 0 | 9.1 (PASS) | 8.7 (PASS) | 0.14s |
