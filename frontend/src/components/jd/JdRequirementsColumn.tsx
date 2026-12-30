import { useMemo, useState } from "react";
import { HelpCircle } from "lucide-react";
import {
  EvidenceInspectorCard,
  type InspectedSource,
} from "@/components/layout/EvidenceSidebar";
import { Badge, type BadgeTone } from "@/components/ui/Badge";
import { cn } from "@/lib/utils";
import type {
  CoverageItem,
  CoverageStatus,
  CvFact,
  JdReq,
  ReqType,
} from "@/types/api";

interface JdRequirementsColumnProps {
  jdReqs: JdReq[];
  coverage: CoverageItem[];
  factsById: Record<string, CvFact>;
  reqsById: Record<string, JdReq>;
  inspected: InspectedSource;
  onInspect: (src: InspectedSource) => void;
}

const GROUP_LABELS: { type: ReqType; label: string }[] = [
  { type: "must_have", label: "Yêu cầu bắt buộc" },
  { type: "responsibility", label: "Trách nhiệm công việc" },
  { type: "nice_to_have", label: "Điểm cộng / Ưu tiên" },
];

const STATUS_TONE: Record<CoverageStatus, BadgeTone> = {
  matched: "matched",
  adjacent: "adjacent",
  missing: "missing",
};

const STATUS_LABEL: Record<CoverageStatus, string> = {
  matched: "Khớp",
  adjacent: "Liền kề",
  missing: "Thiếu",
};

export function JdRequirementsColumn({
  jdReqs,
  coverage,
  factsById,
  reqsById,
  inspected,
  onInspect,
}: JdRequirementsColumnProps) {
  const [statusFilter, setStatusFilter] = useState<"all" | CoverageStatus>("all");
  const [typeFilter, setTypeFilter] = useState<"all" | ReqType>("all");

  const covByReq = useMemo(() => {
    const map: Record<string, CoverageItem> = {};
    for (const c of coverage) map[c.req_id] = c;
    return map;
  }, [coverage]);

  const counts = useMemo(() => {
    const c = { matched: 0, adjacent: 0, missing: 0 };
    for (const item of coverage) c[item.status] += 1;
    return c;
  }, [coverage]);

  const filteredReqs = useMemo(() => {
    return jdReqs.filter((req) => {
      const cov = covByReq[req.req_id];
      const st = cov?.status ?? "missing";
      if (statusFilter !== "all" && st !== statusFilter) return false;
      if (typeFilter !== "all" && req.type !== typeFilter) return false;
      return true;
    });
  }, [jdReqs, covByReq, statusFilter, typeFilter]);

  const gapQuestions = useMemo(
    () =>
      coverage.filter(
        (c) => (c.status === "missing" || c.status === "adjacent") && c.gap_question
      ),
    [coverage]
  );

  return (
    <div className="grid grid-cols-1 gap-8 lg:grid-cols-12">
      {/* Cột chính 70% */}
      <div className="space-y-6 lg:col-span-8">
        {/* Thanh lọc gọn gàng */}
        <div className="flex flex-wrap items-center justify-between gap-3">
          <div className="flex flex-wrap items-center gap-1.5">
            {(
              [
                { id: "all", label: `Tất cả (${jdReqs.length})` },
                { id: "matched", label: `Khớp (${counts.matched})` },
                { id: "adjacent", label: `Liền kề (${counts.adjacent})` },
                { id: "missing", label: `Thiếu (${counts.missing})` },
              ] as const
            ).map((f) => (
              <button
                key={f.id}
                type="button"
                onClick={() => setStatusFilter(f.id)}
                className={cn(
                  "rounded-md px-3 py-1.5 text-xs font-medium transition-colors",
                  statusFilter === f.id
                    ? "bg-zinc-900 text-white dark:bg-zinc-100 dark:text-zinc-900"
                    : "bg-white text-zinc-600 ring-1 ring-inset ring-zinc-200 hover:bg-zinc-50 dark:bg-zinc-900 dark:text-zinc-400 dark:ring-zinc-800 dark:hover:bg-zinc-800"
                )}
              >
                {f.label}
              </button>
            ))}
          </div>

          <select
            value={typeFilter}
            onChange={(e) => setTypeFilter(e.target.value as "all" | ReqType)}
            aria-label="Lọc theo nhóm yêu cầu"
            className="rounded-md border border-zinc-200 bg-white px-2.5 py-1.5 text-xs font-medium text-zinc-700 focus:border-indigo-500 focus:outline-none dark:border-zinc-800 dark:bg-zinc-900 dark:text-zinc-300"
          >
            <option value="all">Mọi nhóm yêu cầu</option>
            <option value="must_have">Yêu cầu bắt buộc</option>
            <option value="responsibility">Trách nhiệm công việc</option>
            <option value="nice_to_have">Điểm cộng / Ưu tiên</option>
          </select>
        </div>

        {/* Danh sách yêu cầu chia nhóm */}
        {GROUP_LABELS.map(({ type, label }) => {
          const groupItems = filteredReqs.filter((r) => r.type === type);
          if (groupItems.length === 0) return null;
          return (
            <div key={type} className="space-y-3">
              <h3 className="text-xs font-semibold uppercase tracking-wider text-zinc-400 dark:text-zinc-500">
                {label} · {groupItems.length}
              </h3>

              <div className="space-y-3">
                {groupItems.map((req) => {
                  const cov = covByReq[req.req_id];
                  const status: CoverageStatus = cov?.status ?? "missing";

                  return (
                    <article
                      key={req.req_id}
                      className="rounded-lg border border-zinc-200/80 bg-white p-5 transition-colors hover:border-zinc-300 dark:border-zinc-800 dark:bg-zinc-900 dark:hover:border-zinc-700"
                    >
                      <div className="mb-2.5 flex items-start justify-between gap-4">
                        <p className="text-[15.5px] leading-[1.65] text-zinc-900 dark:text-zinc-100">
                          {req.content}
                        </p>
                        {/* Chỉ giữ 1 badge trạng thái duy nhất */}
                        <Badge tone={STATUS_TONE[status]} className="mt-0.5 shrink-0">
                          {STATUS_LABEL[status]}
                        </Badge>
                      </div>

                      {cov?.rationale && (
                        <p className="text-xs leading-relaxed text-zinc-500 dark:text-zinc-400">
                          {cov.rationale}
                        </p>
                      )}

                      {/* Dòng link nguồn gọn gàng ở chân card */}
                      <div className="mt-3.5 flex flex-wrap items-center gap-x-2 gap-y-1 border-t border-zinc-100 pt-2.5 font-mono text-xs text-zinc-400 dark:border-zinc-800/80 dark:text-zinc-500">
                        <span>{req.req_id}</span>
                        {cov && cov.matched_fact_ids.length > 0 && (
                          <>
                            <span>·</span>
                            <span className="font-sans text-[11px]">Bằng chứng CV:</span>
                            {cov.matched_fact_ids.map((fid, idx) => (
                              <button
                                key={fid}
                                type="button"
                                onMouseEnter={() => onInspect({ kind: "fact", id: fid })}
                                onClick={() => onInspect({ kind: "fact", id: fid })}
                                className={cn(
                                  "underline-offset-2 transition-colors hover:text-indigo-600 hover:underline dark:hover:text-indigo-400",
                                  inspected?.kind === "fact" &&
                                    inspected.id === fid &&
                                    "font-semibold text-indigo-600 underline dark:text-indigo-400"
                                )}
                              >
                                {fid}
                                {idx < cov.matched_fact_ids.length - 1 ? "," : ""}
                              </button>
                            ))}
                          </>
                        )}
                      </div>
                    </article>
                  );
                })}
              </div>
            </div>
          );
        })}

        {filteredReqs.length === 0 && (
          <div className="rounded-lg border border-dashed border-zinc-300 bg-white p-8 text-center text-sm text-zinc-500 dark:border-zinc-800 dark:bg-zinc-900">
            Không có yêu cầu nào khớp bộ lọc hiện tại.
          </div>
        )}
      </div>

      {/* Sidebar phải 30%: Đối chiếu nguồn + Câu hỏi Skill Gap */}
      <aside className="space-y-5 lg:col-span-4">
        <div className="sticky top-28 space-y-5">
          <EvidenceInspectorCard
            inspected={inspected}
            factsById={factsById}
            reqsById={reqsById}
            onClear={() => onInspect(null)}
          />

          {gapQuestions.length > 0 && (
            <div className="rounded-lg border border-zinc-200/80 bg-white p-5 dark:border-zinc-800 dark:bg-zinc-900">
              <div className="mb-2 flex items-center gap-2">
                <HelpCircle
                  className="h-4 w-4 text-rose-500 dark:text-rose-400"
                  strokeWidth={1.6}
                />
                <h3 className="text-xs font-semibold text-zinc-900 dark:text-zinc-100">
                  Câu hỏi Skill Gap ({gapQuestions.length})
                </h3>
              </div>
              <p className="mb-3.5 text-xs leading-relaxed text-zinc-500 dark:text-zinc-400">
                Các yêu cầu «Thiếu» bị chặn đưa vào CV/Thư. Bạn có thể tự cân nhắc bổ
                sung nếu có kinh nghiệm thực tế:
              </p>
              <div className="max-h-80 space-y-2.5 overflow-y-auto pr-1">
                {gapQuestions.map((g) => (
                  <div
                    key={g.req_id}
                    className="rounded-md bg-slate-50 p-3 text-xs leading-relaxed text-zinc-700 dark:bg-zinc-950 dark:text-zinc-300"
                  >
                    <button
                      type="button"
                      onClick={() => onInspect({ kind: "req", id: g.req_id })}
                      className="mr-1.5 font-mono font-medium text-rose-600 hover:underline dark:text-rose-400"
                    >
                      {g.req_id}
                    </button>
                    {g.gap_question}
                  </div>
                ))}
              </div>
            </div>
          )}
        </div>
      </aside>
    </div>
  );
}
