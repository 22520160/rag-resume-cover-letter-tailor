import { useEffect, useState } from "react";
import {
  ArrowRight,
  Check,
  ExternalLink,
  FileCheck2,
  Languages,
  Mail,
  Moon,
  ShieldCheck,
  Sparkles,
  Sun,
} from "lucide-react";
import { Badge } from "@/components/ui/Badge";
import { Button } from "@/components/ui/Button";
import { fetchAuthConfig, getGoogleLoginUrl } from "@/lib/api";

interface LandingPageProps {
  darkMode: boolean;
  onToggleDark: () => void;
  onNavigate: (path: string) => void;
}

function GoogleIcon() {
  return (
    <svg className="h-4 w-4 shrink-0" viewBox="0 0 24 24" aria-hidden="true">
      <path
        fill="#4285F4"
        d="M23.49 12.27c0-.79-.07-1.54-.2-2.27H12v4.3h6.44a5.5 5.5 0 0 1-2.39 3.61v3h3.87c2.26-2.08 3.57-5.15 3.57-8.64z"
      />
      <path
        fill="#34A853"
        d="M12 24c3.24 0 5.95-1.07 7.93-2.91l-3.87-3c-1.07.72-2.45 1.15-4.06 1.15-3.12 0-5.77-2.11-6.72-4.95H1.28v3.09A12 12 0 0 0 12 24z"
      />
      <path
        fill="#FBBC05"
        d="M5.28 14.29A7.2 7.2 0 0 1 4.9 12c0-.79.14-1.56.38-2.29V6.62H1.28A12 12 0 0 0 0 12c0 1.94.46 3.77 1.28 5.38l4-3.09z"
      />
      <path
        fill="#EA4335"
        d="M12 4.76c1.76 0 3.34.61 4.58 1.8l3.44-3.44C17.95 1.19 15.24 0 12 0A12 12 0 0 0 1.28 6.62l4 3.09C6.23 6.87 8.88 4.76 12 4.76z"
      />
    </svg>
  );
}

const PILLARS = [
  {
    num: "01",
    icon: ShieldCheck,
    title: "Chống ảo giác tuyệt đối",
    desc: "Dual-Index Hybrid RAG (pgvector + FTS) tách biệt sự thật CV và yêu cầu JD, chặn hoàn toàn kỹ năng «Thiếu» lọt vào bản nháp.",
  },
  {
    num: "02",
    icon: FileCheck2,
    title: "Input Guardrails 4 lớp (0 token)",
    desc: "Tự động phát hiện PDF ảnh scan, dán nhầm CV ↔ JD, file giả định dạng và chặn Prompt Injection Anh–Việt trước khi gọi LLM.",
  },
  {
    num: "03",
    icon: Sparkles,
    title: "LLM-as-a-Judge & Rollback",
    desc: "Chấm điểm tách biệt CV và Cover Letter, hỗ trợ AI tự sửa theo từng lỗi và nút quay lại bản cũ nguyên vẹn nếu chấm lại bị tụt điểm.",
  },
  {
    num: "04",
    icon: Languages,
    title: "Song ngữ EN/VI & Xuất file ATS",
    desc: "Chuyển đổi ngôn ngữ tức thì bằng cache 0 token (chuẩn hóa tên & địa chỉ), xuất .docx / .pdf chuẩn ATS giữ nguyên style CV gốc.",
  },
];

const EVAL_METRICS = [
  { value: "100%", label: "Attack Block Rate", sub: "9/9 ca injection, swap, PDF scan" },
  { value: "0%", label: "False Positive", sub: "0/4 ca CV/JD biên bị chặn nhầm" },
  { value: "100%", label: "Citation Validity", sub: "Mọi fact_id khớp CV gốc" },
  { value: "100%", label: "Numeric Preservation", sub: "Không tự bịa số liệu / KPI" },
];

export function LandingPage({
  darkMode,
  onToggleDark,
  onNavigate,
}: LandingPageProps) {
  const [googleEnabled, setGoogleEnabled] = useState(true);
  const [notice, setNotice] = useState<string | null>(null);

  useEffect(() => {
    fetchAuthConfig()
      .then((cfg) => setGoogleEnabled(cfg.google_enabled))
      .catch(() => setGoogleEnabled(false));
  }, []);

  const handleGoogleCta = () => {
    if (!googleEnabled) {
      setNotice(
        "Google Login chưa bật trên môi trường này — chuyển sang đăng nhập bằng Email/Mật khẩu."
      );
      onNavigate("/login");
      return;
    }
    window.location.href = getGoogleLoginUrl();
  };

  return (
    <div className="flex min-h-screen flex-col bg-[#FAFAFA] text-zinc-900 dark:bg-zinc-950 dark:text-zinc-100">
      {/* Top Navbar */}
      <header className="sticky top-0 z-30 border-b border-zinc-200/70 bg-white/80 backdrop-blur-sm dark:border-zinc-800 dark:bg-zinc-900/80">
        <div className="mx-auto flex h-14 max-w-5xl items-center justify-between px-4 sm:px-6">
          <div className="flex items-center gap-2.5">
            <div className="flex h-7 w-7 items-center justify-center rounded-lg bg-zinc-900 font-mono text-xs font-semibold text-white dark:bg-zinc-100 dark:text-zinc-900">
              G
            </div>
            <span className="text-sm font-semibold tracking-tight text-zinc-900 dark:text-zinc-100">
              grounded-cv-jd-tailor
            </span>
          </div>

          <div className="flex items-center gap-2">
            <Button
              variant="ghost"
              size="sm"
              onClick={onToggleDark}
              aria-label="Chuyển giao diện sáng tối"
              className="w-8 px-0"
            >
              {darkMode ? (
                <Sun className="h-4 w-4" strokeWidth={1.75} />
              ) : (
                <Moon className="h-4 w-4" strokeWidth={1.75} />
              )}
            </Button>
            <Button
              variant="secondary"
              size="sm"
              onClick={() => onNavigate("/login")}
            >
              Đăng nhập
            </Button>
            <Button
              variant="primary"
              size="sm"
              onClick={() => onNavigate("/register")}
              className="hidden sm:inline-flex"
            >
              Bắt đầu ngay
              <ArrowRight className="h-3.5 w-3.5" strokeWidth={1.75} />
            </Button>
          </div>
        </div>
      </header>

      <main className="mx-auto w-full max-w-5xl flex-1 px-4 sm:px-6">
        {/* Hero Section */}
        <section className="py-14 text-center sm:py-20">
          <div className="mb-5 flex justify-center">
            <Badge tone="neutral" mono>
              DUAL-INDEX RAG · ZERO-HALLUCINATION
            </Badge>
          </div>

          <h1 className="mx-auto max-w-3xl text-3xl font-semibold leading-[1.15] tracking-tight text-zinc-900 sm:text-4xl lg:text-[44px] dark:text-zinc-100">
            Tối ưu CV &amp; Cover Letter bám sát sự thật từ CV gốc.
          </h1>

          <p className="mx-auto mt-4 max-w-2xl text-sm leading-relaxed text-zinc-500 sm:text-base dark:text-zinc-400">
            Mọi chỉnh sửa đều gắn mã trích dẫn{" "}
            <span className="font-mono text-[13px] text-zinc-800 dark:text-zinc-200">
              fact_id (F00x)
            </span>{" "}
            trỏ trực tiếp về bằng chứng gốc, được kiểm chứng bằng LLM-as-a-Judge và xuất
            file PDF/DOCX chuẩn ATS giữ nguyên style.
          </p>

          {notice && (
            <p className="mx-auto mt-3 max-w-md text-xs text-zinc-500">{notice}</p>
          )}

          <div className="mt-8 flex flex-col items-center justify-center gap-3 sm:flex-row">
            <Button
              variant="primary"
              size="md"
              onClick={handleGoogleCta}
              className="h-10 w-full px-5 sm:w-auto"
            >
              <GoogleIcon />
              <span>Tiếp tục với Google</span>
            </Button>
            <Button
              variant="secondary"
              size="md"
              onClick={() => onNavigate("/login")}
              className="h-10 w-full px-5 sm:w-auto"
            >
              <Mail className="h-4 w-4 text-zinc-500" strokeWidth={1.75} />
              <span>Đăng nhập bằng Email</span>
            </Button>
          </div>
        </section>

        {/* Preview / Mockup đối chiếu chứng cứ trực quan */}
        <section aria-label="Xem trước giao diện đối chiếu chứng cứ" className="pb-14 sm:pb-16">
          <div className="overflow-hidden rounded-xl border border-zinc-200/80 bg-white dark:border-zinc-800 dark:bg-zinc-900">
            {/* Mockup Top Chrome */}
            <div className="flex flex-wrap items-center justify-between gap-3 border-b border-zinc-100 bg-[#FAFAFA] px-5 py-3 dark:border-zinc-800 dark:bg-zinc-950/60">
              <div className="flex items-center gap-2 text-xs text-zinc-500">
                <span className="h-2 w-2 rounded-full bg-zinc-300 dark:bg-zinc-700" />
                <span className="font-mono text-[11.5px] text-zinc-600 dark:text-zinc-400">
                  workspace / evidence-grounding
                </span>
              </div>
              <div className="flex items-center gap-2.5">
                <Badge tone="matched" mono>
                  PASS
                </Badge>
                <span className="rounded-md border border-zinc-200/80 bg-white px-2 py-0.5 font-mono text-xs font-semibold text-zinc-900 dark:border-zinc-700 dark:bg-zinc-900 dark:text-zinc-100">
                  Judge 9.2/10
                </span>
              </div>
            </div>

            {/* Mockup 2-column content */}
            <div className="grid grid-cols-1 divide-y divide-zinc-100 lg:grid-cols-12 lg:divide-x lg:divide-y-0 dark:divide-zinc-800">
              {/* Left: JD Requirement */}
              <div className="p-5 sm:p-6 lg:col-span-5">
                <div className="mb-3 flex items-center justify-between gap-2">
                  <span className="font-mono text-xs text-zinc-400">
                    JD REQUIREMENT · R002
                  </span>
                  <Badge tone="matched">Khớp</Badge>
                </div>
                <p className="text-sm font-medium leading-relaxed text-zinc-900 dark:text-zinc-100">
                  Thiết kế hệ thống RAG tìm kiếm lai kết hợp PostgreSQL/pgvector và tối ưu
                  độ trễ truy vấn REST API trong môi trường production.
                </p>
                <p className="mt-2.5 text-xs leading-relaxed text-zinc-500 dark:text-zinc-400">
                  Khớp trực tiếp bằng chứng thực tế từ CV gốc — bảo toàn nguyên số liệu,
                  không thêm công nghệ ngoài CV.
                </p>
                <div className="mt-4 flex flex-wrap items-center gap-1.5 border-t border-zinc-100 pt-3 font-mono text-xs text-zinc-400 dark:border-zinc-800">
                  <span className="font-sans text-[11px]">Bằng chứng:</span>
                  <span className="rounded-md border border-zinc-200/70 bg-zinc-100 px-1.5 py-0.5 text-zinc-700 dark:border-zinc-700 dark:bg-zinc-800 dark:text-zinc-300">
                    F004
                  </span>
                  <span className="rounded-md border border-zinc-200/70 bg-zinc-100 px-1.5 py-0.5 text-zinc-700 dark:border-zinc-700 dark:bg-zinc-800 dark:text-zinc-300">
                    F018
                  </span>
                </div>
              </div>

              {/* Right: Tailored CV Diff + Judge */}
              <div className="p-5 sm:p-6 lg:col-span-7">
                <div className="mb-3 flex items-center justify-between gap-2">
                  <span className="font-mono text-xs text-zinc-400">
                    CV DIFF · KINH NGHIỆM
                  </span>
                  <span className="inline-flex items-center gap-1 text-xs font-medium text-emerald-700 dark:text-emerald-400">
                    <Check className="h-3.5 w-3.5" strokeWidth={1.75} />
                    Đã chấp nhận
                  </span>
                </div>

                <p className="text-xs leading-relaxed text-zinc-400 line-through decoration-zinc-300 dark:text-zinc-500 dark:decoration-zinc-700">
                  Làm hệ thống tìm kiếm tài liệu nội bộ bằng FastAPI và Postgres, giúp trả lời nhanh hơn.
                </p>

                <div className="mt-2.5 rounded-lg border border-emerald-200/60 bg-emerald-50/45 px-4 py-3 text-sm leading-relaxed text-zinc-900 dark:border-emerald-900/50 dark:bg-emerald-950/20 dark:text-zinc-100">
                  Xây dựng hệ thống Hybrid RAG bằng Python, FastAPI và PostgreSQL/pgvector
                  xử lý <span className="font-mono font-medium">18k</span> truy vấn/ngày,
                  giảm <span className="font-mono font-medium">42%</span> độ trễ phản hồi
                  nhờ kết hợp FTS và vector search.
                </div>

                <div className="mt-4 flex flex-wrap items-center justify-between gap-2 border-t border-zinc-100 pt-3 dark:border-zinc-800">
                  <div className="flex flex-wrap items-center gap-1.5 font-mono text-xs">
                    <span className="font-sans text-[11px] text-zinc-400">Nguồn:</span>
                    <span className="rounded-md border border-zinc-200/70 bg-zinc-100 px-1.5 py-0.5 text-zinc-700 dark:border-zinc-700 dark:bg-zinc-800 dark:text-zinc-300">
                      F004
                    </span>
                    <span className="rounded-md border border-zinc-200/70 bg-zinc-100 px-1.5 py-0.5 text-zinc-700 dark:border-zinc-700 dark:bg-zinc-800 dark:text-zinc-300">
                      F018
                    </span>
                    <span className="rounded-md border border-zinc-200/70 bg-zinc-100 px-1.5 py-0.5 text-zinc-500 dark:border-zinc-700 dark:bg-zinc-800 dark:text-zinc-400">
                      R002
                    </span>
                  </div>
                  <span className="font-mono text-[11px] text-zinc-400">
                    Groundedness 9.6 · JD 9.1 · ATS 8.9
                  </span>
                </div>
              </div>
            </div>
          </div>
        </section>

        {/* 4 Trụ cột nổi bật */}
        <section className="pb-14 sm:pb-16">
          <div className="mb-6">
            <h2 className="text-lg font-semibold tracking-tight text-zinc-900 dark:text-zinc-100">
              Thiết kế kỹ thuật hướng độ tin cậy
            </h2>
            <p className="mt-1 text-sm text-zinc-500 dark:text-zinc-400">
              Kiểm soát ảo giác ở mọi tầng từ đầu vào, truy hồi, kiểm định đến xuất file.
            </p>
          </div>

          <div className="grid grid-cols-1 gap-4 sm:grid-cols-2">
            {PILLARS.map((item) => {
              const Icon = item.icon;
              return (
                <div
                  key={item.num}
                  className="rounded-xl border border-zinc-200/80 bg-white p-5 transition-colors hover:border-zinc-300 dark:border-zinc-800 dark:bg-zinc-900 dark:hover:border-zinc-700"
                >
                  <div className="mb-3 flex items-center justify-between">
                    <div className="flex h-8 w-8 items-center justify-center rounded-lg border border-zinc-200/80 bg-[#FAFAFA] text-zinc-700 dark:border-zinc-800 dark:bg-zinc-950 dark:text-zinc-300">
                      <Icon className="h-4 w-4" strokeWidth={1.75} />
                    </div>
                    <span className="font-mono text-xs text-zinc-400">
                      {item.num}
                    </span>
                  </div>
                  <h3 className="text-sm font-semibold tracking-tight text-zinc-900 dark:text-zinc-100">
                    {item.title}
                  </h3>
                  <p className="mt-1.5 text-sm leading-relaxed text-zinc-500 dark:text-zinc-400">
                    {item.desc}
                  </p>
                </div>
              );
            })}
          </div>
        </section>

        {/* Dải chỉ số đánh giá (Eval Metrics Strip) */}
        <section className="pb-16 sm:pb-20">
          <div className="overflow-hidden rounded-xl border border-zinc-200/80 bg-white dark:border-zinc-800 dark:bg-zinc-900">
            <div className="flex flex-wrap items-center justify-between gap-2 border-b border-zinc-100 px-5 py-3 dark:border-zinc-800">
              <span className="text-xs font-semibold tracking-tight text-zinc-900 dark:text-zinc-100">
                Kết quả Offline Evaluation Suite
              </span>
              <span className="font-mono text-[11px] text-zinc-400">
                eval/run_eval.py · 6 cặp CV–JD song ngữ + 13 ca Guardrails
              </span>
            </div>
            <div className="grid grid-cols-2 divide-y divide-zinc-100 lg:grid-cols-4 lg:divide-x lg:divide-y-0 dark:divide-zinc-800">
              {EVAL_METRICS.map((m) => (
                <div key={m.label} className="p-5">
                  <div className="font-mono text-2xl font-semibold tracking-tight text-zinc-900 dark:text-zinc-100">
                    {m.value}
                  </div>
                  <div className="mt-1 text-xs font-medium text-zinc-700 dark:text-zinc-300">
                    {m.label}
                  </div>
                  <div className="mt-0.5 text-[11px] text-zinc-400">
                    {m.sub}
                  </div>
                </div>
              ))}
            </div>
          </div>
        </section>
      </main>

      {/* Footer tối giản */}
      <footer className="border-t border-zinc-200/70 bg-white/70 dark:border-zinc-800 dark:bg-zinc-900/50">
        <div className="mx-auto flex max-w-5xl flex-col items-center justify-between gap-3 px-4 py-6 text-xs text-zinc-500 sm:flex-row sm:px-6 dark:text-zinc-400">
          <div className="flex items-center gap-2">
            <span className="font-mono font-semibold text-zinc-900 dark:text-zinc-100">
              grounded-cv-jd-tailor
            </span>
            <span className="text-zinc-300 dark:text-zinc-700">·</span>
            <span>Dual-Index RAG Resume &amp; Cover Letter Tailor</span>
          </div>

          <div className="flex items-center gap-5">
            <button
              type="button"
              onClick={() => onNavigate("/privacy")}
              className="transition-colors hover:text-zinc-900 dark:hover:text-zinc-100"
            >
              Chính sách bảo mật
            </button>
            <a
              href="https://github.com/22520160/rag-resume-cover-letter-tailor"
              target="_blank"
              rel="noreferrer"
              className="inline-flex items-center gap-1 transition-colors hover:text-zinc-900 dark:hover:text-zinc-100"
            >
              <span>GitHub</span>
              <ExternalLink className="h-3 w-3" strokeWidth={1.75} />
            </a>
          </div>
        </div>
      </footer>
    </div>
  );
}
