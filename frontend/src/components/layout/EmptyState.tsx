import { useRef, useState } from "react";
import {
  AlertTriangle,
  ArrowLeftRight,
  ArrowRight,
  BookOpen,
  ChevronDown,
  ChevronUp,
  Clock,
  FileText,
  History,
  Languages,
  ShieldAlert,
  Trash2,
  Upload,
} from "lucide-react";
import { Badge } from "@/components/ui/Badge";
import { Button } from "@/components/ui/Button";
import {
  MAX_TEXT_CHARS,
  MIN_TEXT_CHARS,
  MIN_TEXT_WORDS,
  countWords,
  sanitizeClientText,
  validateClientFile,
  validateClientInputs,
  type GuardrailViolation,
} from "@/lib/guardrails";
import { cn } from "@/lib/utils";
import type { OutputLanguage, SessionSummary } from "@/types/api";

interface EmptyStateProps {
  onSubmit: (payload: {
    cvFile: File | null;
    cvText: string;
    jdFile: File | null;
    jdText: string;
    useLlmIngest: boolean;
    outputLanguage: OutputLanguage;
  }) => void;
  onOpenTutorial: () => void;
  history: SessionSummary[];
  onSelectSession: (sessionId: string) => void;
  onDeleteSession: (sessionId: string) => void;
  error: string | null;
  guardrailError: GuardrailViolation | null;
  onClearGuardrailError: () => void;
  backendReachable: boolean;
}

const QUICK_STEPS = [
  {
    num: "01",
    title: "Tải CV & JD",
    desc: "Upload file .pdf / .docx / .md (hoặc dán text) cho cả CV gốc và mô tả công việc (JD).",
  },
  {
    num: "02",
    title: "Phân loại độ phủ JD",
    desc: "Hệ thống tách yêu cầu JD thành Khớp, Liền kề hoặc Thiếu (chặn bịa đặt).",
  },
  {
    num: "03",
    title: "Duyệt Diff & Chứng cứ",
    desc: "So sánh Trước/Sau, bấm chip F00x xem câu gốc, dùng phím J/K/A/R duyệt nhanh.",
  },
  {
    num: "04",
    title: "Xác thực & Xuất file",
    desc: "Kiểm tra Bộ kiểm chứng không còn lỗi rồi xuất bản đã duyệt ra .md / .docx / .pdf.",
  },
];

export function EmptyState({
  onSubmit,
  onOpenTutorial,
  history,
  onSelectSession,
  onDeleteSession,
  error,
  guardrailError,
  onClearGuardrailError,
  backendReachable,
}: EmptyStateProps) {
  const [cvFile, setCvFile] = useState<File | null>(null);
  const [cvText, setCvText] = useState("");
  const [jdFile, setJdFile] = useState<File | null>(null);
  const [jdText, setJdText] = useState("");
  const [useLlmIngest, setUseLlmIngest] = useState(false);
  const [outputLanguage, setOutputLanguage] = useState<OutputLanguage>("auto");
  const [showGuide, setShowGuide] = useState(true);
  const [clientViolation, setClientViolation] =
    useState<GuardrailViolation | null>(null);
  const fileInputRef = useRef<HTMLInputElement>(null);
  const jdFileInputRef = useRef<HTMLInputElement>(null);

  const activeViolation = clientViolation ?? guardrailError;
  const clearViolations = () => {
    setClientViolation(null);
    onClearGuardrailError();
  };

  const cvCharCount = sanitizeClientText(cvText).length;
  const cvWordCount = countWords(cvText);
  const jdCharCount = sanitizeClientText(jdText).length;
  const jdWordCount = countWords(jdText);

  const hasCvInput = Boolean(cvFile) || cvCharCount > 0;
  const hasJdInput = Boolean(jdFile) || jdCharCount > 0;
  const canSubmit = hasCvInput && hasJdInput;

  const handleSelectFile = (file: File | null, field: "cv" | "jd") => {
    clearViolations();
    if (!file) {
      if (field === "cv") setCvFile(null);
      else setJdFile(null);
      return;
    }
    const v = validateClientFile(file, field);
    if (v) {
      setClientViolation(v);
      if (field === "cv" && fileInputRef.current) fileInputRef.current.value = "";
      if (field === "jd" && jdFileInputRef.current) jdFileInputRef.current.value = "";
      return;
    }
    if (field === "cv") setCvFile(file);
    else setJdFile(file);
  };

  const handleSwapCvJd = () => {
    const tmpText = cvText;
    const tmpFile = cvFile;
    setCvText(jdText);
    setJdText(tmpText);
    setCvFile(jdFile);
    setJdFile(tmpFile);
    clearViolations();
  };

  const handleSubmitClick = () => {
    clearViolations();
    const v = validateClientInputs({ cvFile, cvText, jdFile, jdText });
    if (v) {
      setClientViolation(v);
      return;
    }
    onSubmit({ cvFile, cvText, jdFile, jdText, useLlmIngest, outputLanguage });
  };

  return (
    <main className="mx-auto flex w-full max-w-5xl flex-col px-4 py-9 sm:px-6">
      {/* Tiêu đề */}
      <div className="mb-7 flex flex-col justify-between gap-4 border-b border-zinc-200/80 pb-6 sm:flex-row sm:items-end dark:border-zinc-800">
        <div>
          <div className="mb-2.5 flex items-center gap-2">
            <Badge tone="neutral" mono>
              DUAL-INDEX RAG
            </Badge>
            <Badge tone="matched" mono>
              CHỐNG ẢO GIÁC
            </Badge>
          </div>
          <h1 className="text-2xl font-semibold tracking-tight text-zinc-900 dark:text-zinc-100">
            Tối ưu CV &amp; soạn Cover Letter bám sát sự thật từ CV gốc
          </h1>
          <p className="mt-1.5 text-sm leading-relaxed text-zinc-500 dark:text-zinc-400">
            Mọi đề xuất chỉnh sửa và đoạn thư giới thiệu đều gắn mã trích dẫn{" "}
            <span className="font-mono text-xs text-zinc-700 dark:text-zinc-300">fact_id</span>{" "}
            từ CV gốc và được kiểm chứng trước khi xuất file.
          </p>
        </div>

        <Button variant="secondary" size="sm" onClick={onOpenTutorial}>
          <BookOpen className="h-4 w-4" strokeWidth={1.75} />
          Xem hướng dẫn chi tiết
        </Button>
      </div>

      {/* Thanh Tutorial 4 bước trực quan (phẳng, phân tách bằng đường kẻ mảnh) */}
      <section className="mb-7 overflow-hidden rounded-xl border border-zinc-200/80 bg-white dark:border-zinc-800 dark:bg-zinc-900">
        <button
          type="button"
          onClick={() => setShowGuide((v) => !v)}
          className="flex w-full items-center justify-between px-5 py-3 text-left transition-colors hover:bg-zinc-50/70 dark:hover:bg-zinc-800/40"
        >
          <span className="text-xs font-semibold tracking-tight text-zinc-900 dark:text-zinc-100">
            Quy trình sử dụng nhanh (4 bước)
          </span>
          <span className="flex items-center gap-1 text-xs text-zinc-400">
            {showGuide ? "Thu gọn" : "Mở rộng"}
            {showGuide ? (
              <ChevronUp className="h-4 w-4" strokeWidth={1.75} />
            ) : (
              <ChevronDown className="h-4 w-4" strokeWidth={1.75} />
            )}
          </span>
        </button>

        {showGuide && (
          <div className="grid grid-cols-1 divide-y divide-zinc-100 border-t border-zinc-200/80 sm:grid-cols-2 lg:grid-cols-4 lg:divide-x lg:divide-y-0 dark:divide-zinc-800 dark:border-zinc-800">
            {QUICK_STEPS.map((s) => (
              <div key={s.num} className="p-4">
                <div className="mb-1.5 flex items-center gap-2">
                  <span className="font-mono text-xs font-medium text-zinc-400">
                    {s.num}
                  </span>
                  <h3 className="text-xs font-semibold tracking-tight text-zinc-900 dark:text-zinc-100">
                    {s.title}
                  </h3>
                </div>
                <p className="text-xs leading-relaxed text-zinc-500 dark:text-zinc-400">
                  {s.desc}
                </p>
              </div>
            ))}
          </div>
        )}
      </section>

      {!backendReachable && (
        <div className="mb-4 rounded-lg border border-amber-200 bg-amber-50 px-3.5 py-2.5 text-xs text-amber-800 dark:border-amber-800/60 dark:bg-amber-950/40 dark:text-amber-300">
          Chưa kết nối được Backend FastAPI tại{" "}
          <span className="font-mono">http://127.0.0.1:8001</span>. Hãy khởi động backend bằng lệnh{" "}
          <span className="font-mono">uvicorn app.main:app --reload --port 8001</span> rồi tải lại trang.
        </div>
      )}

      {error && (
        <div className="mb-4 rounded-lg border border-rose-200 bg-rose-50 px-3.5 py-2.5 text-xs text-rose-700 dark:border-rose-800/60 dark:bg-rose-950/40 dark:text-rose-300">
          {error}
        </div>
      )}

      {activeViolation && activeViolation.field === "both" && (
        <div className="mb-4 flex flex-wrap items-center justify-between gap-3 rounded-lg border border-amber-300 bg-amber-50 px-4 py-3 text-xs text-amber-900 dark:border-amber-800/70 dark:bg-amber-950/45 dark:text-amber-200">
          <div className="flex items-start gap-2.5">
            <AlertTriangle className="mt-0.5 h-4 w-4 shrink-0 text-amber-600 dark:text-amber-400" />
            <div>
              <div className="flex items-center gap-2 font-semibold">
                <span>Kiểm tra đầu vào</span>
                <Badge tone="adjacent" mono>
                  {activeViolation.error_code}
                </Badge>
              </div>
              <p className="mt-0.5 leading-relaxed">{activeViolation.message}</p>
            </div>
          </div>
          {activeViolation.error_code === "POSSIBLE_CV_JD_SWAP" && (
            <Button variant="secondary" size="xs" onClick={handleSwapCvJd}>
              <ArrowLeftRight className="h-3.5 w-3.5" />
              Đổi chỗ CV ↔ JD
            </Button>
          )}
        </div>
      )}

      {/* Khu vực nhập CV và JD */}
      <div className="grid grid-cols-1 gap-5 md:grid-cols-2">
        {/* Trái: CV gốc */}
        <section
          className={cn(
            "flex flex-col rounded-xl border bg-white p-5 transition-colors dark:bg-zinc-900",
            activeViolation?.field === "cv"
              ? "border-rose-300 dark:border-rose-800"
              : "border-zinc-200/80 hover:border-zinc-300 dark:border-zinc-800 dark:hover:border-zinc-700"
          )}
        >
          <div className="mb-3.5 flex items-center justify-between gap-2">
            <div>
              <h2 className="text-sm font-semibold tracking-tight text-zinc-900 dark:text-zinc-100">
                1. CV gốc của bạn
              </h2>
              <p className="mt-0.5 text-xs text-zinc-500">
                .pdf, .docx, .md, .txt (tối đa 5 MB · 10 trang PDF) hoặc dán text
              </p>
            </div>
            <input
              ref={fileInputRef}
              type="file"
              accept=".pdf,.docx,.md,.txt"
              className="hidden"
              onChange={(e) => {
                const f = e.target.files?.[0] ?? null;
                handleSelectFile(f, "cv");
              }}
            />
            <Button
              variant="secondary"
              size="xs"
              onClick={() => fileInputRef.current?.click()}
            >
              <Upload className="h-3.5 w-3.5" strokeWidth={1.75} />
              Tải file CV
            </Button>
          </div>

          {activeViolation?.field === "cv" && (
            <div className="mb-3 flex items-start justify-between gap-2 rounded-lg border border-rose-200/70 bg-rose-50 px-3 py-2.5 text-xs text-rose-800 dark:border-rose-900/70 dark:bg-rose-950/40 dark:text-rose-200">
              <div className="flex items-start gap-2">
                <ShieldAlert className="mt-0.5 h-4 w-4 shrink-0 text-rose-600 dark:text-rose-400" strokeWidth={1.75} />
                <div>
                  <span className="mr-1.5 font-mono text-[10.5px] font-semibold">
                    [{activeViolation.error_code}]
                  </span>
                  <span className="leading-relaxed">{activeViolation.message}</span>
                </div>
              </div>
              {activeViolation.error_code === "POSSIBLE_CV_JD_SWAP" && (
                <button
                  type="button"
                  onClick={handleSwapCvJd}
                  className="shrink-0 font-medium underline hover:opacity-80"
                >
                  Đổi chỗ
                </button>
              )}
            </div>
          )}

          {cvFile && (
            <div className="mb-3 flex items-center justify-between rounded-lg border border-zinc-200/80 bg-zinc-50 px-3 py-2 text-xs text-zinc-800 dark:border-zinc-800 dark:bg-zinc-950 dark:text-zinc-200">
              <span className="flex items-center gap-2 font-mono text-xs">
                <FileText className="h-4 w-4 text-zinc-500" strokeWidth={1.75} />
                {cvFile.name} ({Math.max(1, Math.round(cvFile.size / 1024))} KB)
              </span>
              <button
                type="button"
                onClick={() => {
                  setCvFile(null);
                  clearViolations();
                  if (fileInputRef.current) fileInputRef.current.value = "";
                }}
                className="text-xs font-medium text-zinc-500 underline hover:text-zinc-900 dark:hover:text-zinc-100"
              >
                Gỡ file
              </button>
            </div>
          )}

          <textarea
            value={cvText}
            onChange={(e) => {
              setCvText(e.target.value);
              if (activeViolation?.field === "cv" || activeViolation?.field === "both") {
                clearViolations();
              }
            }}
            disabled={Boolean(cvFile)}
            placeholder="Hoặc dán trực tiếp nội dung CV của bạn (Markdown / văn bản thuần)..."
            rows={12}
            className="w-full flex-1 resize-none rounded-lg border border-zinc-200/80 bg-[#FAFAFA] p-3.5 font-mono text-xs leading-relaxed text-zinc-800 placeholder:text-zinc-400 focus:border-zinc-400 focus:bg-white focus:outline-none disabled:opacity-50 dark:border-zinc-800 dark:bg-zinc-950 dark:text-zinc-200 dark:focus:border-zinc-600 dark:focus:bg-zinc-950"
          />

          {!cvFile && (
            <div className="mt-2 flex items-center justify-between font-mono text-[11px] text-zinc-400">
              <span>
                {cvCharCount > 0 &&
                cvCharCount < MIN_TEXT_CHARS &&
                cvWordCount < MIN_TEXT_WORDS
                  ? `Cần tối thiểu ${MIN_TEXT_CHARS} ký tự hoặc ${MIN_TEXT_WORDS} từ`
                  : `${cvWordCount} từ`}
              </span>
              <span
                className={cn(
                  cvCharCount > MAX_TEXT_CHARS && "font-semibold text-rose-600"
                )}
              >
                {cvCharCount.toLocaleString("vi-VN")} /{" "}
                {MAX_TEXT_CHARS.toLocaleString("vi-VN")} ký tự
              </span>
            </div>
          )}
        </section>

        {/* Phải: Mô tả công việc (JD) */}
        <section
          className={cn(
            "flex flex-col rounded-xl border bg-white p-5 transition-colors dark:bg-zinc-900",
            activeViolation?.field === "jd"
              ? "border-rose-300 dark:border-rose-800"
              : "border-zinc-200/80 hover:border-zinc-300 dark:border-zinc-800 dark:hover:border-zinc-700"
          )}
        >
          <div className="mb-3.5 flex items-center justify-between gap-2">
            <div>
              <h2 className="text-sm font-semibold tracking-tight text-zinc-900 dark:text-zinc-100">
                2. Mô tả công việc (Job Description)
              </h2>
              <p className="mt-0.5 text-xs text-zinc-500">
                .pdf, .docx, .md, .txt (tối đa 5 MB · 15 trang PDF) hoặc dán text
              </p>
            </div>
            <input
              ref={jdFileInputRef}
              type="file"
              accept=".pdf,.docx,.md,.txt"
              className="hidden"
              onChange={(e) => {
                const f = e.target.files?.[0] ?? null;
                handleSelectFile(f, "jd");
              }}
            />
            <Button
              variant="secondary"
              size="xs"
              onClick={() => jdFileInputRef.current?.click()}
            >
              <Upload className="h-3.5 w-3.5" strokeWidth={1.75} />
              Tải file JD
            </Button>
          </div>

          {activeViolation?.field === "jd" && (
            <div className="mb-3 flex items-start justify-between gap-2 rounded-lg border border-rose-200/70 bg-rose-50 px-3 py-2.5 text-xs text-rose-800 dark:border-rose-900/70 dark:bg-rose-950/40 dark:text-rose-200">
              <div className="flex items-start gap-2">
                <ShieldAlert className="mt-0.5 h-4 w-4 shrink-0 text-rose-600 dark:text-rose-400" strokeWidth={1.75} />
                <div>
                  <span className="mr-1.5 font-mono text-[10.5px] font-semibold">
                    [{activeViolation.error_code}]
                  </span>
                  <span className="leading-relaxed">{activeViolation.message}</span>
                </div>
              </div>
              {activeViolation.error_code === "POSSIBLE_CV_JD_SWAP" && (
                <button
                  type="button"
                  onClick={handleSwapCvJd}
                  className="shrink-0 font-medium underline hover:opacity-80"
                >
                  Đổi chỗ
                </button>
              )}
            </div>
          )}

          {jdFile && (
            <div className="mb-3 flex items-center justify-between rounded-lg border border-zinc-200/80 bg-zinc-50 px-3 py-2 text-xs text-zinc-800 dark:border-zinc-800 dark:bg-zinc-950 dark:text-zinc-200">
              <span className="flex items-center gap-2 font-mono text-xs">
                <FileText className="h-4 w-4 text-zinc-500" strokeWidth={1.75} />
                {jdFile.name} ({Math.max(1, Math.round(jdFile.size / 1024))} KB)
              </span>
              <button
                type="button"
                onClick={() => {
                  setJdFile(null);
                  clearViolations();
                  if (jdFileInputRef.current) jdFileInputRef.current.value = "";
                }}
                className="text-xs font-medium text-zinc-500 underline hover:text-zinc-900 dark:hover:text-zinc-100"
              >
                Gỡ file
              </button>
            </div>
          )}

          <textarea
            value={jdText}
            onChange={(e) => {
              setJdText(e.target.value);
              if (activeViolation?.field === "jd" || activeViolation?.field === "both") {
                clearViolations();
              }
            }}
            disabled={Boolean(jdFile)}
            placeholder="Hoặc dán trực tiếp nội dung JD doanh nghiệp (yêu cầu kỹ năng, kinh nghiệm, trách nhiệm công việc)..."
            rows={12}
            className="w-full flex-1 resize-none rounded-lg border border-zinc-200/80 bg-[#FAFAFA] p-3.5 font-mono text-xs leading-relaxed text-zinc-800 placeholder:text-zinc-400 focus:border-zinc-400 focus:bg-white focus:outline-none disabled:opacity-50 dark:border-zinc-800 dark:bg-zinc-950 dark:text-zinc-200 dark:focus:border-zinc-600 dark:focus:bg-zinc-950"
          />

          {!jdFile && (
            <div className="mt-2 flex items-center justify-between font-mono text-[11px] text-zinc-400">
              <span>
                {jdCharCount > 0 &&
                jdCharCount < MIN_TEXT_CHARS &&
                jdWordCount < MIN_TEXT_WORDS
                  ? `Cần tối thiểu ${MIN_TEXT_CHARS} ký tự hoặc ${MIN_TEXT_WORDS} từ`
                  : `${jdWordCount} từ`}
              </span>
              <span
                className={cn(
                  jdCharCount > MAX_TEXT_CHARS && "font-semibold text-rose-600"
                )}
              >
                {jdCharCount.toLocaleString("vi-VN")} /{" "}
                {MAX_TEXT_CHARS.toLocaleString("vi-VN")} ký tự
              </span>
            </div>
          )}
        </section>
      </div>

      {/* Thanh hành động */}
      <div className="mt-5 flex flex-col items-start justify-between gap-3 rounded-xl border border-zinc-200/80 bg-white px-5 py-3.5 lg:flex-row lg:items-center dark:border-zinc-800 dark:bg-zinc-900">
        <div className="flex flex-wrap items-center gap-5">
          <div className="flex items-center gap-2.5">
            <span className="inline-flex items-center gap-1.5 text-xs font-medium text-zinc-600 dark:text-zinc-300">
              <Languages className="h-4 w-4 text-zinc-400" strokeWidth={1.75} />
              Ngôn ngữ xuất
            </span>
            <div className="inline-flex rounded-lg bg-zinc-100 p-1 dark:bg-zinc-800/90">
              {(
                [
                  { id: "auto", label: "Tự động" },
                  { id: "en", label: "English" },
                  { id: "vi", label: "Tiếng Việt" },
                ] as const
              ).map((opt) => (
                <button
                  key={opt.id}
                  type="button"
                  onClick={() => setOutputLanguage(opt.id)}
                  className={cn(
                    "rounded-md px-2.5 py-1 text-xs font-medium transition-colors",
                    outputLanguage === opt.id
                      ? "bg-white text-zinc-900 shadow-xs dark:bg-zinc-900 dark:text-zinc-100"
                      : "text-zinc-500 hover:text-zinc-900 dark:text-zinc-400 dark:hover:text-zinc-200"
                  )}
                >
                  {opt.label}
                </button>
              ))}
            </div>
          </div>

          <label className="flex cursor-pointer items-center gap-2 text-xs text-zinc-500 dark:text-zinc-400">
            <input
              type="checkbox"
              checked={useLlmIngest}
              onChange={(e) => setUseLlmIngest(e.target.checked)}
              className="h-3.5 w-3.5 rounded border-zinc-300 accent-zinc-900 dark:accent-zinc-100"
            />
            Dùng LLM hỗ trợ tách CV/JD
          </label>
        </div>

        <Button
          variant="primary"
          size="md"
          disabled={!canSubmit || !backendReachable}
          onClick={handleSubmitClick}
        >
          Phân tích &amp; Tạo bản nháp
          <ArrowRight className="h-4 w-4" strokeWidth={1.75} />
        </Button>
      </div>

      {/* Danh sách phiên làm việc gần đây (dạng danh sách kẻ mảnh, không lồng card) */}
      {history.length > 0 && (
        <section className="mt-8 overflow-hidden rounded-xl border border-zinc-200/80 bg-white dark:border-zinc-800 dark:bg-zinc-900">
          <div className="flex items-center justify-between border-b border-zinc-100 px-5 py-3.5 dark:border-zinc-800">
            <div className="flex items-center gap-2">
              <History className="h-4 w-4 text-zinc-400" strokeWidth={1.75} />
              <h2 className="text-sm font-semibold tracking-tight text-zinc-900 dark:text-zinc-100">
                Phiên làm việc gần đây ({history.length})
              </h2>
            </div>
            <span className="text-xs text-zinc-400">
              Bấm vào phiên để mở lại tiếp tục duyệt
            </span>
          </div>

          <div className="divide-y divide-zinc-100 dark:divide-zinc-800/80">
            {history.slice(0, 6).map((item) => (
              <div
                key={item.session_id}
                className="group flex items-center justify-between gap-3 px-5 py-3.5 transition-colors hover:bg-zinc-50/70 dark:hover:bg-zinc-800/40"
              >
                <button
                  type="button"
                  onClick={() => onSelectSession(item.session_id)}
                  className="min-w-0 flex-1 text-left"
                >
                  <div className="truncate text-sm font-medium tracking-tight text-zinc-900 dark:text-zinc-100">
                    {item.target_role || item.candidate_name}
                    {item.company_name ? ` · ${item.company_name}` : ""}
                  </div>
                  <div className="mt-0.5 flex flex-wrap items-center gap-x-2 text-xs text-zinc-400">
                    <span className="text-zinc-500 dark:text-zinc-400">{item.candidate_name}</span>
                    <span>·</span>
                    <span className="font-mono">
                      {item.jd_reqs_count} JD · {item.accepted_diffs_count}/{item.diffs_count} CV
                    </span>
                    {item.updated_at && (
                      <>
                        <span>·</span>
                        <span className="inline-flex items-center gap-1 font-mono">
                          <Clock className="h-3 w-3" strokeWidth={1.75} />
                          {new Date(item.updated_at).toLocaleString("vi-VN", {
                            day: "2-digit",
                            month: "2-digit",
                            hour: "2-digit",
                            minute: "2-digit",
                          })}
                        </span>
                      </>
                    )}
                  </div>
                </button>

                <button
                  type="button"
                  onClick={() => onDeleteSession(item.session_id)}
                  title="Xóa phiên này"
                  className="rounded-lg p-1.5 text-zinc-400 opacity-0 transition-opacity hover:bg-rose-50 hover:text-rose-600 group-hover:opacity-100 dark:hover:bg-rose-950/50 dark:hover:text-rose-400"
                >
                  <Trash2 className="h-4 w-4" strokeWidth={1.75} />
                </button>
              </div>
            ))}
          </div>
        </section>
      )}
    </main>
  );
}
