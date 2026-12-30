import {
  AlertTriangle,
  Check,
  CheckCheck,
  ShieldAlert,
  ShieldCheck,
  X,
  XCircle,
} from "lucide-react";
import {
  EvidenceInspectorCard,
  type InspectedSource,
} from "@/components/layout/EvidenceSidebar";
import { Badge } from "@/components/ui/Badge";
import { Button } from "@/components/ui/Button";
import { cn } from "@/lib/utils";
import type {
  CvFact,
  DiffItem,
  JdReq,
  UserDecision,
  VerificationIssue,
  VerificationReport,
} from "@/types/api";

interface CvDiffColumnProps {
  diffs: DiffItem[];
  factsById: Record<string, CvFact>;
  reqsById: Record<string, JdReq>;
  report: VerificationReport | null;
  issuesByTarget: Record<string, VerificationIssue[]>;
  focusedDiffIndex: number;
  onFocusDiff: (index: number) => void;
  inspected: InspectedSource;
  onInspect: (src: InspectedSource) => void;
  onDecideDiff: (diffId: string, decision: UserDecision) => void;
  onDecideAllDiffs: (decision: UserDecision) => void;
  onJumpToTarget: (targetId: string) => void;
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

export function CvDiffColumn({
  diffs,
  factsById,
  reqsById,
  report,
  issuesByTarget,
  focusedDiffIndex,
  onFocusDiff,
  inspected,
  onInspect,
  onDecideDiff,
  onDecideAllDiffs,
  onJumpToTarget,
}: CvDiffColumnProps) {
  const acceptedCount = diffs.filter((d) => d.user_decision === "accepted").length;
  const rejectedCount = diffs.filter((d) => d.user_decision === "rejected").length;
  const diffIssues = (report?.issues ?? []).filter((i) => i.target_type === "cv_diff");

  return (
    <div className="relative pb-16">
      <div className="grid grid-cols-1 gap-8 lg:grid-cols-12">
        {/* Cột chính 70%: Danh sách đề xuất sửa CV */}
        <div className="space-y-5 lg:col-span-8">
          {/* Thanh hành động nhanh gọn */}
          <div className="flex flex-wrap items-center justify-between gap-3">
            <p className="text-sm text-zinc-500 dark:text-zinc-400">
              Đã duyệt{" "}
              <span className="font-semibold text-zinc-900 dark:text-zinc-100">
                {acceptedCount}/{diffs.length}
              </span>{" "}
              đề xuất
              {rejectedCount > 0 ? ` · ${rejectedCount} đã từ chối` : ""}
            </p>

            {diffs.length > 0 && (
              <div className="flex items-center gap-2">
                <Button
                  variant="secondary"
                  size="sm"
                  onClick={() => onDecideAllDiffs("accepted")}
                >
                  <CheckCheck className="h-3.5 w-3.5 text-emerald-600" />
                  Chấp nhận tất cả
                </Button>
                <Button
                  variant="ghost"
                  size="sm"
                  onClick={() => onDecideAllDiffs("rejected")}
                >
                  <XCircle className="h-3.5 w-3.5 text-zinc-400" />
                  Từ chối hết
                </Button>
              </div>
            )}
          </div>

          {diffs.length === 0 ? (
            <div className="rounded-xl border border-dashed border-zinc-200 bg-white p-10 text-center text-sm text-zinc-500 dark:border-zinc-800 dark:bg-zinc-900">
              Không có bullet CV nào cần chỉnh sửa cho JD này.
            </div>
          ) : (
            <div className="space-y-4">
              {diffs.map((diff, idx) => {
                const issues = issuesByTarget[diff.diff_id] ?? [];
                const hasError = issues.some((i) => i.severity === "error");
                const isFocused = idx === focusedDiffIndex;

                return (
                  <article
                    key={diff.diff_id}
                    id={`target-${diff.diff_id}`}
                    onClick={() => onFocusDiff(idx)}
                    className={cn(
                      "rounded-xl border bg-white p-5 transition-colors dark:bg-zinc-900",
                      hasError
                        ? "border-rose-300 dark:border-rose-800/80"
                        : isFocused
                          ? "border-zinc-400 dark:border-zinc-600"
                          : "border-zinc-200/80 hover:border-zinc-300 dark:border-zinc-800 dark:hover:border-zinc-700",
                      diff.user_decision === "rejected" && "opacity-60"
                    )}
                  >
                    {/* Header thẻ */}
                    <div className="mb-4 flex flex-wrap items-center justify-between gap-3">
                      <div className="flex items-center gap-2.5">
                        <Badge
                          tone={
                            hasError
                              ? "missing"
                              : diff.coverage_basis === "matched"
                                ? "matched"
                                : "adjacent"
                          }
                        >
                          {hasError
                            ? "Cảnh báo"
                            : diff.coverage_basis === "matched"
                              ? "Khớp"
                              : "Liền kề"}
                        </Badge>
                        <span className="text-xs text-zinc-400 dark:text-zinc-500">
                          {SECTION_VI[diff.section] ?? diff.section}
                        </span>
                        {diff.user_decision === "accepted" && (
                          <span className="inline-flex items-center gap-1 text-xs font-medium text-emerald-700 dark:text-emerald-400">
                            <Check className="h-3.5 w-3.5" strokeWidth={1.75} />
                            Đã chấp nhận
                          </span>
                        )}
                        {diff.user_decision === "rejected" && (
                          <span className="inline-flex items-center gap-1 text-xs font-medium text-rose-600 dark:text-rose-400">
                            <X className="h-3.5 w-3.5" strokeWidth={1.75} />
                            Đã từ chối
                          </span>
                        )}
                      </div>

                      <div className="flex items-center gap-1.5">
                        <Button
                          variant={diff.user_decision === "accepted" ? "success" : "primary"}
                          size="sm"
                          onClick={(e) => {
                            e.stopPropagation();
                            onDecideDiff(diff.diff_id, "accepted");
                          }}
                        >
                          <Check className="h-3.5 w-3.5" strokeWidth={1.75} />
                          Chấp nhận
                        </Button>
                        <Button
                          variant={diff.user_decision === "rejected" ? "danger" : "ghost"}
                          size="sm"
                          onClick={(e) => {
                            e.stopPropagation();
                            onDecideDiff(diff.diff_id, "rejected");
                          }}
                        >
                          <X className="h-3.5 w-3.5" strokeWidth={1.75} />
                          Từ chối
                        </Button>
                      </div>
                    </div>

                    {/* Nội dung Diff thoáng & dễ đọc */}
                    <div className="space-y-2.5">
                      <p className="px-1 text-sm leading-relaxed text-zinc-400 line-through decoration-zinc-300 dark:text-zinc-500 dark:decoration-zinc-700">
                        {diff.original_text}
                      </p>

                      <div className="rounded-lg border border-emerald-200/60 bg-emerald-50/45 px-4 py-3 text-[15px] leading-relaxed text-zinc-900 dark:border-emerald-900/50 dark:bg-emerald-950/20 dark:text-zinc-100">
                        {diff.tailored_text}
                      </div>
                    </div>

                    {/* Cảnh báo từ Bộ kiểm chứng (nếu có) */}
                    {issues.length > 0 && (
                      <div className="mt-4 space-y-2">
                        {issues.map((iss, i) => (
                          <div
                            key={`${iss.category}-${i}`}
                            className="flex items-start gap-2 rounded-lg border border-rose-200/70 bg-rose-50 px-3.5 py-2.5 text-xs leading-relaxed text-rose-800 dark:border-rose-900/60 dark:bg-rose-950/40 dark:text-rose-200"
                          >
                            <AlertTriangle className="mt-0.5 h-4 w-4 shrink-0" strokeWidth={1.75} />
                            <span>{iss.message}</span>
                          </div>
                        ))}
                      </div>
                    )}

                    {/* Footer gọn: Lý do + dòng link nguồn màu xám nhạt */}
                    <div className="mt-4 flex flex-wrap items-center justify-between gap-2 border-t border-zinc-100 pt-3 text-xs text-zinc-400 dark:border-zinc-800/80 dark:text-zinc-500">
                      <span className="max-w-lg leading-relaxed text-zinc-500 dark:text-zinc-400">
                        {diff.change_reason}
                      </span>

                      <div className="flex flex-wrap items-center gap-1.5 font-mono text-xs">
                        <span className="font-sans text-zinc-400">Nguồn:</span>
                        {diff.source_fact_ids.map((fid) => (
                          <button
                            key={fid}
                            type="button"
                            onMouseEnter={() => onInspect({ kind: "fact", id: fid })}
                            onClick={(e) => {
                              e.stopPropagation();
                              onInspect({ kind: "fact", id: fid });
                            }}
                            className={cn(
                              "underline-offset-2 transition-colors hover:text-zinc-900 hover:underline dark:hover:text-zinc-100",
                              inspected?.kind === "fact" &&
                                inspected.id === fid &&
                                "font-semibold text-zinc-900 underline dark:text-zinc-100"
                            )}
                          >
                            {fid}
                          </button>
                        ))}
                        {diff.req_ids.map((rid) => (
                          <button
                            key={rid}
                            type="button"
                            onMouseEnter={() => onInspect({ kind: "req", id: rid })}
                            onClick={(e) => {
                              e.stopPropagation();
                              onInspect({ kind: "req", id: rid });
                            }}
                            className={cn(
                              "underline-offset-2 transition-colors hover:text-zinc-900 hover:underline dark:hover:text-zinc-100",
                              inspected?.kind === "req" &&
                                inspected.id === rid &&
                                "font-semibold text-zinc-900 underline dark:text-zinc-100"
                            )}
                          >
                            {rid}
                          </button>
                        ))}
                      </div>
                    </div>
                  </article>
                );
              })}
            </div>
          )}
        </div>

        {/* Sidebar phải 30%: Đối chiếu nguồn + Trạng thái kiểm chứng CV */}
        <aside className="space-y-5 lg:col-span-4">
          <div className="sticky top-28 space-y-5">
            <EvidenceInspectorCard
              inspected={inspected}
              factsById={factsById}
              reqsById={reqsById}
              onClear={() => onInspect(null)}
            />

            {report && (
              <div className="rounded-xl border border-zinc-200/80 bg-white p-5 dark:border-zinc-800 dark:bg-zinc-900">
                <div className="flex items-center gap-2">
                  {diffIssues.length === 0 ? (
                    <ShieldCheck className="h-4 w-4 text-emerald-600 dark:text-emerald-400" strokeWidth={1.75} />
                  ) : (
                    <ShieldAlert className="h-4 w-4 text-rose-600 dark:text-rose-400" strokeWidth={1.75} />
                  )}
                  <h3 className="text-xs font-semibold tracking-tight text-zinc-900 dark:text-zinc-100">
                    {diffIssues.length === 0
                      ? "Kiểm chứng CV: 0 lỗi"
                      : `Kiểm chứng CV: ${diffIssues.length} cảnh báo`}
                  </h3>
                </div>
                <p className="mt-1.5 text-xs leading-relaxed text-zinc-500 dark:text-zinc-400">
                  Tỷ lệ trích dẫn hợp lệ:{" "}
                  <span className="font-mono font-medium text-zinc-800 dark:text-zinc-200">
                    {Math.round(report.citation_validity_rate * 100)}%
                  </span>
                </p>

                {diffIssues.length > 0 && (
                  <div className="mt-3 flex flex-wrap gap-1.5">
                    {diffIssues.map((iss, i) => (
                      <button
                        key={`${iss.target_id}-${i}`}
                        type="button"
                        onClick={() => onJumpToTarget(iss.target_id)}
                        className="rounded-md border border-rose-200/70 bg-rose-50 px-2 py-1 font-mono text-[11px] text-rose-700 hover:bg-rose-100 dark:border-rose-800/60 dark:bg-rose-950/50 dark:text-rose-300"
                      >
                        {iss.target_id} · {iss.flagged_span}
                      </button>
                    ))}
                  </div>
                )}
              </div>
            )}
          </div>
        </aside>
      </div>

      {/* Thanh phím tắt nổi gọn ở góc dưới màn hình */}
      {diffs.length > 0 && (
        <div className="fixed bottom-5 left-1/2 z-20 hidden -translate-x-1/2 items-center gap-4 rounded-xl border border-zinc-200/80 bg-white/90 px-4 py-2 text-xs text-zinc-500 shadow-xs backdrop-blur-sm sm:flex dark:border-zinc-800 dark:bg-zinc-900/90 dark:text-zinc-400">
          <span className="inline-flex items-center gap-1.5">
            <kbd className="rounded border border-zinc-200 bg-slate-50 px-1.5 py-0.5 font-mono text-[10px] text-zinc-700 dark:border-zinc-700 dark:bg-zinc-800 dark:text-zinc-300">
              J
            </kbd>
            <kbd className="rounded border border-zinc-200 bg-slate-50 px-1.5 py-0.5 font-mono text-[10px] text-zinc-700 dark:border-zinc-700 dark:bg-zinc-800 dark:text-zinc-300">
              K
            </kbd>
            <span>Chuyển mục</span>
          </span>
          <span className="text-zinc-200 dark:text-zinc-700">|</span>
          <span className="inline-flex items-center gap-1.5">
            <kbd className="rounded border border-zinc-200 bg-slate-50 px-1.5 py-0.5 font-mono text-[10px] text-zinc-700 dark:border-zinc-700 dark:bg-zinc-800 dark:text-zinc-300">
              A
            </kbd>
            <span>Chấp nhận</span>
          </span>
          <span className="text-zinc-200 dark:text-zinc-700">|</span>
          <span className="inline-flex items-center gap-1.5">
            <kbd className="rounded border border-zinc-200 bg-slate-50 px-1.5 py-0.5 font-mono text-[10px] text-zinc-700 dark:border-zinc-700 dark:bg-zinc-800 dark:text-zinc-300">
              R
            </kbd>
            <span>Từ chối</span>
          </span>
        </div>
      )}
    </div>
  );
}
