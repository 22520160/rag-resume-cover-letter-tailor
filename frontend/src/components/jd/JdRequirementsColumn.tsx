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
        {/* Thanh lọc dạng segmented control */}
        <div className="flex flex-wrap items-center justify-between gap-3">
          <div className="inline-flex flex-wrap items-center rounded-lg bg-zinc-100 p-1 dark:bg-zinc-800/90">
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
                  "rounded-md px-3 py-1 text-xs font-medium transition-colors",
                  statusFilter === f.id
                    ? "bg-white text-zinc-900 shadow-xs dark:bg-zinc-900 dark:text-zinc-100"
                    : "text-zinc-500 hover:text-zinc-900 dark:text-zinc-400 dark:hover:text-zinc-200"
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
            className="h-8 rounded-lg border border-zinc-200 bg-white px-3 text-xs font-medium text-zinc-700 focus:border-zinc-400 focus:outline-none dark:border-zinc-800 dark:bg-zinc-900 dark:text-zinc-300"
          >
            <option value="all">Mọi nhóm yêu cầu</option>
            <option value="must_have">Yêu cầu bắt buộc</option>
            <option value="responsibility">Trách nhiệm công việc</option>
            <option value="nice_to_have">Điểm cộng / Ưu tiên</option>
          </select>
        </div>

        {/* Danh sách yêu cầu chia nhóm (phẳng, phân tách bằng đường kẻ mảnh) */}
        {GROUP_LABELS.map(({ type, label }) => {
          const groupItems = filteredReqs.filter((r) => r.type === type);
          if (groupItems.length === 0) return null;
          return (
            <section
              key={type}
              className="overflow-hidden rounded-xl border border-zinc-200/80 bg-white dark:border-zinc-800 dark:bg-zinc-900"
            >
              <div className="flex items-center justify-between border-b border-zinc-100 px-5 py-3 dark:border-zinc-800">
                <h3 className="text-xs font-semibold tracking-tight text-zinc-900 dark:text-zinc-100">
                  {label}
                </h3>
                <span className="font-mono text-xs text-zinc-400">
                  {groupItems.length}
                </span>
              </div>

              <div className="divide-y divide-zinc-100 dark:divide-zinc-800/80">
                {groupItems.map((req) => {
                  const cov = covByReq[req.req_id];
                  const status: CoverageStatus = cov?.status ?? "missing";

                  return (
                    <article
                      key={req.req_id}
                      className="p-5 transition-colors hover:bg-zinc-50/60 dark:hover:bg-zinc-800/30"
                    >
                      <div className="mb-2 flex items-start justify-between gap-4">
                        <p className="text-[15px] font-medium leading-relaxed tracking-tight text-zinc-900 dark:text-zinc-100">
                          {req.content}
                        </p>
                        <Badge tone={STATUS_TONE[status]} className="mt-0.5 shrink-0">
                          {STATUS_LABEL[status]}
                        </Badge>
                      </div>

                      {cov?.rationale && (
                        <p className="text-sm leading-relaxed text-zinc-500 dark:text-zinc-400">
                          {cov.rationale}
                        </p>
                      )}

                      {/* Dòng link nguồn gọn gàng */}
                      <div className="mt-3 flex flex-wrap items-center gap-x-2 gap-y-1 font-mono text-xs text-zinc-400 dark:text-zinc-500">
                        <span>{req.req_id}</span>
                        {cov && cov.matched_fact_ids.length > 0 && (
                          <>
                            <span>·</span>
                            <span className="font-sans text-xs text-zinc-400">
                              Bằng chứng CV:
                            </span>
                            {cov.matched_fact_ids.map((fid, idx) => (
                              <button
                                key={fid}
                                type="button"
                                onMouseEnter={() => onInspect({ kind: "fact", id: fid })}
                                onClick={() => onInspect({ kind: "fact", id: fid })}
                                className={cn(
                                  "underline-offset-2 transition-colors hover:text-zinc-900 hover:underline dark:hover:text-zinc-100",
                                  inspected?.kind === "fact" &&
                                    inspected.id === fid &&
                                    "font-semibold text-zinc-900 underline dark:text-zinc-100"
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
            </section>
          );
        })}

        {filteredReqs.length === 0 && (
          <div className="rounded-xl border border-dashed border-zinc-200 bg-white p-8 text-center text-sm text-zinc-500 dark:border-zinc-800 dark:bg-zinc-900">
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
            <div className="overflow-hidden rounded-xl border border-zinc-200/80 bg-white dark:border-zinc-800 dark:bg-zinc-900">
              <div className="border-b border-zinc-100 px-5 py-3.5 dark:border-zinc-800">
                <div className="flex items-center gap-2">
                  <HelpCircle
                    className="h-4 w-4 text-rose-500 dark:text-rose-400"
                    strokeWidth={1.75}
                  />
                  <h3 className="text-xs font-semibold tracking-tight text-zinc-900 dark:text-zinc-100">
                    Câu hỏi Skill Gap ({gapQuestions.length})
                  </h3>
                </div>
                <p className="mt-1 text-xs leading-relaxed text-zinc-500 dark:text-zinc-400">
                  Các yêu cầu «Thiếu» bị chặn đưa vào CV/Thư. Bạn có thể tự cân nhắc bổ
                  sung nếu có kinh nghiệm thực tế.
                </p>
              </div>
              <div className="max-h-80 divide-y divide-zinc-100 overflow-y-auto dark:divide-zinc-800/80">
                {gapQuestions.map((g) => (
                  <div
                    key={g.req_id}
                    className="px-5 py-3 text-xs leading-relaxed text-zinc-600 dark:text-zinc-300"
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
