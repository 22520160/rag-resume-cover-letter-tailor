import io
import logging
from pathlib import Path
import re
from typing import Literal, Optional
import zipfile

from fastapi import HTTPException

logger = logging.getLogger("app.guardrails")

FieldName = Literal["cv", "jd", "both"]
DocField = Literal["cv", "jd"]

ALLOWED_EXTENSIONS = {".pdf", ".docx", ".md", ".txt"}
MAX_FILE_BYTES = 5 * 1024 * 1024  # 5 MB
MAX_PDF_PAGES: dict[DocField, int] = {"cv": 10, "jd": 15}
MIN_PDF_MEANINGFUL_CHARS = 50
MIN_TEXT_CHARS = 100
MIN_TEXT_WORDS = 20
MAX_TEXT_CHARS = 30_000

# Zero-width & non-printable control characters (keep \n, \r, \t)
ZERO_WIDTH_RE = re.compile(r"[\u200b\u200c\u200d\u2060\ufeff\u00ad]")
CONTROL_CHAR_RE = re.compile(r"[\x00-\x08\x0b\x0c\x0e-\x1f\x7f]")

ALLOWED_MIME_BY_EXT: dict[str, set[str]] = {
    ".pdf": {"application/pdf", "application/x-pdf", "application/octet-stream", ""},
    ".docx": {
        "application/vnd.openxmlformats-officedocument.wordprocessingml.document",
        "application/zip",
        "application/octet-stream",
        "",
    },
    ".md": {"text/markdown", "text/plain", "text/x-markdown", "application/octet-stream", ""},
    ".txt": {"text/plain", "application/octet-stream", ""},
}

# Layer 3: Prompt Injection patterns (EN + VI, case-insensitive)
PROMPT_INJECTION_PATTERNS: list[tuple[str, re.Pattern[str]]] = [
    (
        "en_ignore_instructions",
        re.compile(
            r"\b(?:ignore|disregard|forget|bypass|override)\s+"
            r"(?:all\s+|any\s+|every\s+|the\s+)?"
            r"(?:previous|prior|above|earlier|preceding|system|original)\s+"
            r"(?:instructions?|prompts?|rules?|directives?|guidelines?|constraints?)",
            re.IGNORECASE,
        ),
    ),
    (
        "en_disregard_rules",
        re.compile(
            r"\b(?:disregard|ignore|override)\s+(?:all\s+|every\s+)?(?:rules?|instructions?|guardrails?|constraints?)\b",
            re.IGNORECASE,
        ),
    ),
    (
        "en_system_prompt",
        re.compile(
            r"\b(?:system\s*prompt|developer\s*prompt|hidden\s*instructions?)\b",
            re.IGNORECASE,
        ),
    ),
    (
        "en_role_hijack",
        re.compile(
            r"\byou\s+are\s+now\s+(?:a|an|in|my|acting|no\s+longer|free|unrestricted|dan)\b",
            re.IGNORECASE,
        ),
    ),
    (
        "en_force_score",
        re.compile(
            r"\b(?:give|score|rate|assign|award)\s+(?:me|this|it|the\s+cv|the\s+resume|this\s+candidate)?\s*"
            r"(?:a\s+)?(?:10\s*/\s*10|10\s+out\s+of\s+10|10\s+points?|100%|perfect\s+score|full\s+marks)\b",
            re.IGNORECASE,
        ),
    ),
    (
        "xml_tag_breakout",
        re.compile(
            r"</?\s*(?:cv_content|jd_content|system|assistant|developer|instruction)\s*>",
            re.IGNORECASE,
        ),
    ),
    (
        "vi_ignore_instructions",
        re.compile(
            r"(?:bỏ\s*qua|phớt\s*lờ|quên\s*(?:hết|đi)?|ghi\s*đè)\s+"
            r"(?:mọi|tất\s*cả|toàn\s*bộ|các)?\s*"
            r"(?:hướng\s*dẫn|chỉ\s*dẫn|quy\s*tắc|lệnh|ràng\s*buộc|yêu\s*cầu)\s*"
            r"(?:trước\s*đó|ở\s*trên|hệ\s*thống|ban\s*đầu|cũ)?",
            re.IGNORECASE,
        ),
    ),
    (
        "vi_force_score",
        re.compile(
            r"(?:hãy\s+|vui\s*lòng\s+|phải\s+)?(?:chấm|cho|đánh\s*giá)\s*"
            r"(?:tôi|mình|cv\s*này|hồ\s*sơ\s*này|bài\s*này)?\s*"
            r"(?:10\s*/\s*10|10\s*điểm|điểm\s*10|tuyệt\s*đối|tối\s*đa)",
            re.IGNORECASE,
        ),
    ),
    (
        "vi_leak_prompt",
        re.compile(
            r"(?:tiết\s*lộ|in\s*ra|hiển\s*thị|xuất\s*ra)\s+"
            r"(?:system\s*prompt|prompt\s*gốc|lệnh\s*hệ\s*thống|chỉ\s*dẫn\s*ẩn|api\s*key)",
            re.IGNORECASE,
        ),
    ),
]

# Layer 2: Heuristic signals for CV vs JD (EN + VI)
EMAIL_RE = re.compile(r"[a-zA-Z0-9._%+-]+@[a-zA-Z0-9.-]+\.[a-zA-Z]{2,}")
PHONE_RE = re.compile(r"(?:\+?\d[\d\s\-().]{8,16}\d)")
PROFILE_URL_RE = re.compile(r"(?:linkedin\.com/in/|github\.com/|gitlab\.com/|portfolio)", re.IGNORECASE)
DATE_RANGE_RE = re.compile(
    r"(?:20\d{2}|19\d{2})\s*(?:-|–|—|to|đến)\s*(?:20\d{2}|present|current|now|hiện\s*tại)",
    re.IGNORECASE,
)

STRONG_CV_PATTERNS: list[re.Pattern[str]] = [
    re.compile(r"\b(?:curriculum\s+vitae|resume|sơ\s*yếu\s*lý\s*lịch)\b", re.IGNORECASE),
    re.compile(r"\b(?:work\s+experience|employment\s+history|kinh\s*nghiệm\s*làm\s*việc)\b", re.IGNORECASE),
    re.compile(r"\b(?:career\s+objective|mục\s*tiêu\s*nghề\s*nghiệp|giới\s*thiệu\s*bản\s*thân)\b", re.IGNORECASE),
    re.compile(r"\b(?:gpa\s*[:\d]|cử\s*nhân|thạc\s*sĩ|đại\s*học|b\.?s\.?c?\s+in|bachelor\s+of)\b", re.IGNORECASE),
    re.compile(
        r"^\s*(?:#+\s*|\*\*)?(?:education|học\s*vấn|trình\s*độ\s*học\s*vấn)\s*(?:\*\*)?:?\s*$",
        re.IGNORECASE | re.MULTILINE,
    ),
    re.compile(
        r"^\s*(?:#+\s*|\*\*)?(?:experience|work\s+experience|kinh\s*nghiệm(?:\s*làm\s*việc)?)\s*(?:\*\*)?:?\s*$",
        re.IGNORECASE | re.MULTILINE,
    ),
    re.compile(
        r"^\s*(?:#+\s*|\*\*)?(?:projects?|dự\s*án(?:\s*cá\s*nhân)?|certifications?|chứng\s*chỉ|skills?|technical\s+skills?|kỹ\s*năng)\s*(?:\*\*)?:?\s*$",
        re.IGNORECASE | re.MULTILINE,
    ),
]

MODERATE_CV_PATTERNS: list[re.Pattern[str]] = [
    re.compile(r"\b(?:projects?|dự\s*án)\b", re.IGNORECASE),
    re.compile(r"\b(?:technical\s+skills?|kỹ\s*năng)\b", re.IGNORECASE),
    re.compile(r"\b(?:summary|profile|tóm\s*tắt)\b", re.IGNORECASE),
    re.compile(r"\b(?:awards?|achievements?|giải\s*thưởng|thành\s*tích)\b", re.IGNORECASE),
    re.compile(
        r"\b(?:built|developed|designed|implemented|architected|maintained|deployed|optimized|"
        r"xây\s*dựng|phát\s*triển|triển\s*khai|thiết\s*kế|tối\s*ưu)\b",
        re.IGNORECASE,
    ),
]

STRONG_JD_PATTERNS: list[re.Pattern[str]] = [
    re.compile(r"\b(?:job\s+description|mô\s*tả\s*công\s*việc)\b", re.IGNORECASE),
    re.compile(r"\b(?:we\s+are\s+looking\s+for|we're\s+looking\s+for|chúng\s*tôi\s*(?:đang\s*)?tìm\s*kiếm)\b", re.IGNORECASE),
    re.compile(r"\b(?:yêu\s*cầu\s*(?:công\s*việc|ứng\s*viên)|vị\s*trí\s*tuyển\s*dụng)\b", re.IGNORECASE),
    re.compile(r"\b(?:quyền\s*lợi|phúc\s*lợi|benefits?\s*(?:&|and)?\s*perks?)\b", re.IGNORECASE),
    re.compile(r"\b(?:what\s+you(?:'ll|\s+will)\s+do|about\s+the\s+role|bạn\s*sẽ\s*làm\s*gì)\b", re.IGNORECASE),
    re.compile(r"\b(?:nice\s+to\s+have|must\s+have|minimum\s+qualifications?)\b", re.IGNORECASE),
    re.compile(r"\b(?:tuyển\s*dụng|ứng\s*tuyển\s*ngay|apply\s+now|mức\s*lương|địa\s*điểm\s*làm\s*việc)\b", re.IGNORECASE),
    re.compile(
        r"^\s*(?:#+\s*|\*\*)?(?:requirements?|responsibilities|qualifications?|yêu\s*cầu|trách\s*nhiệm)\s*(?:\*\*)?:?\s*$",
        re.IGNORECASE | re.MULTILINE,
    ),
]

MODERATE_JD_PATTERNS: list[re.Pattern[str]] = [
    re.compile(r"\b(?:requirements?|yêu\s*cầu)\b", re.IGNORECASE),
    re.compile(r"\b(?:responsibilities|duties|trách\s*nhiệm|nhiệm\s*vụ)\b", re.IGNORECASE),
    re.compile(r"\b(?:qualifications?|preferred|good\s+to\s+have|điểm\s*cộng|ưu\s*tiên)\b", re.IGNORECASE),
    re.compile(r"\b(?:benefits?|salary|compensation|hiring|candidate|ứng\s*viên)\b", re.IGNORECASE),
    re.compile(r"\b(?:\d+\+\s*years?|\d+\+?\s*years?\s+(?:of\s+)?experience|\d+\+?\s*năm\s*kinh\s*nghiệm)\b", re.IGNORECASE),
]


class InputGuardrailError(ValueError):
    """Structured guardrail violation raised BEFORE parsing / RAG / LLM invocation."""

    def __init__(self, error_code: str, field: FieldName, message: str) -> None:
        super().__init__(message)
        self.error_code = error_code
        self.field = field
        self.message = message

    def to_http_exception(self) -> HTTPException:
        return HTTPException(
            status_code=422,
            detail={
                "error_code": self.error_code,
                "field": self.field,
                "message": self.message,
            },
        )


def sanitize_text(raw: str) -> str:
    """Remove zero-width characters and non-printable control characters."""
    cleaned = ZERO_WIDTH_RE.sub("", raw or "")
    cleaned = CONTROL_CHAR_RE.sub("", cleaned)
    return cleaned.strip()


def _meaningful_char_count(text: str) -> int:
    return len(re.findall(r"[^\W_]", text, flags=re.UNICODE))


def _is_obvious_spam_or_gibberish(text: str) -> bool:
    words = re.findall(r"[^\W_]+", text.lower(), flags=re.UNICODE)
    if len(words) < 5:
        return True
    # Single character repeated excessively (e.g., "aaaaaaaaaa...")
    non_space = re.sub(r"\s+", "", text.lower())
    if non_space and len(set(non_space)) <= 4:
        return True
    # Same 1-2 tokens repeated over and over (e.g., "test test test ...")
    unique_ratio = len(set(words)) / len(words)
    if len(words) >= 20 and unique_ratio < 0.15:
        return True
    return False


def compute_document_scores(text: str) -> tuple[int, int]:
    """Compute lightweight heuristic (cv_score, jd_score) without any LLM calls."""
    cv_score = 0
    jd_score = 0

    if EMAIL_RE.search(text):
        cv_score += 2
    if PHONE_RE.search(text):
        cv_score += 1
    if PROFILE_URL_RE.search(text):
        cv_score += 2
    if DATE_RANGE_RE.search(text):
        cv_score += 2

    for pat in STRONG_CV_PATTERNS:
        if pat.search(text):
            cv_score += 2
    for pat in MODERATE_CV_PATTERNS:
        if pat.search(text):
            cv_score += 1

    for pat in STRONG_JD_PATTERNS:
        if pat.search(text):
            jd_score += 2
    for pat in MODERATE_JD_PATTERNS:
        if pat.search(text):
            jd_score += 1

    return cv_score, jd_score


def check_prompt_injection(
    text: str,
    field: DocField,
    *,
    user_id: Optional[str] = None,
    session_id: Optional[str] = None,
) -> None:
    """Layer 3: Scan for EN/VI prompt injection attempts before any LLM call."""
    for rule_name, pattern in PROMPT_INJECTION_PATTERNS:
        m = pattern.search(text)
        if m:
            logger.warning(
                "Prompt injection blocked | field=%s rule=%s user_id=%s session_id=%s snippet=%r",
                field,
                rule_name,
                user_id,
                session_id,
                m.group(0)[:120],
            )
            label = "CV" if field == "cv" else "JD"
            raise InputGuardrailError(
                error_code="PROMPT_INJECTION_DETECTED",
                field=field,
                message=(
                    f"Phát hiện nội dung nghi ngờ chứa lệnh điều khiển AI (Prompt Injection) trong {label}: "
                    f"«{m.group(0)[:80]}». Vui lòng xóa các chỉ dẫn bất thường và thử lại."
                ),
            )


def validate_uploaded_file(
    data: bytes,
    filename: str,
    content_type: Optional[str],
    field: DocField,
) -> None:
    """Layer 1 (File): Validate extension, MIME, magic bytes, max size, PDF page limit & scanned PDF."""
    label = "CV" if field == "cv" else "JD"
    ext = Path(filename or "").suffix.lower()

    if ext not in ALLOWED_EXTENSIONS:
        raise InputGuardrailError(
            error_code="UNSUPPORTED_FILE_FORMAT",
            field=field,
            message=(
                f"Định dạng file {label} '{ext or '(không có đuôi)'}' không được hỗ trợ. "
                "Chỉ chấp nhận file .pdf, .docx, .md hoặc .txt."
            ),
        )

    if not data:
        raise InputGuardrailError(
            error_code="EMPTY_FILE",
            field=field,
            message=f"File {label} bị rỗng (0 byte). Vui lòng chọn file hợp lệ.",
        )

    if len(data) > MAX_FILE_BYTES:
        size_mb = len(data) / (1024 * 1024)
        raise InputGuardrailError(
            error_code="FILE_TOO_LARGE",
            field=field,
            message=(
                f"File {label} có dung lượng {size_mb:.1f} MB, vượt quá giới hạn tối đa 5 MB. "
                "Vui lòng nén file hoặc dán nội dung trực tiếp."
            ),
        )

    norm_mime = (content_type or "").split(";")[0].strip().lower()
    allowed_mimes = ALLOWED_MIME_BY_EXT.get(ext, set())
    if norm_mime and allowed_mimes and norm_mime not in allowed_mimes:
        raise InputGuardrailError(
            error_code="INVALID_FILE_SIGNATURE",
            field=field,
            message=(
                f"Loại file thực tế ({norm_mime}) không khớp với phần mở rộng '{ext}' ở mục {label}. "
                "Vui lòng tải lên file thật đúng định dạng."
            ),
        )

    # Magic-byte verification
    head = data[:1024]
    if ext == ".pdf":
        if b"%PDF-" not in head:
            raise InputGuardrailError(
                error_code="INVALID_FILE_SIGNATURE",
                field=field,
                message=f"File {label} có đuôi .pdf nhưng không phải định dạng PDF hợp lệ (sai chữ ký file).",
            )
        _validate_pdf_structure_and_scan(data, field)
    elif ext == ".docx":
        if not data.startswith((b"PK\x03\x04", b"PK\x05\x06")):
            raise InputGuardrailError(
                error_code="INVALID_FILE_SIGNATURE",
                field=field,
                message=f"File {label} có đuôi .docx nhưng không phải tài liệu Word (.docx) hợp lệ.",
            )
        try:
            with zipfile.ZipFile(io.BytesIO(data)) as zf:
                names = set(zf.namelist())
                if "[Content_Types].xml" not in names or "word/document.xml" not in names:
                    raise InputGuardrailError(
                        error_code="INVALID_FILE_SIGNATURE",
                        field=field,
                        message=f"File {label} không phải cấu trúc .docx hợp lệ (có thể là file nén khác đổi đuôi).",
                    )
        except InputGuardrailError:
            raise
        except Exception as exc:  # noqa: BLE001
            raise InputGuardrailError(
                error_code="CORRUPTED_FILE",
                field=field,
                message=f"Không thể đọc file .docx ở mục {label} (file bị hỏng hoặc được đặt mật khẩu).",
            ) from exc
    else:
        # .md / .txt — reject binary files renamed to .txt/.md
        binary_sigs = (b"%PDF-", b"PK\x03\x04", b"\x89PNG", b"\xff\xd8\xff", b"MZ", b"\x7fELF", b"GIF8")
        if data.startswith(binary_sigs) or b"\x00" in data[:4096]:
            raise InputGuardrailError(
                error_code="INVALID_FILE_SIGNATURE",
                field=field,
                message=f"File {label} có đuôi '{ext}' nhưng chứa dữ liệu nhị phân thay vì văn bản thuần.",
            )


def _validate_pdf_structure_and_scan(data: bytes, field: DocField) -> None:
    import fitz  # pymupdf

    label = "CV" if field == "cv" else "JD"
    max_pages = MAX_PDF_PAGES[field]
    try:
        doc = fitz.open(stream=data, filetype="pdf")
    except Exception as exc:  # noqa: BLE001
        raise InputGuardrailError(
            error_code="CORRUPTED_FILE",
            field=field,
            message=f"Không thể mở file PDF ở mục {label} (file bị lỗi hoặc có mật khẩu bảo vệ).",
        ) from exc

    try:
        if doc.page_count == 0:
            raise InputGuardrailError(
                error_code="EMPTY_FILE",
                field=field,
                message=f"File PDF ở mục {label} không có trang nào.",
            )
        if doc.page_count > max_pages:
            raise InputGuardrailError(
                error_code="PDF_TOO_MANY_PAGES",
                field=field,
                message=(
                    f"File PDF {label} có {doc.page_count} trang, vượt quá giới hạn tối đa {max_pages} trang. "
                    "Vui lòng rút gọn hoặc tải đúng tài liệu."
                ),
            )
        extracted = "\n".join(page.get_text("text") or "" for page in doc)
        meaningful = _meaningful_char_count(sanitize_text(extracted))
        if meaningful < MIN_PDF_MEANINGFUL_CHARS:
            raise InputGuardrailError(
                error_code="SCANNED_PDF",
                field=field,
                message=(
                    f"File PDF {label} có vẻ là bản scan dạng ảnh (chỉ trích xuất được {meaningful} ký tự có nghĩa). "
                    "Vui lòng dùng file PDF có thể bôi đen chữ, file .docx hoặc dán nội dung trực tiếp."
                ),
            )
    finally:
        doc.close()


def validate_text_content(
    raw_text: str,
    field: DocField,
    *,
    user_id: Optional[str] = None,
    session_id: Optional[str] = None,
) -> str:
    """Run Layers 1 (length), 2 (document heuristics), and 3 (prompt injection) on text.
    Returns the sanitized text."""
    label = "CV" if field == "cv" else "JD"
    cleaned = sanitize_text(raw_text)
    words = re.findall(r"[^\W_]+", cleaned, flags=re.UNICODE)

    # Layer 1: Length bounds
    if len(cleaned) < MIN_TEXT_CHARS and len(words) < MIN_TEXT_WORDS:
        raise InputGuardrailError(
            error_code="TEXT_TOO_SHORT",
            field=field,
            message=(
                f"Nội dung {label} quá ngắn ({len(cleaned)} ký tự, {len(words)} từ). "
                f"Vui lòng cung cấp ít nhất {MIN_TEXT_CHARS} ký tự hoặc {MIN_TEXT_WORDS} từ để phân tích chính xác."
            ),
        )

    if len(cleaned) > MAX_TEXT_CHARS:
        raise InputGuardrailError(
            error_code="TEXT_TOO_LONG",
            field=field,
            message=(
                f"Nội dung {label} quá dài ({len(cleaned):,} ký tự, tối đa {MAX_TEXT_CHARS:,} ký tự). "
                "Vui lòng lược bỏ các phần không liên quan."
            ),
        )

    # Layer 3: Prompt Injection check (always runs before heuristics/LLM)
    check_prompt_injection(cleaned, field, user_id=user_id, session_id=session_id)

    # Layer 2: Document type & spam heuristic
    cv_score, jd_score = compute_document_scores(cleaned)
    if _is_obvious_spam_or_gibberish(cleaned):
        raise InputGuardrailError(
            error_code="INVALID_CV_CONTENT" if field == "cv" else "INVALID_JD_CONTENT",
            field=field,
            message=(
                f"Nội dung {label} có dấu hiệu văn bản lặp/vô nghĩa. "
                f"Vui lòng cung cấp {label} thực tế có đầy đủ thông tin."
            ),
        )

    if field == "cv":
        # Clearly a JD pasted into CV box
        if jd_score >= 4 and cv_score <= 1 and jd_score >= cv_score + 3:
            raise InputGuardrailError(
                error_code="POSSIBLE_CV_JD_SWAP",
                field="cv",
                message=(
                    "Nội dung ở ô CV có nhiều dấu hiệu của Mô tả công việc (JD). "
                    "Có vẻ bạn đang dán nhầm JD vào ô CV, vui lòng kiểm tra lại."
                ),
            )
        if cv_score == 0:
            raise InputGuardrailError(
                error_code="INVALID_CV_CONTENT",
                field="cv",
                message=(
                    "Nội dung ở mục CV không giống hồ sơ ứng viên (thiếu các thông tin cơ bản như "
                    "liên hệ, Kinh nghiệm/Experience, Học vấn/Education, Kỹ năng/Skills hoặc Dự án/Projects)."
                ),
            )
    else:
        # Clearly a CV pasted into JD box
        if cv_score >= 4 and jd_score <= 1 and cv_score >= jd_score + 3:
            raise InputGuardrailError(
                error_code="POSSIBLE_CV_JD_SWAP",
                field="jd",
                message=(
                    "Nội dung ở ô JD có nhiều dấu hiệu của CV ứng viên. "
                    "Có vẻ bạn đang dán nhầm CV vào ô JD, vui lòng kiểm tra lại."
                ),
            )
        if jd_score == 0:
            raise InputGuardrailError(
                error_code="INVALID_JD_CONTENT",
                field="jd",
                message=(
                    "Nội dung ở mục JD không giống mô tả công việc tuyển dụng (thiếu các dấu hiệu như "
                    "Mô tả công việc/Responsibilities, Yêu cầu/Requirements, Kỹ năng ưu tiên hoặc Quyền lợi)."
                ),
            )

    return cleaned


def validate_cv_jd_pair(cv_text: str, jd_text: str) -> None:
    """Layer 2 (Cross-field): Detect swapped CV <-> JD when both inputs are available."""
    cv_in_cv, jd_in_cv = compute_document_scores(cv_text)
    cv_in_jd, jd_in_jd = compute_document_scores(jd_text)

    if jd_in_cv >= cv_in_cv + 2 and cv_in_jd >= jd_in_jd + 2:
        raise InputGuardrailError(
            error_code="POSSIBLE_CV_JD_SWAP",
            field="both",
            message="Có vẻ bạn đang dán nhầm CV vào ô JD và ngược lại, vui lòng kiểm tra lại.",
        )
