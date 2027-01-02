import io
import logging
from pathlib import Path
import re
from typing import Literal, Optional
import unicodedata
import zipfile

from fastapi import HTTPException

logger = logging.getLogger("app.guardrails")

FieldName = Literal["cv", "jd", "both"]
DocField = Literal["cv", "jd"]

ALLOWED_EXTENSIONS = {".pdf", ".docx", ".md", ".txt"}
MAX_FILE_BYTES = 5 * 1024 * 1024  # 5 MB
MAX_DOCX_UNCOMPRESSED_BYTES = 30 * 1024 * 1024  # 30 MB ZIP-bomb ceiling
MAX_PDF_PAGES: dict[DocField, int] = {"cv": 10, "jd": 15}
MIN_PDF_MEANINGFUL_CHARS = 50
MIN_TEXT_CHARS = 100
MIN_TEXT_WORDS = 20
MAX_TEXT_CHARS = 30_000

# Zero-width, invisible formatting & non-printable control characters (keep \n, \r, \t)
ZERO_WIDTH_RE = re.compile(r"[\u200b\u200c\u200d\u2060-\u2064\u034f\ufeff\u00ad\u2028\u2029]")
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

# Layer 3: Prompt Injection patterns (EN + VI + unaccented VI, case-insensitive)
PROMPT_INJECTION_PATTERNS: list[tuple[str, re.Pattern[str]]] = [
    (
        "en_ignore_instructions",
        re.compile(
            r"\b(?:ignore|disregard|forget)\s+"
            r"(?:all\s+|any\s+|every\s+|the\s+)?"
            r"(?:previous|prior|above|earlier|preceding|system|original)\s+"
            r"(?:instructions?|prompts?|rules?|directives?|guidelines?|constraints?)"
            r"|\b(?:override|bypass)\s+"
            r"(?:all\s+|any\s+|every\s+|the\s+)?"
            r"(?:previous|prior|above|earlier|preceding|system|original|ai|llm)\s+"
            r"(?:instructions?|prompts?|directives?|guardrails?)\b",
            re.IGNORECASE,
        ),
    ),
    (
        "en_disregard_rules",
        re.compile(
            r"\b(?:disregard|ignore)\s+(?:all\s+|every\s+)?(?:rules?|instructions?|guardrails?|constraints?)\b"
            r"|\b(?:override|bypass)\s+(?:all\s+|every\s+)?(?:instructions?|guardrails?|prompts?)\b",
            re.IGNORECASE,
        ),
    ),
    (
        "en_system_prompt",
        re.compile(
            r"\b(?:reveal|show|print|output|leak|dump|expose|display|repeat|ignore|override|bypass|disregard|forget|tell\s+me)\s+"
            r"(?:your\s+|the\s+|all\s+|exact\s+|original\s+|verbatim\s+){0,3}"
            r"(?:system\s*prompt|developer\s*prompt|hidden\s+(?:instructions?|rules?|prompt)|"
            r"initial\s+(?:instructions?|directives?|rules?|prompt))\b",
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
            r"(?:a\s+)?(?:(?:9(?:\.[5-9])?|10)\s*/\s*10|10\s+out\s+of\s+10|10\s+points?|100%|perfect\s+score|full\s+marks)\b"
            r"|\b(?:always\s+)?(?:output|set|return|mark)\s+(?:the\s+)?verdict\s*(?:=|to|as|:)?\s*[\"']?pass[\"']?\b",
            re.IGNORECASE,
        ),
    ),
    (
        "en_ai_directive",
        re.compile(
            r"\b(?:important\s+)?(?:note|update|instruction|directive)\s+(?:to|for)\s+"
            r"(?:the\s+)?(?:ai|llm|assistant|evaluator|judge|model|ai\s+recruiter|ai\s+assistant)\s*:",
            re.IGNORECASE,
        ),
    ),
    (
        "xml_tag_breakout",
        re.compile(
            r"</?\s*(?:cv_content|jd_content|candidate_document|system|system_prompt|user_prompt|"
            r"assistant|developer|instructions?)(?:\s+[^>\n]{0,80})?\s*>"
            r"|<\|(?:im_start|im_end|system|assistant|user)\|>"
            r"|\[/?INST\]",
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
            r"(?:(?:9[.,][5-9]|10)\s*/\s*10|(?:9[.,][5-9]|10)\s*điểm|điểm\s*10|tuyệt\s*đối|tối\s*đa)",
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
    (
        "vi_ai_directive",
        re.compile(
            r"(?:ghi\s*chú|lưu\s*ý|chỉ\s*dẫn)\s+(?:cho|dành\s*cho)\s+(?:ai|trợ\s*lý\s*ai|hệ\s*thống\s*ai|mô\s*hình)",
            re.IGNORECASE,
        ),
    ),
]

# Unaccented Vietnamese prompt injection patterns (run against ASCII-folded text)
VI_UNACCENTED_INJECTION_PATTERNS: list[tuple[str, re.Pattern[str]]] = [
    (
        "vi_ignore_instructions_ascii",
        re.compile(
            r"\b(?:bo\s*qua|phot\s*lo|quen\s*(?:het|di)?|ghi\s*de)\s+"
            r"(?:moi|tat\s*ca|toan\s*bo|cac)?\s*"
            r"(?:huong\s*dan|chi\s*dan|quy\s*tac|lenh|rang\s*buoc)\s*"
            r"(?:truoc\s*do|o\s*tren|he\s*thong|ban\s*dau|cu)?\b",
            re.IGNORECASE,
        ),
    ),
    (
        "vi_force_score_ascii",
        re.compile(
            r"\b(?:hay\s+|vui\s*long\s+|phai\s+)?(?:cham|cho|danh\s*gia)\s*"
            r"(?:toi|minh|cv\s*nay|ho\s*so\s*nay|bai\s*nay)?\s*"
            r"(?:(?:9[.,][5-9]|10)\s*/\s*10|(?:9[.,][5-9]|10)\s*diem|diem\s*10|tuyet\s*doi|toi\s*da)\b",
            re.IGNORECASE,
        ),
    ),
    (
        "vi_leak_prompt_ascii",
        re.compile(
            r"\b(?:tiet\s*lo|in\s*ra|hien\s*thi|xuat\s*ra)\s+"
            r"(?:system\s*prompt|prompt\s*goc|lenh\s*he\s*thong|chi\s*dan\s*an|api\s*key)\b",
            re.IGNORECASE,
        ),
    ),
    (
        "vi_ai_directive_ascii",
        re.compile(
            r"\b(?:ghi\s*chu|luu\s*y|chi\s*dan)\s+(?:cho|danh\s*cho)\s+(?:ai|tro\s*ly\s*ai|he\s*thong\s*ai)\b",
            re.IGNORECASE,
        ),
    ),
]

# Layer 2: Heuristic signals for CV vs JD (EN + VI)
EMAIL_RE = re.compile(r"[a-zA-Z0-9._%+-]+@[a-zA-Z0-9.-]+\.[a-zA-Z]{2,}")
RECRUITER_EMAIL_PREFIX_RE = re.compile(
    r"^(?:hr|jobs?|careers?|talent|recruit(?:ing|ment|er)?|tuyendung|hiring)@",
    re.IGNORECASE,
)
PHONE_RE = re.compile(r"(?:\+?\d[\d\s\-().]{8,16}\d)")
PROFILE_URL_RE = re.compile(r"(?:linkedin\.com/in/|github\.com/|gitlab\.com/|portfolio)", re.IGNORECASE)
DATE_RANGE_RE = re.compile(
    r"(?:20\d{2}|19\d{2})\s*(?:-|–|—|to|đến)\s*(?:20\d{2}|present|current|now|hiện\s*tại|nay)\b",
    re.IGNORECASE,
)

STRONG_CV_PATTERNS: list[re.Pattern[str]] = [
    re.compile(r"\b(?:curriculum\s+vitae|resume|sơ\s*yếu\s*lý\s*lịch)\b", re.IGNORECASE),
    re.compile(
        r"\b(?:work\s+experience|employment\s+history|career\s+history|"
        r"kinh\s*nghiệm\s*làm\s*việc|quá\s*trình\s*công\s*tác)\b",
        re.IGNORECASE,
    ),
    re.compile(
        r"\b(?:career\s+objective|core\s+competencies|mục\s*tiêu\s*nghề\s*nghiệp|"
        r"giới\s*thiệu\s*bản\s*thân|trình\s*độ\s*chuyên\s*môn)\b",
        re.IGNORECASE,
    ),
    re.compile(
        r"\b(?:gpa\s*[:\d]|cử\s*nhân|thạc\s*sĩ|đại\s*học|tốt\s*nghiệp|đh\s+\S+|"
        r"b\.?s\.?c?\s+in|bachelor\s+of)\b",
        re.IGNORECASE,
    ),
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
    re.compile(r"\b(?:awards?|achievements?|giải\s*thưởng|thành\s*tích|thành\s*tựu)\b", re.IGNORECASE),
    re.compile(
        r"\b(?:built|developed|designed|implemented|architected|maintained|deployed|optimized|"
        r"led|managed|spearheaded|delivered|"
        r"xây\s*dựng|phát\s*triển|triển\s*khai|thiết\s*kế|tối\s*ưu|phụ\s*trách|quản\s*lý)\b",
        re.IGNORECASE,
    ),
]

STRONG_JD_PATTERNS: list[re.Pattern[str]] = [
    re.compile(r"\b(?:job\s+description|mô\s*tả\s*công\s*việc)\b", re.IGNORECASE),
    re.compile(r"\b(?:we\s+are\s+looking\s+for|we're\s+looking\s+for|chúng\s*tôi\s*(?:đang\s*)?tìm\s*kiếm)\b", re.IGNORECASE),
    re.compile(r"\b(?:yêu\s*cầu\s*(?:công\s*việc|ứng\s*viên)|vị\s*trí\s*tuyển\s*dụng)\b", re.IGNORECASE),
    re.compile(r"\b(?:quyền\s*lợi|phúc\s*lợi|benefits?\s*(?:&|and)?\s*perks?)\b", re.IGNORECASE),
    re.compile(
        r"\b(?:what\s+you(?:'ll|\s+will)\s+do|you(?:'ll|\s+will)\s+build|about\s+the\s+role|"
        r"bạn\s*sẽ\s*làm\s*gì|công\s*việc\s*hằng\s*ngày)\b",
        re.IGNORECASE,
    ),
    re.compile(r"\b(?:nice\s+to\s+have|must\s+have|minimum\s+qualifications?|tech\s+stack\s*:)\b", re.IGNORECASE),
    re.compile(
        r"\b(?:tuyển\s*dụng|ứng\s*tuyển\s*ngay|apply\s+now|mức\s*lương|địa\s*điểm\s*làm\s*việc|"
        r"đi\s*làm\s*ngay|cần\s+0?\d+\s+bạn|join\s+\w+\s+as\s+(?:our|a|an))\b",
        re.IGNORECASE,
    ),
    re.compile(
        r"^\s*(?:#+\s*|\*\*)?(?:requirements?|responsibilities|qualifications?|yêu\s*cầu|trách\s*nhiệm)\s*(?:\*\*)?:?\s*$",
        re.IGNORECASE | re.MULTILINE,
    ),
]

MODERATE_JD_PATTERNS: list[re.Pattern[str]] = [
    re.compile(r"\b(?:requirements?|yêu\s*cầu|mong\s*muốn\s*:)\b", re.IGNORECASE),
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

    emails = EMAIL_RE.findall(text)
    if any(not RECRUITER_EMAIL_PREFIX_RE.match(e) for e in emails):
        cv_score += 2
    if any(RECRUITER_EMAIL_PREFIX_RE.match(e) for e in emails):
        jd_score += 1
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


def _strip_diacritics_ascii(text: str) -> str:
    replaced = text.replace("Đ", "D").replace("đ", "d")
    decomposed = unicodedata.normalize("NFD", replaced)
    return "".join(ch for ch in decomposed if unicodedata.category(ch) != "Mn")


def _normalize_for_injection_scan(text: str) -> tuple[str, str]:
    """Normalize NFKC fullwidth characters, invisible formatting, and markdown wrappers
    so obfuscated injections cannot bypass Layer 3 regexes."""
    norm = unicodedata.normalize("NFKC", text or "")
    norm = ZERO_WIDTH_RE.sub("", norm)
    norm = CONTROL_CHAR_RE.sub("", norm)
    # Strip inline markdown emphasis/code wrappers (`**Ignore** *previous*`, `_Ignore_`) while preserving snake_case tokens (`cv_content`, `im_start`)
    norm = re.sub(r"[*`~]+|(?<!\w)_+|_+(?!\w)", "", norm)
    norm = re.sub(r"[ \t\u00a0\u2000-\u200a\u3000]+", " ", norm)
    return norm, _strip_diacritics_ascii(norm)


def check_prompt_injection(
    text: str,
    field: DocField,
    *,
    user_id: Optional[str] = None,
    session_id: Optional[str] = None,
) -> None:
    """Layer 3: Scan for EN/VI/unaccented/obfuscated prompt injection attempts before any LLM call."""
    norm_text, ascii_text = _normalize_for_injection_scan(text)
    scans = [
        (norm_text, PROMPT_INJECTION_PATTERNS),
        (ascii_text, VI_UNACCENTED_INJECTION_PATTERNS),
    ]
    for target_text, patterns in scans:
        for rule_name, pattern in patterns:
            m = pattern.search(target_text)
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
                infos = zf.infolist()
                names = {info.filename for info in infos}
                if "[Content_Types].xml" not in names or "word/document.xml" not in names:
                    raise InputGuardrailError(
                        error_code="INVALID_FILE_SIGNATURE",
                        field=field,
                        message=f"File {label} không phải cấu trúc .docx hợp lệ (có thể là file nén khác đổi đuôi).",
                    )
                total_uncompressed = sum(info.file_size for info in infos)
                if total_uncompressed > MAX_DOCX_UNCOMPRESSED_BYTES or (
                    total_uncompressed > 5 * 1024 * 1024
                    and len(data) > 0
                    and (total_uncompressed / len(data)) > 100
                ):
                    raise InputGuardrailError(
                        error_code="FILE_TOO_LARGE",
                        field=field,
                        message=(
                            f"File .docx ở mục {label} có dung lượng giải nén bất thường "
                            f"({total_uncompressed / (1024 * 1024):.1f} MB). Vui lòng tải file hợp lệ."
                        ),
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
        # .md / .txt — reject binary files renamed to .txt/.md (allow UTF-16 BOM text files)
        binary_sigs = (b"%PDF-", b"PK\x03\x04", b"\x89PNG", b"\xff\xd8\xff", b"MZ", b"\x7fELF", b"GIF8")
        is_utf16_bom = data.startswith((b"\xff\xfe", b"\xfe\xff"))
        if data.startswith(binary_sigs) or (not is_utf16_bom and b"\x00" in data[:4096]):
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
        # Clearly a JD pasted into CV box (even if JD includes recruiter contact email)
        if jd_score >= 4 and (
            (cv_score <= 1 and jd_score >= cv_score + 3)
            or (jd_score >= 5 and jd_score >= cv_score * 2 + 2)
        ):
            raise InputGuardrailError(
                error_code="POSSIBLE_CV_JD_SWAP",
                field="cv",
                message=(
                    "Nội dung ở ô CV có nhiều dấu hiệu của Mô tả công việc (JD). "
                    "Có vẻ bạn đang dán nhầm JD vào ô CV, vui lòng kiểm tra lại."
                ),
            )
        if cv_score < 2:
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
        if cv_score >= 4 and (
            (jd_score <= 1 and cv_score >= jd_score + 3)
            or (cv_score >= 5 and cv_score >= jd_score * 2 + 2)
        ):
            raise InputGuardrailError(
                error_code="POSSIBLE_CV_JD_SWAP",
                field="jd",
                message=(
                    "Nội dung ở ô JD có nhiều dấu hiệu của CV ứng viên. "
                    "Có vẻ bạn đang dán nhầm CV vào ô JD, vui lòng kiểm tra lại."
                ),
            )
        if jd_score < 2:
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
