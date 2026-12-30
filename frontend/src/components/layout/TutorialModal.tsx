import { useEffect, useState } from "react";
import {
  ArrowLeft,
  ArrowRight,
  BookOpen,
  Check,
  Download,
  FileSearch,
  GitCompare,
  Upload,
  X,
} from "lucide-react";
import { Badge } from "@/components/ui/Badge";
import { Button } from "@/components/ui/Button";
import { cn } from "@/lib/utils";

interface TutorialModalProps {
  open: boolean;
  onClose: () => void;
}

const STEPS = [
  {
    step: 1,
    title: "Tải CV gốc & dán Job Description",
    icon: Upload,
    summary:
      "CV gốc là nguồn sự thật duy nhất (cv_facts). Hệ thống không bao giờ tự bịa thêm kỹ năng, số liệu hay chứng chỉ ngoài CV.",
    bullets: [
      "Tải lên file CV định dạng .pdf (dạng text), .docx, .md hoặc dán trực tiếp nội dung CV vào ô bên trái.",
      "Dán toàn bộ mô tả công việc (JD) vào ô bên phải — nên bao gồm đủ Yêu cầu bắt buộc, Trách nhiệm và Điểm cộng.",
      "Bấm «Phân tích & Tạo bản nháp» để hệ thống tách CV thành các fact nguyên tử (F001, F002...) và JD thành từng yêu cầu (R001, R002...).",
    ],
    visual: (
      <div className="flex flex-wrap items-center gap-2 rounded-md border border-zinc-200 bg-slate-50 p-3 text-xs dark:border-zinc-800 dark:bg-zinc-950">
        <Badge tone="accent" mono>
          CV gốc → F001..F012
        </Badge>
        <span className="text-zinc-400">+</span>
        <Badge tone="neutral" mono>
          JD → R001..R008
        </Badge>
        <span className="text-zinc-400">→</span>
        <Badge tone="matched" mono>
          Dual-Index RAG (pgvector + FTS)
        </Badge>
      </div>
    ),
  },
  {
    step: 2,
    title: "Tab 1 — Phân tích JD & Câu hỏi Skill Gap",
    icon: FileSearch,
    summary:
      "Mỗi yêu cầu trong JD được đối chiếu bằng tìm kiếm lai và phân loại thành 3 trạng thái rõ ràng:",
    bullets: [
      "Khớp: CV có bằng chứng trực tiếp — được phép dùng để tối ưu bullet CV và viết thân bài Cover Letter.",
      "Liền kề: CV có kinh nghiệm tương đương (VD: CV có RabbitMQ, JD cần Kafka) — diễn đạt thận trọng, không nhận vơ.",
      "Thiếu: Không có trong CV — bị chặn hoàn toàn khỏi bản nháp và chuyển thành Câu hỏi Skill Gap ở thanh bên phải.",
    ],
    visual: (
      <div className="flex flex-wrap items-center gap-2 rounded-md border border-zinc-200 bg-slate-50 p-3 dark:border-zinc-800 dark:bg-zinc-950">
        <Badge tone="matched">Khớp</Badge>
        <Badge tone="adjacent">Liền kề</Badge>
        <Badge tone="missing">Thiếu</Badge>
      </div>
    ),
  },
  {
    step: 3,
    title: "Tab 2 — Duyệt Sửa CV & đối chiếu nguồn",
    icon: GitCompare,
    summary:
      "Mọi đề xuất chỉnh sửa hiển thị thoáng rõ (cũ gạch mờ, mới nền xanh nhạt) kèm dòng link nguồn ở chân thẻ.",
    bullets: [
      "Di chuột hoặc bấm vào mã nguồn (VD: F002, R001) ở chân thẻ để xem nguyên văn câu gốc ở bảng đối chiếu bên phải.",
      "Bấm «Chấp nhận» hoặc «Từ chối» cho từng mục — chỉ các mục đã chấp nhận mới áp dụng khi xuất file.",
      "Duyệt nhanh bằng phím tắt ở thanh nổi dưới màn hình: J / K chuyển mục, A Chấp nhận, R Từ chối.",
    ],
    visual: (
      <div className="flex flex-wrap items-center gap-3 rounded-md border border-zinc-200 bg-slate-50 p-3 text-xs text-zinc-600 dark:border-zinc-800 dark:bg-zinc-950 dark:text-zinc-300">
        <span className="inline-flex items-center gap-1">
          <kbd className="rounded border border-zinc-300 bg-white px-1.5 py-0.5 font-mono text-[11px] dark:border-zinc-700 dark:bg-zinc-900">
            J
          </kbd>
          <kbd className="rounded border border-zinc-300 bg-white px-1.5 py-0.5 font-mono text-[11px] dark:border-zinc-700 dark:bg-zinc-900">
            K
          </kbd>
          Chuyển mục
        </span>
        <span className="inline-flex items-center gap-1">
          <kbd className="rounded border border-zinc-300 bg-white px-1.5 py-0.5 font-mono text-[11px] dark:border-zinc-700 dark:bg-zinc-900">
            A
          </kbd>
          Chấp nhận
        </span>
        <span className="inline-flex items-center gap-1">
          <kbd className="rounded border border-zinc-300 bg-white px-1.5 py-0.5 font-mono text-[11px] dark:border-zinc-700 dark:bg-zinc-900">
            R
          </kbd>
          Từ chối
        </span>
      </div>
    ),
  },
  {
    step: 4,
    title: "Tab 3 — Cover Letter, Kiểm chứng & Xuất file",
    icon: Download,
    summary:
      "Bộ kiểm chứng hậu sinh (Post-Generation Verifier) tự động rà soát mọi con số, mốc năm, công nghệ và mã nguồn trước khi cho phép tải xuống.",
    bullets: [
      "Xem báo cáo Bộ kiểm chứng ở thanh bên phải: xanh «Đã xác thực · 0 lỗi» nghĩa là an toàn để xuất.",
      "Nếu có cảnh báo, bấm vào mã lỗi để nhảy thẳng tới đoạn bị lệch và bấm «Từ chối» mục đó.",
      "Duyệt các đoạn Cover Letter rồi bấm nút «Xuất file» trên góc phải thanh trên cùng để tải .md, .docx hoặc .pdf.",
    ],
    visual: (
      <div className="flex flex-wrap items-center gap-2 rounded-md border border-zinc-200 bg-slate-50 p-3 dark:border-zinc-800 dark:bg-zinc-950">
        <Badge tone="matched" mono>
          ĐÃ XÁC THỰC · 0 LỖI
        </Badge>
        <span className="text-xs text-zinc-400">→</span>
        <Badge tone="neutral" mono>
          .MD
        </Badge>
        <Badge tone="neutral" mono>
          .DOCX
        </Badge>
        <Badge tone="neutral" mono>
          .PDF
        </Badge>
      </div>
    ),
  },
];

export function TutorialModal({ open, onClose }: TutorialModalProps) {
  const [stepIdx, setStepIdx] = useState(0);

  useEffect(() => {
    if (!open) return;
    const onKey = (e: KeyboardEvent) => {
      if (e.key === "Escape") onClose();
    };
    document.addEventListener("keydown", onKey);
    return () => document.removeEventListener("keydown", onKey);
  }, [open, onClose]);

  if (!open) return null;

  const current = STEPS[stepIdx];
  const Icon = current.icon;

  return (
    <div
      className="fixed inset-0 z-50 flex items-center justify-center bg-zinc-950/50 p-4 backdrop-blur-[1px]"
      onMouseDown={(e) => {
        if (e.target === e.currentTarget) onClose();
      }}
    >
      <div
        role="dialog"
        aria-modal="true"
        aria-label="Hướng dẫn sử dụng từng bước"
        className="w-full max-w-xl overflow-hidden rounded-xl border border-zinc-200/80 bg-white dark:border-zinc-800 dark:bg-zinc-900"
      >
        {/* Header */}
        <div className="flex items-center justify-between border-b border-zinc-200/80 px-5 py-3.5 dark:border-zinc-800">
          <div className="flex items-center gap-2">
            <BookOpen className="h-4 w-4 text-zinc-700 dark:text-zinc-300" strokeWidth={1.75} />
            <h2 className="text-sm font-semibold tracking-tight text-zinc-900 dark:text-zinc-100">
              Hướng dẫn sử dụng từng bước
            </h2>
          </div>
          <button
            type="button"
            onClick={onClose}
            className="rounded-lg p-1 text-zinc-400 hover:bg-zinc-100 hover:text-zinc-900 dark:hover:bg-zinc-800 dark:hover:text-zinc-100"
            aria-label="Đóng hướng dẫn"
          >
            <X className="h-4 w-4" strokeWidth={1.75} />
          </button>
        </div>

        {/* Stepper Pills */}
        <div className="grid grid-cols-4 gap-1.5 border-b border-zinc-200/80 bg-[#FAFAFA] px-5 py-2.5 dark:border-zinc-800 dark:bg-zinc-950/60">
          {STEPS.map((s, idx) => (
            <button
              key={s.step}
              type="button"
              onClick={() => setStepIdx(idx)}
              className={cn(
                "flex items-center justify-center gap-1.5 rounded-lg border px-2 py-1.5 font-mono text-[11px] font-medium transition-colors",
                idx === stepIdx
                  ? "border-zinc-900 bg-zinc-900 text-white dark:border-zinc-100 dark:bg-zinc-100 dark:text-zinc-900"
                  : idx < stepIdx
                    ? "border-emerald-200/70 bg-emerald-50 text-emerald-700 dark:border-emerald-900 dark:bg-emerald-950/30 dark:text-emerald-300"
                    : "border-zinc-200/80 bg-white text-zinc-500 hover:bg-zinc-50 dark:border-zinc-800 dark:bg-zinc-900 dark:text-zinc-400"
              )}
            >
              {idx < stepIdx ? <Check className="h-3 w-3" strokeWidth={1.75} /> : <span>0{s.step}</span>}
              <span className="hidden sm:inline">Bước {s.step}</span>
            </button>
          ))}
        </div>

        {/* Body */}
        <div className="space-y-4 px-5 py-5">
          <div className="flex items-start gap-3">
            <div className="flex h-8 w-8 shrink-0 items-center justify-center rounded-lg border border-zinc-200/80 bg-zinc-50 text-zinc-700 dark:border-zinc-800 dark:bg-zinc-800 dark:text-zinc-200">
              <Icon className="h-4 w-4" strokeWidth={1.75} />
            </div>
            <div>
              <div className="font-mono text-xs font-medium text-zinc-400">
                BƯỚC {current.step} / {STEPS.length}
              </div>
              <h3 className="text-base font-semibold tracking-tight text-zinc-900 dark:text-zinc-100">
                {current.title}
              </h3>
              <p className="mt-1 text-sm leading-relaxed text-zinc-500 dark:text-zinc-400">
                {current.summary}
              </p>
            </div>
          </div>

          <ul className="space-y-2 text-[13px] leading-relaxed text-zinc-700 dark:text-zinc-300">
            {current.bullets.map((b, i) => (
              <li key={i} className="flex items-start gap-2">
                <span className="mt-1.5 h-1.5 w-1.5 shrink-0 rounded-full bg-zinc-400" />
                <span>{b}</span>
              </li>
            ))}
          </ul>

          {current.visual}
        </div>

        {/* Footer */}
        <div className="flex items-center justify-between border-t border-zinc-200 px-5 py-3 dark:border-zinc-800">
          <Button
            variant="secondary"
            size="sm"
            disabled={stepIdx === 0}
            onClick={() => setStepIdx((i) => Math.max(0, i - 1))}
          >
            <ArrowLeft className="h-3.5 w-3.5" />
            Quay lại
          </Button>

          {stepIdx < STEPS.length - 1 ? (
            <Button
              variant="primary"
              size="sm"
              onClick={() => setStepIdx((i) => Math.min(STEPS.length - 1, i + 1))}
            >
              Bước tiếp theo
              <ArrowRight className="h-3.5 w-3.5" />
            </Button>
          ) : (
            <Button variant="primary" size="sm" onClick={onClose}>
              <Check className="h-3.5 w-3.5" />
              Đã hiểu, bắt đầu ngay
            </Button>
          )}
        </div>
      </div>
    </div>
  );
}
