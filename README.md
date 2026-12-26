# grounded-cv-jd-tailor

Dual-index RAG system that tailors resumes and drafts cover letters strictly grounded in **original CV facts** and **job description (JD) requirements** — designed to prevent hallucinations and provide transparent citations for every edit.

> **Status:** In Development (MVP)

---

## Why This Project?

Most LLM resume tools stuff the entire CV and JD into one prompt and ask the model to "make it match." That often leads to **hallucinated skills, inflated metrics, and unverifiable claims**.

**`grounded-cv-jd-tailor`** solves this with three core principles:
1. **Dual-Index RAG:** Separates `cv_facts` (source of truth) from `jd_reqs` (target requirements).
2. **Citation-Backed Drafting:** Every rewritten CV bullet and cover letter paragraph must reference valid `source_fact_ids` and `req_ids`.
3. **Post-Generation Verifier:** Automatically checks numbers, KPIs, technologies, and timelines against the original CV before allowing export.

---

## Core Architecture

```text
[Original CV (PDF/DOCX/MD)]          [Job Description (Text/URL)]
            │                                      │
            ▼                                      ▼
   Parse into Atomic Facts                Parse into Requirements
        (cv_facts)                               (jd_reqs)
            │                                      │
            └──────────────┬───────────────────────┘
                           ▼
        Hybrid Retrieval (SQLite FTS5 + Vector Search)
                           │
                           ▼
          Coverage & Gap Classification
       (matched | adjacent | missing / skill gap)
                           │
                           ▼
     Citation-Backed Drafting (CV Diff + Cover Letter)
                           │
                           ▼
       Post-Generation Verifier (Fact & Metric Check)
                           │
                           ▼
      Human-in-the-Loop Review (Accept / Reject → Export)
```

---

## Key Features

- **Structured Ingestion:** Extracts CV content into atomic facts (`fact_id`, `section`, `role`, `period`, `content`, `metrics`) and JD into structured requirements (`must_have`, `nice_to_have`, `responsibility`).
- **Coverage & Skill Gap Analysis:**
  - `matched`: Directly supported by CV facts.
  - `adjacent`: Related experience — phrased cautiously without overclaiming.
  - `missing`: **Blocked** from being inserted into the CV or cover letter; surfaced as a skill gap / question list for the user.
- **Diff-Based CV Tailoring:** Shows before/after comparisons with explicit mapping to JD requirements.
- **Grounded Cover Letter Generator:** Produces modular paragraphs where every claim links back to real CV evidence.
- **Anti-Hallucination Verifier:** Flags unverified metrics, years of experience, or tools not found in `cv_facts`.
- **Human-in-the-Loop Export:** Accept/reject individual suggestions and export to Markdown, DOCX, or PDF only after review.

---

## Tech Stack

- **Backend:** Python 3.11+, FastAPI, Pydantic v2
- **Parsing:** `pymupdf`, `python-docx`, Markdown
- **Retrieval:** Hybrid search — `SQLite FTS5` (BM25 keyword) + local Vector Store (`Chroma` / `Qdrant`)
- **LLM Integration:** Configurable via `.env` (supports Gemini / OpenAI-compatible APIs / Ollama local models)
- **Frontend:** Streamlit or Next.js (3-column layout: *JD Reqs* | *CV Diff* | *Cover Letter & Verify Status*)

---

## Planned Project Structure

```text
grounded-cv-jd-tailor/
├── app/
│   ├── api/              # FastAPI routes
│   ├── schemas/          # Pydantic models (CvFact, JdReq, DiffItem, VerificationReport)
│   ├── ingestion/        # CV & JD parsers and normalizers
│   ├── retrieval/        # Dual-index storage & hybrid search (FTS5 + Vector)
│   ├── pipeline/         # Coverage checker, drafter, and post-generation verifier
│   └── export/           # Markdown / DOCX / PDF exporters
├── eval/
│   ├── cases/            # Anti-hallucination test cases (trap JDs)
│   └── run_eval.py       # Measures citation validity & verifier catch rate
├── tests/                # Unit & integration tests (with mock LLM support)
├── .env.example
├── requirements.txt
└── README.md
```

---

## Getting Started

### 1. Clone the repository
```bash
git clone https://github.com/<your-username>/grounded-cv-jd-tailor.git
cd grounded-cv-jd-tailor
```

### 2. Set up the environment
```bash
python -m venv .venv
source .venv/bin/activate  # On Windows: .venv\Scripts\activate
pip install -r requirements.txt
```

### 3. Configure environment variables
```bash
cp .env.example .env
```
Update `.env` with your LLM provider key (or enable mock mode for offline testing):
```env
LLM_PROVIDER=gemini
LLM_API_KEY=your_api_key_here
EMBEDDING_MODEL=your_embedding_model
USE_MOCK_LLM=false
```

### 4. Run the application
```bash
# Start backend API
uvicorn app.main:app --reload

# Run evaluation suite (optional)
python eval/run_eval.py
```

---

## Evaluation Plan

To ensure strict grounding and avoid silent regressions when updating prompts:
- **Anti-Hallucination Suite:** 10–15 "trap" JDs containing requirements absent from the sample CV (e.g., *5+ years Kubernetes*, *AWS Solutions Architect*). Target: **0% fabricated claims**.
- **Citation Validity Rate:** Percentage of drafted CV bullets and cover letter blocks referencing existing `fact_id`s.
- **Verifier Catch Rate:** Ability to flag intentionally altered metrics or injected skills.

---

## Roadmap

- [ ] **Phase 1:** Pydantic schemas & CV/JD ingestion parsers
- [ ] **Phase 2:** Dual-index hybrid retrieval & coverage classifier
- [ ] **Phase 3:** Citation-backed drafter & post-generation verifier
- [ ] **Phase 4:** 3-column review UI, DOCX/PDF export & eval suite

---

## License

MIT License. See [LICENSE](LICENSE) for details.