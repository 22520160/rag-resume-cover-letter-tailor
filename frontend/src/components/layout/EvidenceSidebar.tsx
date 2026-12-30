import { FileText, Target, X } from "lucide-react";
import { Badge } from "@/components/ui/Badge";
import type { CvFact, JdReq } from "@/types/api";

export type InspectedSource =
  | { kind: "fact"; id: string }
  | { kind: "req"; id: string }
  | null;

interface EvidenceInspectorCardProps {
  inspected: InspectedSource;
  factsById: Record<string, CvFact>;
  reqsById: Record<string, JdReq>;
  onClear: () => void;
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

const REQ_TYPE_VI: Record<string, string> = {
  must_have: "Yêu cầu bắt buộc",
  responsibility: "Trách nhiệm",
  nice_to_have: "Điểm cộng",
};

export function EvidenceInspectorCard({
  inspected,
  factsById,
  reqsById,
  onClear,
}: EvidenceInspectorCardProps) {
  if (!inspected) {
    return (
      <div className="rounded-xl border border-dashed border-zinc-200 bg-white/70 p-5 text-center dark:border-zinc-800 dark:bg-zinc-900/50">
        <p className="text-xs leading-relaxed text-zinc-500 dark:text-zinc-400">
          Di chuột hoặc bấm vào mã nguồn{" "}
          <span className="font-mono text-zinc-700 dark:text-zinc-300">F00x</span> /{" "}
          <span className="font-mono text-zinc-700 dark:text-zinc-300">R00x</span> ở chân
          mỗi mục để đối chiếu nguyên văn câu gốc tại đây.
        </p>
      </div>
    );
  }

  if (inspected.kind === "fact") {
    const fact = factsById[inspected.id];
    return (
      <div className="rounded-xl border border-zinc-300 bg-white p-5 dark:border-zinc-700 dark:bg-zinc-900">
        <div className="mb-3 flex items-center justify-between gap-2">
          <div className="flex items-center gap-2">
            <FileText className="h-4 w-4 text-zinc-700 dark:text-zinc-300" strokeWidth={1.75} />
            <span className="text-xs font-semibold tracking-tight text-zinc-900 dark:text-zinc-100">
              Nguyên văn CV gốc
            </span>
            <span className="font-mono text-xs text-zinc-400">
              {inspected.id}
            </span>
          </div>
          <button
            type="button"
            onClick={onClear}
            className="rounded-lg p-1 text-zinc-400 hover:bg-zinc-100 hover:text-zinc-900 dark:hover:bg-zinc-800 dark:hover:text-zinc-100"
            aria-label="Đóng bảng đối chiếu"
          >
            <X className="h-4 w-4" strokeWidth={1.75} />
          </button>
        </div>

        {fact ? (
          <div className="space-y-3">
            <div className="flex flex-wrap items-center gap-2 text-xs text-zinc-500 dark:text-zinc-400">
              <span>{SECTION_VI[fact.section] ?? fact.section}</span>
              {fact.role && (
                <>
                  <span>·</span>
                  <span className="font-medium text-zinc-700 dark:text-zinc-300">
                    {fact.role}
                  </span>
                </>
              )}
              {fact.period && (
                <>
                  <span>·</span>
                  <span className="font-mono text-xs text-zinc-400">{fact.period}</span>
                </>
              )}
            </div>

            <p className="rounded-lg border border-zinc-200/70 bg-[#FAFAFA] p-3.5 text-sm leading-relaxed text-zinc-800 dark:border-zinc-800 dark:bg-zinc-950 dark:text-zinc-200">
              {fact.content}
            </p>

            {(fact.metrics.length > 0 || fact.entities.length > 0) && (
              <div className="flex flex-wrap gap-1.5 pt-1">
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
            Không tìm thấy mã nguồn <span className="font-mono">{inspected.id}</span> trong CV gốc.
          </p>
        )}
      </div>
    );
  }

  const req = reqsById[inspected.id];
  return (
    <div className="rounded-xl border border-zinc-300 bg-white p-5 dark:border-zinc-700 dark:bg-zinc-900">
      <div className="mb-3 flex items-center justify-between gap-2">
        <div className="flex items-center gap-2">
          <Target className="h-4 w-4 text-zinc-700 dark:text-zinc-300" strokeWidth={1.75} />
          <span className="text-xs font-semibold tracking-tight text-zinc-900 dark:text-zinc-100">
            Yêu cầu từ JD
          </span>
          <span className="font-mono text-xs text-zinc-400">
            {inspected.id}
          </span>
        </div>
        <button
          type="button"
          onClick={onClear}
          className="rounded-lg p-1 text-zinc-400 hover:bg-zinc-100 hover:text-zinc-900 dark:hover:bg-zinc-800 dark:hover:text-zinc-100"
          aria-label="Đóng bảng đối chiếu"
        >
          <X className="h-4 w-4" strokeWidth={1.75} />
        </button>
      </div>

      {req ? (
        <div className="space-y-3">
          <div className="text-xs text-zinc-500 dark:text-zinc-400">
            {REQ_TYPE_VI[req.type] ?? req.type}
          </div>
          <p className="rounded-lg border border-zinc-200/70 bg-[#FAFAFA] p-3.5 text-sm leading-relaxed text-zinc-800 dark:border-zinc-800 dark:bg-zinc-950 dark:text-zinc-200">
            {req.content}
          </p>
          {req.keywords.length > 0 && (
            <div className="flex flex-wrap gap-1.5">
              {req.keywords.map((kw) => (
                <Badge key={kw} tone="neutral" mono>
                  {kw}
                </Badge>
              ))}
            </div>
          )}
        </div>
      ) : (
        <p className="text-xs text-rose-600 dark:text-rose-400">
          Không tìm thấy yêu cầu <span className="font-mono">{inspected.id}</span>.
        </p>
      )}
    </div>
  );
}
