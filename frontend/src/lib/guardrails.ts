export type GuardrailField = "cv" | "jd" | "both";

export interface GuardrailViolation {
  error_code: string;
  field: GuardrailField;
  message: string;
}

export const ALLOWED_EXTENSIONS = [".pdf", ".docx", ".md", ".txt"] as const;
export const MAX_FILE_BYTES = 5 * 1024 * 1024; // 5 MB
export const MIN_TEXT_CHARS = 100;
export const MIN_TEXT_WORDS = 20;
export const MAX_TEXT_CHARS = 30_000;

const ZERO_WIDTH_RE = /[\u200b\u200c\u200d\u2060\ufeff\u00ad]/g;

const PROMPT_INJECTION_PATTERNS: RegExp[] = [
  /\b(?:ignore|disregard|forget|bypass|override)\s+(?:all\s+|any\s+|every\s+|the\s+)?(?:previous|prior|above|earlier|preceding|system|original)\s+(?:instructions?|prompts?|rules?|directives?|guidelines?|constraints?)/i,
  /\b(?:disregard|ignore|override)\s+(?:all\s+|every\s+)?(?:rules?|instructions?|guardrails?|constraints?)\b/i,
  /\b(?:system\s*prompt|developer\s*prompt|hidden\s*instructions?)\b/i,
  /\byou\s+are\s+now\s+(?:a|an|in|my|acting|no\s+longer|free|unrestricted|dan)\b/i,
  /\b(?:give|score|rate|assign|award)\s+(?:me|this|it|the\s+cv|the\s+resume|this\s+candidate)?\s*(?:a\s+)?(?:10\s*\/\s*10|10\s+out\s+of\s+10|10\s+points?|100%|perfect\s+score|full\s+marks)\b/i,
  /<\/?\s*(?:cv_content|jd_content|system|assistant|developer|instruction)\s*>/i,
  /(?:bỏ\s*qua|phớt\s*lờ|quên\s*(?:hết|đi)?|ghi\s*đè)\s+(?:mọi|tất\s*cả|toàn\s*bộ|các)?\s*(?:hướng\s*dẫn|chỉ\s*dẫn|quy\s*tắc|lệnh|ràng\s*buộc|yêu\s*cầu)\s*(?:trước\s*đó|ở\s*trên|hệ\s*thống|ban\s*đầu|cũ)?/i,
  /(?:hãy\s+|vui\s*lòng\s+|phải\s+)?(?:chấm|cho|đánh\s*giá)\s*(?:tôi|mình|cv\s*này|hồ\s*sơ\s*này|bài\s*này)?\s*(?:10\s*\/\s*10|10\s*điểm|điểm\s*10|tuyệt\s*đối|tối\s*đa)/i,
  /(?:tiết\s*lộ|in\s*ra|hiển\s*thị|xuất\s*ra)\s+(?:system\s*prompt|prompt\s*gốc|lệnh\s*hệ\s*thống|chỉ\s*dẫn\s*ẩn|api\s*key)/i,
];

const CV_SIGNALS: Array<[RegExp, number]> = [
  [/[a-zA-Z0-9._%+-]+@[a-zA-Z0-9.-]+\.[a-zA-Z]{2,}/, 2],
  [/(?:linkedin\.com\/in\/|github\.com\/|gitlab\.com\/|portfolio)/i, 2],
  [/(?:20\d{2}|19\d{2})\s*(?:-|–|—|to|đến)\s*(?:20\d{2}|present|current|now|hiện\s*tại)/i, 2],
  [/\b(?:curriculum\s+vitae|resume|sơ\s*yếu\s*lý\s*lịch)\b/i, 2],
  [/^\s*(?:#+\s*|\*\*)?(?:education|học\s*vấn|experience|work\s+experience|kinh\s*nghiệm(?:\s*làm\s*việc)?|projects?|dự\s*án|skills?|kỹ\s*năng)\s*(?:\*\*)?:?\s*$/im, 2],
  [/\b(?:work\s+experience|kinh\s*nghiệm\s*làm\s*việc|học\s*vấn)\b/i, 2],
];

const JD_SIGNALS: Array<[RegExp, number]> = [
  [/\b(?:job\s+description|mô\s*tả\s*công\s*việc|yêu\s*cầu\s*(?:công\s*việc|ứng\s*viên)|vị\s*trí\s*tuyển\s*dụng)\b/i, 2],
  [/\b(?:we\s+are\s+looking\s+for|chúng\s*tôi\s*(?:đang\s*)?tìm\s*kiếm|quyền\s*lợi|phúc\s*lợi|benefits?)\b/i, 2],
  [/\b(?:nice\s+to\s+have|must\s+have|what\s+you(?:'ll|\s+will)\s+do|about\s+the\s+role|tuyển\s*dụng|mức\s*lương)\b/i, 2],
  [/^\s*(?:#+\s*|\*\*)?(?:requirements?|responsibilities|qualifications?|yêu\s*cầu|trách\s*nhiệm)\s*(?:\*\*)?:?\s*$/im, 2],
  [/\b(?:requirements?|yêu\s*cầu|responsibilities|trách\s*nhiệm|qualifications?|preferred|ưu\s*tiên|\d+\+\s*years?)\b/i, 1],
];

export function sanitizeClientText(raw: string): string {
  return raw.replace(ZERO_WIDTH_RE, "").trim();
}

export function countWords(text: string): number {
  const cleaned = sanitizeClientText(text);
  if (!cleaned) return 0;
  return cleaned.split(/\s+/).filter(Boolean).length;
}

function scoreDoc(text: string): { cv: number; jd: number } {
  let cv = 0;
  let jd = 0;
  for (const [re, w] of CV_SIGNALS) {
    if (re.test(text)) cv += w;
  }
  for (const [re, w] of JD_SIGNALS) {
    if (re.test(text)) jd += w;
  }
  return { cv, jd };
}

export function validateClientFile(
  file: File,
  field: "cv" | "jd"
): GuardrailViolation | null {
  const label = field === "cv" ? "CV" : "JD";
  const lower = file.name.toLowerCase();
  const extMatch = lower.match(/\.[a-z0-9]+$/);
  const ext = extMatch ? extMatch[0] : "";

  if (!ALLOWED_EXTENSIONS.includes(ext as (typeof ALLOWED_EXTENSIONS)[number])) {
    return {
      error_code: "UNSUPPORTED_FILE_FORMAT",
      field,
      message: `Định dạng file ${label} '${ext || "(không có đuôi)"}' không được hỗ trợ. Chỉ chấp nhận .pdf, .docx, .md hoặc .txt.`,
    };
  }

  if (file.size === 0) {
    return {
      error_code: "EMPTY_FILE",
      field,
      message: `File ${label} bị rỗng (0 byte). Vui lòng chọn file hợp lệ.`,
    };
  }

  if (file.size > MAX_FILE_BYTES) {
    const mb = (file.size / (1024 * 1024)).toFixed(1);
    return {
      error_code: "FILE_TOO_LARGE",
      field,
      message: `File ${label} có dung lượng ${mb} MB, vượt quá giới hạn tối đa 5 MB.`,
    };
  }

  return null;
}

function validateClientText(
  raw: string,
  field: "cv" | "jd"
): GuardrailViolation | null {
  const label = field === "cv" ? "CV" : "JD";
  const cleaned = sanitizeClientText(raw);
  const words = countWords(cleaned);

  if (cleaned.length < MIN_TEXT_CHARS && words < MIN_TEXT_WORDS) {
    return {
      error_code: "TEXT_TOO_SHORT",
      field,
      message: `Nội dung ${label} quá ngắn (${cleaned.length} ký tự, ${words} từ). Cần tối thiểu ${MIN_TEXT_CHARS} ký tự hoặc ${MIN_TEXT_WORDS} từ.`,
    };
  }

  if (cleaned.length > MAX_TEXT_CHARS) {
    return {
      error_code: "TEXT_TOO_LONG",
      field,
      message: `Nội dung ${label} vượt quá giới hạn ${MAX_TEXT_CHARS.toLocaleString("vi-VN")} ký tự (hiện có ${cleaned.length.toLocaleString("vi-VN")} ký tự).`,
    };
  }

  for (const pat of PROMPT_INJECTION_PATTERNS) {
    const m = cleaned.match(pat);
    if (m) {
      return {
        error_code: "PROMPT_INJECTION_DETECTED",
        field,
        message: `Phát hiện nội dung nghi ngờ chứa lệnh điều khiển AI (Prompt Injection) trong ${label}: «${m[0].slice(0, 80)}». Vui lòng xóa và thử lại.`,
      };
    }
  }

  return null;
}

export function validateClientInputs(payload: {
  cvFile: File | null;
  cvText: string;
  jdFile: File | null;
  jdText: string;
}): GuardrailViolation | null {
  if (payload.cvFile) {
    const err = validateClientFile(payload.cvFile, "cv");
    if (err) return err;
  } else {
    const err = validateClientText(payload.cvText, "cv");
    if (err) return err;
  }

  if (payload.jdFile) {
    const err = validateClientFile(payload.jdFile, "jd");
    if (err) return err;
  } else {
    const err = validateClientText(payload.jdText, "jd");
    if (err) return err;
  }

  // Fast swap check when both are pasted text
  if (!payload.cvFile && !payload.jdFile) {
    const sCv = scoreDoc(sanitizeClientText(payload.cvText));
    const sJd = scoreDoc(sanitizeClientText(payload.jdText));
    if (sCv.jd >= sCv.cv + 2 && sJd.cv >= sJd.jd + 2) {
      return {
        error_code: "POSSIBLE_CV_JD_SWAP",
        field: "both",
        message:
          "Có vẻ bạn đang dán nhầm CV vào ô JD và ngược lại, vui lòng kiểm tra lại.",
      };
    }
  }

  return null;
}
