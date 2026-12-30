import { useEffect, useRef, useState } from "react";
import { FileCheck2, X } from "lucide-react";
import { Badge } from "@/components/ui/Badge";
import { cn } from "@/lib/utils";
import type { CvFact } from "@/types/api";

interface FactChipProps {
  factId: string;
  fact?: CvFact;
  isHighlighted?: boolean;
  onHighlight?: (factId: string | null) => void;
}

const SECTION_VI: Record<string, string> = {
  summary: "Tóm tắt",
  experience: "Kinh nghiệm",
  project: "Dự án",
  education: "Học vấn",
  skill: "Kỹ năng",
  certification: "Chứng chỉ",
  other: "Khác",
};

export function FactChip({
  factId,
  fact,
  isHighlighted = false,
  onHighlight,
}: FactChipProps) {
  const [open, setOpen] = useState(false);
  const containerRef = useRef<HTMLDivElement>(null);

  useEffect(() => {
    if (!open) return;
    const handleOutside = (e: MouseEvent) => {
      if (
        containerRef.current &&
        !containerRef.current.contains(e.target as Node)
      ) {
        setOpen(false);
        onHighlight?.(null);
      }
    };
    const handleKey = (e: KeyboardEvent) => {
      if (e.key === "Escape") {
        setOpen(false);
        onHighlight?.(null);
      }
    };
    document.addEventListener("mousedown", handleOutside);
    document.addEventListener("keydown", handleKey);
    return () => {
      document.removeEventListener("mousedown", handleOutside);
      document.removeEventListener("keydown", handleKey);
    };
  }, [open, onHighlight]);

  return (
    <div ref={containerRef} className="relative inline-block">
      <button
        type="button"
        onClick={() => {
          const next = !open;
          setOpen(next);
          onHighlight?.(next ? factId : null);
        }}
        onMouseEnter={() => onHighlight?.(factId)}
        onMouseLeave={() => {
          if (!open) onHighlight?.(null);
        }}
        className={cn(
          "inline-flex items-center gap-1 rounded-md border px-1.5 py-0.5 font-mono text-[11px] font-medium transition-colors focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-indigo-500/40",
          !fact
            ? "border-rose-200 bg-rose-50 text-rose-700 dark:border-rose-800/60 dark:bg-rose-950/50 dark:text-rose-300"
            : isHighlighted || open
              ? "border-indigo-400 bg-indigo-50 text-indigo-700 dark:border-indigo-500 dark:bg-indigo-950/60 dark:text-indigo-200"
              : "border-zinc-200 bg-zinc-50 text-zinc-700 hover:border-indigo-300 hover:bg-indigo-50/50 hover:text-indigo-700 dark:border-zinc-700 dark:bg-zinc-800/70 dark:text-zinc-300 dark:hover:border-indigo-700 dark:hover:text-indigo-200"
        )}
        title={
          fact
            ? `Bấm để xem câu gốc ${factId} trong CV`
            : `Không tìm thấy mã nguồn ${factId} trong CV gốc`
        }
      >
        <FileCheck2 className="h-3 w-3 opacity-70" strokeWidth={1.6} />
        {factId}
      </button>

      {open && (
        <div
          role="dialog"
          aria-label={`Chứng cứ gốc ${factId}`}
          className="absolute left-0 top-full z-40 mt-1.5 w-80 rounded-lg border border-zinc-200 bg-white p-3 text-left shadow-sm dark:border-zinc-700 dark:bg-zinc-900"
        >
          <div className="mb-2 flex items-center justify-between gap-2">
            <div className="flex items-center gap-1.5">
              <Badge tone={fact ? "accent" : "missing"} mono>
                {factId}
              </Badge>
              {fact && (
                <Badge tone="neutral">
                  {SECTION_VI[fact.section] ?? fact.section}
                </Badge>
              )}
            </div>
            <button
              type="button"
              onClick={() => {
                setOpen(false);
                onHighlight?.(null);
              }}
              className="rounded p-0.5 text-zinc-400 hover:bg-zinc-100 hover:text-zinc-700 dark:hover:bg-zinc-800 dark:hover:text-zinc-200"
              aria-label="Đóng khung chứng cứ"
            >
              <X className="h-3.5 w-3.5" />
            </button>
          </div>

          {fact ? (
            <div className="space-y-2">
              {(fact.role || fact.period) && (
                <div className="text-[11px] font-medium text-zinc-500 dark:text-zinc-400">
                  {fact.role}
                  {fact.role && fact.period ? " · " : ""}
                  {fact.period && <span className="font-mono">{fact.period}</span>}
                </div>
              )}
              <p className="rounded-md border border-zinc-200/80 bg-slate-50 p-2 text-xs leading-relaxed text-zinc-800 dark:border-zinc-800 dark:bg-zinc-950 dark:text-zinc-200">
                {fact.content}
              </p>
              {(fact.metrics.length > 0 || fact.entities.length > 0) && (
                <div className="flex flex-wrap gap-1 pt-0.5">
                  {fact.metrics.map((m) => (
                    <Badge key={m} tone="matched" mono>
                      {m}
                    </Badge>
                  ))}
                  {fact.entities.map((e) => (
                    <Badge key={e} tone="neutral" mono>
                      {e}
                    </Badge>
                  ))}
                </div>
              )}
            </div>
          ) : (
            <p className="text-xs text-rose-600 dark:text-rose-400">
              Mã <span className="font-mono">{factId}</span> không tồn tại trong CV gốc.
            </p>
          )}
        </div>
      )}
    </div>
  );
}
