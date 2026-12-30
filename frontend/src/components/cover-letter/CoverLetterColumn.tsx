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
  CoverLetterBlock,
  CvFact,
  JdReq,
  UserDecision,
  VerificationIssue,
  VerificationReport,
} from "@/types/api";

interface CoverLetterColumnProps {
  blocks: CoverLetterBlock[];
  report: VerificationReport | null;
  factsById: Record<string, CvFact>;
  reqsById: Record<string, JdReq>;
  issuesByTarget: Record<string, VerificationIssue[]>;
  inspected: InspectedSource;
  onInspect: (src: InspectedSource) => void;
  onDecideBlock: (blockId: string, decision: UserDecision) => void;
  onDecideAllBlocks: (decision: UserDecision) => void;
  onJumpToTarget: (targetId: string) => void;
}

const BLOCK_LABELS: Record<CoverLetterBlock["block_type"], string> = {
  opening: "Mở đầu",
  body_match: "Khớp trực tiếp",
  body_adjacent: "Kinh nghiệm liền kề",
  closing: "Kết thư",
};

export function CoverLetterColumn({
  blocks,
  report,
  factsById,
  reqsById,
  issuesByTarget,
  inspected,
  onInspect,
  onDecideBlock,
  onDecideAllBlocks,
  onJumpToTarget,
}: CoverLetterColumnProps) {
  const acceptedCount = blocks.filter((b) => b.user_decision === "accepted").length;
  const citationPct = report ? Math.round(report.citation_validity_rate * 100) : 100;

  return (
    <div className="grid grid-cols-1 gap-8 lg:grid-cols-12">
      {/* Cột chính 70%: Nội dung các đoạn Cover Letter */}
      <div className="space-y-5 lg:col-span-8">
        <div className="flex flex-wrap items-center justify-between gap-3">
          <p className="text-sm text-zinc-500 dark:text-zinc-400">
            Đã duyệt{" "}
            <span className="font-semibold text-zinc-900 dark:text-zinc-100">
              {acceptedCount}/{blocks.length}
            </span>{" "}
            đoạn thư giới thiệu
          </p>

          {blocks.length > 0 && (
            <div className="flex items-center gap-2">
              <Button
                variant="secondary"
                size="sm"
                onClick={() => onDecideAllBlocks("accepted")}
              >
                <CheckCheck className="h-3.5 w-3.5 text-emerald-600" />
                Chấp nhận tất cả
              </Button>
              <Button
                variant="ghost"
                size="sm"
                onClick={() => onDecideAllBlocks("rejected")}
              >
                <XCircle className="h-3.5 w-3.5 text-zinc-400" />
                Từ chối hết
              </Button>
            </div>
          )}
        </div>

        {blocks.map((block) => {
          const issues = issuesByTarget[block.block_id] ?? [];
          const hasError = issues.some((i) => i.severity === "error");

          return (
            <article
              key={block.block_id}
              id={`target-${block.block_id}`}
              className={cn(
                "rounded-lg border bg-white p-6 transition-colors dark:bg-zinc-900",
                hasError
                  ? "border-rose-300 dark:border-rose-800/80"
                  : "border-zinc-200/85 hover:border-zinc-300 dark:border-zinc-800 dark:hover:border-zinc-700",
                block.user_decision === "rejected" && "opacity-60"
              )}
            >
              {/* Header thẻ: 1 badge loại đoạn + trạng thái đã duyệt (ẩn khi pending) + nút hành động */}
              <div className="mb-4 flex flex-wrap items-center justify-between gap-3">
                <div className="flex items-center gap-2.5">
                  <Badge
                    tone={
                      hasError
                        ? "missing"
                        : block.block_type === "body_match"
                          ? "matched"
                          : block.block_type === "body_adjacent"
                            ? "adjacent"
                            : "neutral"
                    }
                  >
                    {hasError ? "Cảnh báo" : BLOCK_LABELS[block.block_type]}
                  </Badge>

                  {block.user_decision === "accepted" && (
                    <span className="inline-flex items-center gap-1 text-xs font-medium text-emerald-700 dark:text-emerald-400">
                      <Check className="h-3.5 w-3.5" />
                      Đã chấp nhận
                    </span>
                  )}
                  {block.user_decision === "rejected" && (
                    <span className="inline-flex items-center gap-1 text-xs font-medium text-rose-600 dark:text-rose-400">
                      <X className="h-3.5 w-3.5" />
                      Đã từ chối
                    </span>
                  )}
                </div>

                <div className="flex items-center gap-1.5">
                  <Button
                    variant={block.user_decision === "accepted" ? "success" : "primary"}
                    size="sm"
                    onClick={() => onDecideBlock(block.block_id, "accepted")}
                  >
                    <Check className="h-3.5 w-3.5" />
                    Chấp nhận
                  </Button>
                  <Button
                    variant={block.user_decision === "rejected" ? "danger" : "ghost"}
                    size="sm"
                    onClick={() => onDecideBlock(block.block_id, "rejected")}
                  >
                    <X className="h-3.5 w-3.5" />
                    Từ chối
                  </Button>
                </div>
              </div>

              <p className="whitespace-pre-line text-[15.5px] leading-[1.7] text-zinc-800 dark:text-zinc-200">
                {block.text}
              </p>

              {issues.length > 0 && (
                <div className="mt-4 space-y-2">
                  {issues.map((iss, i) => (
                    <div
                      key={`${iss.category}-${i}`}
                      className="flex items-start gap-2 rounded-md bg-rose-50 px-3.5 py-2.5 text-xs leading-relaxed text-rose-800 dark:bg-rose-950/40 dark:text-rose-200"
                    >
                      <AlertTriangle className="mt-0.5 h-3.5 w-3.5 shrink-0" />
                      <span>{iss.message}</span>
                    </div>
                  ))}
                </div>
              )}

              {/* Footer link nguồn nhỏ gọn */}
              {(block.source_fact_ids.length > 0 || block.req_ids.length > 0) && (
                <div className="mt-4 flex flex-wrap items-center gap-1.5 border-t border-zinc-100 pt-3 font-mono text-[11.5px] text-zinc-400 dark:border-zinc-800/80 dark:text-zinc-500">
                  <span className="font-sans">Nguồn:</span>
                  {block.source_fact_ids.map((fid) => (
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
                    </button>
                  ))}
                  {block.req_ids.map((rid) => (
                    <button
                      key={rid}
                      type="button"
                      onMouseEnter={() => onInspect({ kind: "req", id: rid })}
                      onClick={() => onInspect({ kind: "req", id: rid })}
                      className={cn(
                        "underline-offset-2 transition-colors hover:text-indigo-600 hover:underline dark:hover:text-indigo-400",
                        inspected?.kind === "req" &&
                          inspected.id === rid &&
                          "font-semibold text-indigo-600 underline dark:text-indigo-400"
                      )}
                    >
                      {rid}
                    </button>
                  ))}
                </div>
              )}
            </article>
          );
        })}
      </div>

      {/* Sidebar phải 30%: Báo cáo Bộ kiểm chứng + Đối chiếu nguồn */}
      <aside className="space-y-5 lg:col-span-4">
        <div className="sticky top-28 space-y-5">
          {report && (
            <div
              className={cn(
                "rounded-lg border p-5",
                report.passed
                  ? "border-emerald-200/80 bg-emerald-50/50 dark:border-emerald-900/60 dark:bg-emerald-950/25"
                  : "border-rose-200/90 bg-rose-50/60 dark:border-rose-900/60 dark:bg-rose-950/30"
              )}
            >
              <div className="flex items-center justify-between gap-2">
                <div className="flex items-center gap-2">
                  {report.passed ? (
                    <ShieldCheck className="h-4 w-4 text-emerald-600 dark:text-emerald-400" />
                  ) : (
                    <ShieldAlert className="h-4 w-4 text-rose-600 dark:text-rose-400" />
                  )}
                  <h3
                    className={cn(
                      "text-xs font-semibold",
                      report.passed
                        ? "text-emerald-900 dark:text-emerald-200"
                        : "text-rose-900 dark:text-rose-200"
                    )}
                  >
                    {report.passed
                      ? "Đã xác thực · 0 lỗi"
                      : `Phát hiện ${report.error_count} lỗi kiểm chứng`}
                  </h3>
                </div>
                <span className="font-mono text-xs text-zinc-600 dark:text-zinc-400">
                  {citationPct}%
                </span>
              </div>

              <p className="mt-2 text-xs leading-relaxed text-zinc-600 dark:text-zinc-400">
                Đã kiểm tra ngược {report.total_items_checked} mục (số liệu, mốc năm, công
                nghệ và trích dẫn nguồn CV).
              </p>

              {report.issues.length > 0 && (
                <div className="mt-3 flex flex-wrap gap-1.5">
                  {report.issues.map((iss, idx) => (
                    <button
                      key={`${iss.target_id}-${idx}`}
                      type="button"
                      onClick={() => onJumpToTarget(iss.target_id)}
                      className="rounded-md border border-rose-200 bg-white px-2 py-1 font-mono text-[11px] text-rose-700 hover:bg-rose-50 dark:border-rose-800 dark:bg-zinc-900 dark:text-rose-300"
                      title={iss.message}
                    >
                      {iss.target_id} · {iss.flagged_span}
                    </button>
                  ))}
                </div>
              )}
            </div>
          )}

          <EvidenceInspectorCard
            inspected={inspected}
            factsById={factsById}
            reqsById={reqsById}
            onClear={() => onInspect(null)}
          />
        </div>
      </aside>
    </div>
  );
}
