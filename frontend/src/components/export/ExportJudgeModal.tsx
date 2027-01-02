import { useCallback, useEffect, useMemo, useState } from "react";
import {
  AlertTriangle,
  ArrowLeft,
  ArrowRight,
  CheckCircle2,
  Clock,
  Download,
  Eye,
  EyeOff,
  FileText,
  Languages,
  Mail,
  Pencil,
  Plus,
  RefreshCw,
  RotateCcw,
  Save,
  ShieldAlert,
  ShieldCheck,
  Sparkles,
  Trash2,
  Wand2,
  X,
} from "lucide-react";
import { Badge } from "@/components/ui/Badge";
import { Button } from "@/components/ui/Button";
import {
  exportDocument,
  fetchAssembledDocuments,
  refineFromJudge,
  revertDocumentSnapshot,
  runLlmJudge,
  runLlmJudgeBoth,
  saveManualDocument,
  setOutputLanguage,
  updateDecisions,
  updateJudgeIssueStatuses,
} from "@/lib/api";
import { cn } from "@/lib/utils";
import type {
  AssembledCoverLetter,
  AssembledCv,
  AssembledDocumentsResponse,
  JudgeIssue,
  JudgeIssueStatus,
  JudgeReportsStore,
  OutputLanguage,
  PreviousSnapshotsStore,
  SessionState,
  TranslationsCacheStore,
  UserDecision,
} from "@/types/api";

type DocTarget = "cv" | "cover_letter";

interface ExportJudgeModalProps {
  open: boolean;
  session: SessionState;
  judgeReports: JudgeReportsStore;
  blockingErrorCount: number;
  onClose: () => void;
  onGoToReviewTab: (tab: "diff" | "cover") => void;
  onUpdateJudgeReports: (updater: (prev: JudgeReportsStore) => JudgeReportsStore) => void;
  onSessionUpdated: (updated: SessionState) => void;
}

function triggerDownload(blob: Blob, filename: string) {
  const url = URL.createObjectURL(blob);
  const a = document.createElement("a");
  a.href = url;
  a.download = filename;
  document.body.appendChild(a);
  a.click();
  a.remove();
  URL.revokeObjectURL(url);
}

function formatJudgedAt(iso: string): string {
  if (!iso) return "";
  try {
    return new Date(iso).toLocaleString("vi-VN", {
      hour: "2-digit",
      minute: "2-digit",
      day: "2-digit",
      month: "2-digit",
    });
  } catch {
    return "";
  }
}

function ScoreBar({
  label,
  sublabel,
  score,
  highlight = false,
}: {
  label: string;
  sublabel?: string;
  score: number;
  highlight?: boolean;
}) {
  const pct = Math.min(100, Math.max(0, (score / 10) * 100));
  const toneColor =
    score >= 8
      ? "bg-emerald-500"
      : score >= 6.5
        ? "bg-amber-500"
        : "bg-rose-500";

  return (
    <div className="space-y-1.5">
      <div className="flex items-baseline justify-between gap-2">
        <div className="flex items-center gap-1.5">
          <span
            className={cn(
              "text-xs font-medium",
              highlight
                ? "text-zinc-900 dark:text-zinc-100"
                : "text-zinc-700 dark:text-zinc-300"
            )}
          >
            {label}
          </span>
          {sublabel && (
            <span className="rounded-md border border-zinc-200/70 bg-zinc-100 px-1.5 py-0.5 text-[10px] font-medium text-zinc-600 dark:border-zinc-700 dark:bg-zinc-800 dark:text-zinc-300">
              {sublabel}
            </span>
          )}
        </div>
        <span className="font-mono text-xs font-semibold text-zinc-800 dark:text-zinc-200">
          {score.toFixed(1)}/10
        </span>
      </div>
      <div className="h-1.5 w-full overflow-hidden rounded-full bg-zinc-100 dark:bg-zinc-800">
        <div
          className={cn("h-full rounded-full transition-all duration-300", toneColor)}
          style={{ width: `${pct}%` }}
        />
      </div>
    </div>
  );
}

export function ExportJudgeModal({
  open,
  session,
  judgeReports,
  blockingErrorCount,
  onClose,
  onGoToReviewTab,
  onUpdateJudgeReports,
  onSessionUpdated,
}: ExportJudgeModalProps) {
  const sessionId = session.session_id;

  const [activeDoc, setActiveDoc] = useState<DocTarget>("cv");
  const [rightMode, setRightMode] = useState<"preview" | "edit">("preview");
  const [compact, setCompact] = useState(false);
  const [preserveStyle, setPreserveStyle] = useState(true);
  const [outputLang, setOutputLang] = useState<OutputLanguage>(
    session.output_language ?? "auto"
  );
  const [translationsCache, setTranslationsCache] = useState<TranslationsCacheStore>(() => ({
    vi: session.translations?.vi ?? null,
    en: session.translations?.en ?? null,
  }));
  const [translating, setTranslating] = useState(false);

  const [assembled, setAssembled] = useState<AssembledDocumentsResponse | null>(null);
  const [loadingPreview, setLoadingPreview] = useState(false);

  const [draftCv, setDraftCv] = useState<AssembledCv | null>(null);
  const [draftCl, setDraftCl] = useState<AssembledCoverLetter | null>(null);
  const [savingManual, setSavingManual] = useState(false);
  const [savedToast, setSavedToast] = useState<string | null>(null);

  const [prevScores, setPrevScores] = useState<Record<DocTarget, number | null>>({
    cv: null,
    cover_letter: null,
  });
  const [previousSnapshots, setPreviousSnapshots] = useState<PreviousSnapshotsStore>(() => ({
    cv: session.previous_snapshots?.cv ?? null,
    cover_letter: session.previous_snapshots?.cover_letter ?? null,
  }));
  const [reverting, setReverting] = useState(false);

  const [loadingJudgeDoc, setLoadingJudgeDoc] = useState<DocTarget | "both" | null>(null);
  const [refiningTarget, setRefiningTarget] = useState<string | null>(null);
  const [acceptingAll, setAcceptingAll] = useState<DocTarget | null>(null);
  const [downloading, setDownloading] = useState<string | null>(null);
  const [error, setError] = useState<string | null>(null);

  useEffect(() => {
    setPreviousSnapshots({
      cv: session.previous_snapshots?.cv ?? null,
      cover_letter: session.previous_snapshots?.cover_letter ?? null,
    });
    setOutputLang(session.output_language ?? "auto");
    setTranslationsCache({
      vi: session.translations?.vi ?? null,
      en: session.translations?.en ?? null,
    });
  }, [
    session.session_id,
    session.previous_snapshots,
    session.output_language,
    session.translations,
  ]);

  const loadPreview = useCallback(
    async (isCompact: boolean, keepStyle: boolean) => {
      setLoadingPreview(true);
      setError(null);
      try {
        const data = await fetchAssembledDocuments(sessionId, isCompact, keepStyle);
        setAssembled(data);
        setDraftCv(structuredClone(data.cv));
        setDraftCl(structuredClone(data.cover_letter));
        if (data.previous_snapshots) {
          setPreviousSnapshots(data.previous_snapshots);
        }
        if (data.output_language) {
          setOutputLang(data.output_language);
        }
        if (data.translations) {
          setTranslationsCache(data.translations);
        }
      } catch (err) {
        setError(err instanceof Error ? err.message : String(err));
      } finally {
        setLoadingPreview(false);
      }
    },
    [sessionId]
  );

  // Chỉ tải bản Preview mới nhất khi mở modal — KHÔNG tự gọi lại /api/judge!
  useEffect(() => {
    if (!open) return;
    loadPreview(compact, preserveStyle);
  }, [open, compact, preserveStyle, loadPreview]);

  useEffect(() => {
    if (!open) return;
    const onKey = (e: KeyboardEvent) => {
      if (e.key === "Escape") onClose();
    };
    document.addEventListener("keydown", onKey);
    return () => document.removeEventListener("keydown", onKey);
  }, [open, onClose]);

  const activeReport = judgeReports[activeDoc];
  const activeIssues = activeReport?.issues ?? [];
  const isActiveStale = Boolean(activeReport?.stale);
  const activeSnapshot = previousSnapshots[activeDoc];
  const snapshotScore = activeSnapshot?.judge_report?.overall_score ?? null;
  const activePrevScore =
    prevScores[activeDoc] ??
    (!isActiveStale && snapshotScore !== null ? snapshotScore : null);
  const canRollback =
    Boolean(activeSnapshot?.judge_report) &&
    !isActiveStale &&
    activeReport !== null &&
    snapshotScore !== null &&
    activeReport.overall_score < snapshotScore;

  const issueCounts = useMemo(() => {
    let openCnt = 0;
    let ignoredCnt = 0;
    let fixedCnt = 0;
    for (const iss of activeIssues) {
      if (iss.status === "open") openCnt += 1;
      else if (iss.status === "ignored") ignoredCnt += 1;
      else fixedCnt += 1;
    }
    return { open: openCnt, ignored: ignoredCnt, fixed: fixedCnt };
  }, [activeIssues]);

  if (!open) return null;

  const handleRunJudge = async (doc: DocTarget) => {
    const existing = judgeReports[doc];
    setLoadingJudgeDoc(doc);
    setError(null);
    try {
      const rep = await runLlmJudge(sessionId, doc);
      if (existing) {
        setPrevScores((prev) => ({ ...prev, [doc]: existing.overall_score }));
      }
      onUpdateJudgeReports((prev) => ({ ...prev, [doc]: rep }));
      setPreviousSnapshots((prev) => {
        const snap = prev[doc];
        if (
          snap?.judge_report &&
          rep.overall_score >= snap.judge_report.overall_score
        ) {
          return { ...prev, [doc]: null };
        }
        return prev;
      });
    } catch (err) {
      setError(err instanceof Error ? err.message : String(err));
    } finally {
      setLoadingJudgeDoc(null);
    }
  };

  const handleRunJudgeBoth = async () => {
    const existingCv = judgeReports.cv;
    const existingCl = judgeReports.cover_letter;
    setLoadingJudgeDoc("both");
    setError(null);
    try {
      const reports = await runLlmJudgeBoth(sessionId);
      setPrevScores((prev) => ({
        cv: existingCv ? existingCv.overall_score : prev.cv,
        cover_letter: existingCl ? existingCl.overall_score : prev.cover_letter,
      }));
      onUpdateJudgeReports((prev) => ({
        cv: reports.cv ?? prev.cv,
        cover_letter: reports.cover_letter ?? prev.cover_letter,
      }));
      setPreviousSnapshots((prev) => {
        const next = { ...prev };
        if (
          reports.cv &&
          next.cv?.judge_report &&
          reports.cv.overall_score >= next.cv.judge_report.overall_score
        ) {
          next.cv = null;
        }
        if (
          reports.cover_letter &&
          next.cover_letter?.judge_report &&
          reports.cover_letter.overall_score >=
            next.cover_letter.judge_report.overall_score
        ) {
          next.cover_letter = null;
        }
        return next;
      });
    } catch (err) {
      setError(err instanceof Error ? err.message : String(err));
    } finally {
      setLoadingJudgeDoc(null);
    }
  };

  const handleRevertSnapshot = async () => {
    setReverting(true);
    setError(null);
    try {
      const revertedSession = await revertDocumentSnapshot(sessionId, activeDoc);
      onSessionUpdated(revertedSession);
      setPreviousSnapshots({
        cv: revertedSession.previous_snapshots?.cv ?? null,
        cover_letter: revertedSession.previous_snapshots?.cover_letter ?? null,
      });
      setPrevScores((prev) => ({ ...prev, [activeDoc]: null }));
      await loadPreview(compact, preserveStyle);
      setSavedToast("Đã khôi phục bản trước khi AI sửa");
      setTimeout(() => setSavedToast(null), 3200);
    } catch (err) {
      setError(err instanceof Error ? err.message : String(err));
    } finally {
      setReverting(false);
    }
  };

  const persistIssueStatuses = async (
    doc: DocTarget,
    statuses: Record<string, JudgeIssueStatus>
  ) => {
    // Optimistic update (parent state + localStorage)
    onUpdateJudgeReports((prev) => {
      const targetRep = prev[doc];
      if (!targetRep) return prev;
      return {
        ...prev,
        [doc]: {
          ...targetRep,
          issues: targetRep.issues.map((iss) =>
            statuses[iss.id] ? { ...iss, status: statuses[iss.id] } : iss
          ),
        },
      };
    });

    // Persist to PostgreSQL DB
    try {
      const synced = await updateJudgeIssueStatuses(sessionId, doc, statuses);
      onUpdateJudgeReports(() => synced);
    } catch (err) {
      setError(err instanceof Error ? err.message : String(err));
    }
  };

  const handleRefineSingle = async (issue: JudgeIssue) => {
    setRefiningTarget(issue.id);
    setError(null);
    try {
      const updated = await refineFromJudge(sessionId, activeDoc, [issue], compact);
      setAssembled(updated);
      setDraftCv(structuredClone(updated.cv));
      setDraftCl(structuredClone(updated.cover_letter));
      if (updated.previous_snapshots) {
        setPreviousSnapshots(updated.previous_snapshots);
      }
      if (updated.translations) {
        setTranslationsCache(updated.translations);
      }
      onUpdateJudgeReports((prev) => {
        const rep = prev[activeDoc];
        if (!rep) return prev;
        return {
          ...prev,
          [activeDoc]: {
            ...rep,
            stale: true,
            issues: rep.issues.map((item) =>
              item.id === issue.id ? { ...item, status: "fixed" } : item
            ),
          },
        };
      });
    } catch (err) {
      setError(err instanceof Error ? err.message : String(err));
    } finally {
      setRefiningTarget(null);
    }
  };

  const handleRefineAllOpen = async () => {
    const openIssues = activeIssues.filter((i) => i.status === "open");
    if (openIssues.length === 0) return;

    setRefiningTarget("all");
    setError(null);
    try {
      const updated = await refineFromJudge(sessionId, activeDoc, openIssues, compact);
      setAssembled(updated);
      setDraftCv(structuredClone(updated.cv));
      setDraftCl(structuredClone(updated.cover_letter));
      if (updated.previous_snapshots) {
        setPreviousSnapshots(updated.previous_snapshots);
      }
      if (updated.translations) {
        setTranslationsCache(updated.translations);
      }
      const openIds = new Set(openIssues.map((i) => i.id));
      onUpdateJudgeReports((prev) => {
        const rep = prev[activeDoc];
        if (!rep) return prev;
        return {
          ...prev,
          [activeDoc]: {
            ...rep,
            stale: true,
            issues: rep.issues.map((item) =>
              openIds.has(item.id) ? { ...item, status: "fixed" } : item
            ),
          },
        };
      });
    } catch (err) {
      setError(err instanceof Error ? err.message : String(err));
    } finally {
      setRefiningTarget(null);
    }
  };

  const handleIgnoreAllOpen = () => {
    const patch: Record<string, JudgeIssueStatus> = {};
    for (const iss of activeIssues) {
      if (iss.status === "open") patch[iss.id] = "ignored";
    }
    if (Object.keys(patch).length > 0) {
      persistIssueStatuses(activeDoc, patch);
    }
  };

  const handleSaveManualEdits = async () => {
    setSavingManual(true);
    setError(null);
    try {
      const updated = await saveManualDocument(sessionId, {
        target: activeDoc,
        cv: activeDoc === "cv" ? draftCv ?? undefined : undefined,
        cover_letter: activeDoc === "cover_letter" ? draftCl ?? undefined : undefined,
        compact,
      });
      setAssembled(updated);
      setDraftCv(structuredClone(updated.cv));
      setDraftCl(structuredClone(updated.cover_letter));
      if (updated.translations) {
        setTranslationsCache(updated.translations);
      }
      onUpdateJudgeReports((prev) => {
        const rep = prev[activeDoc];
        if (!rep) return prev;
        return { ...prev, [activeDoc]: { ...rep, stale: true } };
      });
      setRightMode("preview");
      setSavedToast(
        activeDoc === "cv" ? "Đã lưu chỉnh sửa CV!" : "Đã lưu chỉnh sửa Cover Letter!"
      );
      setTimeout(() => setSavedToast(null), 2600);
    } catch (err) {
      setError(err instanceof Error ? err.message : String(err));
    } finally {
      setSavingManual(false);
    }
  };

  const handleChangeOutputLanguage = async (
    lang: OutputLanguage,
    force = false
  ) => {
    if ((!force && lang === outputLang) || translating || isRefining) return;
    const isCached = !force && (lang === "auto" || Boolean(translationsCache[lang]));
    setError(null);

    if (isCached) {
      // Cache HIT: chuyển hiển thị mượt mà ngay lập tức, KHÔNG hiện overlay loading!
      setOutputLang(lang);
      const cachedEntry = lang === "auto" ? null : translationsCache[lang];
      if (cachedEntry) {
        setDraftCv(structuredClone(cachedEntry.cv));
        setDraftCl(structuredClone(cachedEntry.cover_letter));
      }
    } else {
      // Cache MISS hoặc ép dịch lại: hiện overlay loading
      setTranslating(true);
    }

    try {
      const updated = await setOutputLanguage(sessionId, {
        language: lang,
        target: "both",
        compact,
        preserve_style: preserveStyle,
        force,
      });
      setOutputLang(updated.output_language ?? lang);
      setAssembled(updated);
      setDraftCv(structuredClone(updated.cv));
      setDraftCl(structuredClone(updated.cover_letter));
      if (updated.translations) {
        setTranslationsCache(updated.translations);
      }
      if (!isCached) {
        onUpdateJudgeReports((prev) => ({
          cv: prev.cv ? { ...prev.cv, stale: true } : null,
          cover_letter: prev.cover_letter
            ? { ...prev.cover_letter, stale: true }
            : null,
        }));
        setSavedToast(
          lang === "en"
            ? "Đã dịch sang English & lưu vào bộ nhớ đệm!"
            : "Đã dịch sang Tiếng Việt & lưu vào bộ nhớ đệm!"
        );
        setTimeout(() => setSavedToast(null), 2800);
      }
    } catch (err) {
      setError(err instanceof Error ? err.message : String(err));
    } finally {
      if (!isCached) setTranslating(false);
    }
  };

  const handleAcceptAll = async (target: DocTarget) => {
    setAcceptingAll(target);
    setError(null);
    try {
      const diffPatch: Record<string, UserDecision> = {};
      const clPatch: Record<string, UserDecision> = {};
      if (target === "cv") {
        for (const d of session.diffs) {
          diffPatch[d.diff_id] = "accepted";
        }
      } else {
        for (const b of session.cover_letter_blocks) {
          clPatch[b.block_id] = "accepted";
        }
      }
      const synced = await updateDecisions(sessionId, diffPatch, clPatch);
      onSessionUpdated(synced);
      onUpdateJudgeReports((prev) => ({
        ...prev,
        [target]: prev[target] ? { ...prev[target]!, stale: true } : null,
      }));

      if (outputLang !== "auto") {
        setTranslating(true);
        try {
          const updated = await setOutputLanguage(sessionId, {
            language: outputLang,
            target: "both",
            compact,
            preserve_style: preserveStyle,
            force: false,
          });
          setAssembled(updated);
          setDraftCv(structuredClone(updated.cv));
          setDraftCl(structuredClone(updated.cover_letter));
          if (updated.translations) {
            setTranslationsCache(updated.translations);
          }
        } finally {
          setTranslating(false);
        }
      } else {
        await loadPreview(compact, preserveStyle);
      }

      const count =
        target === "cv" ? session.diffs.length : session.cover_letter_blocks.length;
      setSavedToast(
        target === "cv"
          ? `Đã chấp nhận tất cả diff CV (${count}/${count})!`
          : `Đã chấp nhận tất cả đoạn Cover Letter (${count}/${count})!`
      );
      setTimeout(() => setSavedToast(null), 2800);
    } catch (err) {
      setError(err instanceof Error ? err.message : String(err));
    } finally {
      setAcceptingAll(null);
    }
  };

  const handleDownload = async (fmt: "pdf" | "docx") => {
    const key = `${activeDoc}-${fmt}`;
    setDownloading(key);
    setError(null);
    try {
      const blob = await exportDocument(
        sessionId,
        fmt,
        activeDoc,
        compact,
        false,
        preserveStyle
      );
      const namePrefix = activeDoc === "cv" ? "CV" : "CoverLetter";
      triggerDownload(blob, `${namePrefix}_${sessionId}.${fmt}`);
    } catch (err) {
      setError(err instanceof Error ? err.message : String(err));
    } finally {
      setDownloading(null);
    }
  };

  const isJudgingAny = loadingJudgeDoc !== null;
  const isJudgingThis = loadingJudgeDoc === activeDoc || loadingJudgeDoc === "both";
  const isRefining = refiningTarget !== null;
  const docLabel = activeDoc === "cv" ? "CV" : "Cover Letter";
  const activeHtml =
    activeDoc === "cv"
      ? assembled?.cv_html ?? ""
      : assembled?.cover_letter_html ?? "";

  const openCritical = activeIssues.filter(
    (i) => i.status === "open" && i.severity === "critical"
  );
  const scoreDelta =
    activePrevScore !== null && activeReport
      ? Number((activeReport.overall_score - activePrevScore).toFixed(1))
      : null;

  return (
    <div
      className="fixed inset-0 z-50 flex items-center justify-center bg-zinc-950/55 p-3 sm:p-5 backdrop-blur-[1px]"
      onMouseDown={(e) => {
        if (e.target === e.currentTarget) onClose();
      }}
    >
      <div
        role="dialog"
        aria-modal="true"
        aria-label="Kiểm định AI và Xuất file chuẩn ATS"
        className="flex h-[90vh] w-full max-w-6xl flex-col overflow-hidden rounded-xl border border-zinc-200/80 bg-white dark:border-zinc-800 dark:bg-zinc-900"
      >
        {/* Header Modal */}
        <div className="flex shrink-0 items-center justify-between border-b border-zinc-200/70 px-5 py-3.5 dark:border-zinc-800">
          <div className="flex flex-wrap items-center gap-3">
            <h2 className="text-sm font-semibold tracking-tight text-zinc-900 dark:text-zinc-100">
              Kiểm định AI &amp; Xuất file chuẩn ATS
            </h2>
            {assembled && (
              <span className="font-mono text-xs text-zinc-400">
                {assembled.accepted_diffs_count}/{assembled.total_diffs_count} diff CV ·{" "}
                {assembled.accepted_blocks_count}/{assembled.total_blocks_count} đoạn Cover Letter
              </span>
            )}
            {savedToast && <Badge tone="matched">{savedToast}</Badge>}
          </div>
          <button
            type="button"
            onClick={onClose}
            className="rounded-lg p-1.5 text-zinc-400 hover:bg-zinc-100 hover:text-zinc-900 dark:hover:bg-zinc-800 dark:hover:text-zinc-100"
            aria-label="Đóng cửa sổ xuất file"
          >
            <X className="h-4 w-4" strokeWidth={1.75} />
          </button>
        </div>

        {error && (
          <div className="flex shrink-0 items-center justify-between border-b border-rose-200/70 bg-rose-50 px-5 py-2 text-xs text-rose-700 dark:border-rose-900 dark:bg-rose-950/50 dark:text-rose-200">
            <span>{error}</span>
            <button type="button" onClick={() => setError(null)} className="underline">
              Đóng
            </button>
          </div>
        )}

        {/* 2-Column Body */}
        <div className="grid min-h-0 flex-1 grid-cols-1 divide-y divide-zinc-200/80 lg:grid-cols-12 lg:divide-x lg:divide-y-0 dark:divide-zinc-800">
          {/* CỘT TRÁI (42%): Báo cáo LLM-as-a-Judge tách riêng CV / Cover Letter */}
          <div className="flex min-h-0 flex-col bg-[#FAFAFA] lg:col-span-5 dark:bg-zinc-950/60">
            <div className="flex shrink-0 items-center justify-between gap-2 border-b border-zinc-200/70 bg-white px-5 py-3 dark:border-zinc-800 dark:bg-zinc-900">
              <div className="flex items-center gap-2">
                <Sparkles
                  className="h-4 w-4 text-zinc-700 dark:text-zinc-300"
                  strokeWidth={1.75}
                />
                <span className="text-xs font-semibold tracking-tight text-zinc-900 dark:text-zinc-100">
                  Kiểm định {docLabel}
                </span>
              </div>

              {activeReport && (
                <div className="flex items-center gap-1.5">
                  <Button
                    variant="secondary"
                    size="xs"
                    disabled={isJudgingAny || isRefining || savingManual}
                    onClick={handleRunJudgeBoth}
                    title="Chấm song song cả CV và Cover Letter cùng lúc"
                  >
                    <Sparkles className="h-3.5 w-3.5" strokeWidth={1.75} />
                    {loadingJudgeDoc === "both" ? "Đang chấm cả 2..." : "Chấm cả 2"}
                  </Button>
                  <Button
                    variant={isActiveStale ? "primary" : "secondary"}
                    size="xs"
                    disabled={isJudgingAny || isRefining || savingManual}
                    onClick={() => handleRunJudge(activeDoc)}
                  >
                    <RefreshCw className={cn("h-3.5 w-3.5", isJudgingThis && "animate-spin")} strokeWidth={1.75} />
                    {isJudgingThis ? "Đang chấm..." : "Chạy lại kiểm định"}
                  </Button>
                </div>
              )}
            </div>

            <div className="flex-1 space-y-4 overflow-y-auto p-5">
              {activeReport && isActiveStale && !isJudgingThis && (
                <div className="rounded-xl border border-amber-200/70 bg-amber-50 px-3.5 py-2.5 text-xs text-amber-800 dark:border-amber-900/60 dark:bg-amber-950/40 dark:text-amber-200">
                  Nội dung {docLabel} đã thay đổi — bấm <strong>Chạy lại kiểm định</strong>{" "}
                  để cập nhật điểm.
                </div>
              )}

              {isJudgingThis ? (
                <div className="rounded-xl border border-zinc-200/80 bg-white p-5 dark:border-zinc-800 dark:bg-zinc-900">
                  <div className="mb-2 flex items-center gap-2 text-xs font-medium text-zinc-800 dark:text-zinc-200">
                    <RefreshCw className="h-4 w-4 animate-spin" strokeWidth={1.75} />
                    {loadingJudgeDoc === "both"
                      ? "Đang chấm điểm song song cả CV & Cover Letter đối chiếu với CV gốc..."
                      : `Đang chấm điểm ${docLabel} đối chiếu với CV gốc...`}
                  </div>
                  <div className="space-y-2.5 pt-2">
                    {[1, 2, 3].map((i) => (
                      <div
                        key={i}
                        className="h-4 w-full animate-pulse rounded bg-zinc-100 dark:bg-zinc-800"
                      />
                    ))}
                  </div>
                </div>
              ) : !activeReport ? (
                <div className="rounded-xl border border-dashed border-zinc-200 bg-white p-6 text-center dark:border-zinc-800 dark:bg-zinc-900">
                  <Sparkles
                    className="mx-auto mb-2.5 h-5 w-5 text-zinc-400"
                    strokeWidth={1.75}
                  />
                  <h3 className="text-sm font-semibold tracking-tight text-zinc-900 dark:text-zinc-100">
                    Chưa có báo cáo kiểm định cho {docLabel}
                  </h3>
                  <p className="mt-1.5 text-xs leading-relaxed text-zinc-500 dark:text-zinc-400">
                    {activeDoc === "cv"
                      ? "LLM-as-a-Judge sẽ chấm riêng bản CV cuối cùng theo 3 tiêu chí: Độ trung thực (Groundedness), Độ bám sát JD và Chuẩn ATS & Súc tích."
                      : "LLM-as-a-Judge sẽ chấm riêng bản Cover Letter theo 3 tiêu chí: Độ trung thực (Groundedness), Độ bám sát JD và Giọng văn tự nhiên & Tính cụ thể."}
                  </p>
                  <div className="mt-4 flex flex-wrap items-center justify-center gap-2">
                    <Button
                      variant="primary"
                      size="sm"
                      disabled={isJudgingAny || isRefining || savingManual}
                      onClick={() => handleRunJudge(activeDoc)}
                    >
                      <Sparkles className="h-4 w-4" strokeWidth={1.75} />
                      Chạy kiểm định {docLabel}
                    </Button>
                    <Button
                      variant="secondary"
                      size="sm"
                      disabled={isJudgingAny || isRefining || savingManual}
                      onClick={handleRunJudgeBoth}
                    >
                      <Sparkles className="h-4 w-4" strokeWidth={1.75} />
                      Chấm song song cả 2
                    </Button>
                  </div>
                </div>
              ) : (
                <>
                  {/* Tổng điểm + Verdict + Thời gian chấm */}
                  <div
                    className={cn(
                      "rounded-xl border p-4",
                      activeReport.verdict === "PASS"
                        ? "border-emerald-200/70 bg-emerald-50/45 dark:border-emerald-900/60 dark:bg-emerald-950/25"
                        : "border-rose-200/70 bg-rose-50/50 dark:border-rose-900/60 dark:bg-rose-950/30"
                    )}
                  >
                    <div className="flex items-start justify-between gap-3">
                      <div>
                        <div className="flex flex-wrap items-center gap-2">
                          {activeReport.verdict === "PASS" ? (
                            <ShieldCheck className="h-4 w-4 text-emerald-600 dark:text-emerald-400" strokeWidth={1.75} />
                          ) : (
                            <ShieldAlert className="h-4 w-4 text-rose-600 dark:text-rose-400" strokeWidth={1.75} />
                          )}
                          <Badge
                            tone={activeReport.verdict === "PASS" ? "matched" : "missing"}
                            mono
                          >
                            {activeReport.verdict === "PASS" ? "PASS" : "CẦN XEM LẠI"}
                          </Badge>

                          {activePrevScore !== null && scoreDelta !== null && (
                            <span
                              className={cn(
                                "inline-flex items-center gap-1 rounded-md border px-2 py-0.5 font-mono text-[11px] font-medium",
                                scoreDelta >= 0
                                  ? "border-emerald-200/70 bg-emerald-50 text-emerald-700 dark:border-emerald-800/60 dark:bg-emerald-950/70 dark:text-emerald-300"
                                  : "border-amber-200/70 bg-amber-50 text-amber-700 dark:border-amber-800/60 dark:bg-amber-950/70 dark:text-amber-300"
                              )}
                            >
                              <span>{activePrevScore.toFixed(1)}</span>
                              <ArrowRight className="h-3 w-3" strokeWidth={1.75} />
                              <span>{activeReport.overall_score.toFixed(1)}</span>
                              <span>
                                ({scoreDelta >= 0 ? "+" : ""}
                                {scoreDelta.toFixed(1)})
                              </span>
                            </span>
                          )}
                        </div>
                        <p className="mt-2 text-xs leading-relaxed text-zinc-600 dark:text-zinc-300">
                          {activeReport.summary}
                        </p>
                      </div>

                      <div className="shrink-0 text-right">
                        <div className="font-mono text-2xl font-semibold tracking-tight text-zinc-900 dark:text-zinc-100">
                          {activeReport.overall_score.toFixed(1)}
                        </div>
                        <div className="font-mono text-[11px] text-zinc-400">
                          / 10 điểm
                        </div>
                      </div>
                    </div>

                    <div className="mt-3 flex flex-wrap items-center justify-between gap-2 border-t border-black/5 pt-2.5 font-mono text-[11px] text-zinc-400 dark:border-white/10">
                      <span>Judge: {activeReport.model_used || "LLM"}</span>
                      {activeReport.judged_at && (
                        <span className="inline-flex items-center gap-1">
                          <Clock className="h-3 w-3" strokeWidth={1.75} />
                          {formatJudgedAt(activeReport.judged_at)}
                        </span>
                      )}
                    </div>
                  </div>

                  {/* Thanh thông báo Rollback khi điểm mới tụt thấp hơn bản trước khi AI sửa */}
                  {canRollback && snapshotScore !== null && (
                    <div className="flex flex-wrap items-center justify-between gap-2 rounded-xl border border-amber-200/70 bg-amber-50 px-4 py-2.5 text-xs text-amber-800 dark:border-amber-800/80 dark:bg-amber-950/45 dark:text-amber-200">
                      <span className="font-medium">
                        Điểm kiểm định giảm so với bản trước.
                      </span>
                      <Button
                        variant="secondary"
                        size="xs"
                        disabled={reverting || isJudgingThis || isRefining}
                        onClick={handleRevertSnapshot}
                      >
                        <RotateCcw
                          className={cn("h-3.5 w-3.5", reverting && "animate-spin")}
                          strokeWidth={1.75}
                        />
                        {reverting
                          ? "Đang khôi phục..."
                          : `Quay lại bản cũ (${snapshotScore.toFixed(1)})`}
                      </Button>
                    </div>
                  )}

                  {/* 3 thanh điểm thành phần */}
                  <div className="space-y-3 rounded-xl border border-zinc-200/80 bg-white p-4 dark:border-zinc-800 dark:bg-zinc-900">
                    <ScoreBar
                      label="Độ trung thực (Groundedness)"
                      sublabel="Quan trọng nhất"
                      score={activeReport.groundedness_score}
                      highlight
                    />
                    <ScoreBar
                      label="Độ bám sát JD (JD Alignment)"
                      score={activeReport.jd_alignment_score}
                    />
                    {activeDoc === "cv" ? (
                      <ScoreBar
                        label="Chuẩn ATS & Súc tích"
                        score={activeReport.ats_readability_score}
                      />
                    ) : (
                      <ScoreBar
                        label="Giọng văn tự nhiên & Tính cụ thể"
                        score={activeReport.tone_naturalness_score}
                      />
                    )}
                  </div>

                  {/* Danh sách lỗi riêng của tài liệu đang mở */}
                  <div className="space-y-3">
                    <div className="flex flex-wrap items-center justify-between gap-2">
                      <h3 className="text-xs font-semibold text-zinc-900 dark:text-zinc-100">
                        Chi tiết rà soát {docLabel} ({activeIssues.length})
                      </h3>
                      {activeIssues.length > 0 && (
                        <span className="font-mono text-[11px] text-zinc-500">
                          Đã sửa {issueCounts.fixed} · Đã bỏ qua {issueCounts.ignored} · Còn lại{" "}
                          {issueCounts.open}
                        </span>
                      )}
                    </div>

                    {activeIssues.length > 0 && (
                      <div className="flex flex-wrap items-center gap-2 rounded-lg border border-zinc-200/80 bg-white p-2.5 dark:border-zinc-800 dark:bg-zinc-900">
                        <Button
                          variant="primary"
                          size="xs"
                          disabled={issueCounts.open === 0 || isRefining || isJudgingThis}
                          onClick={handleRefineAllOpen}
                          className="flex-1"
                        >
                          <Wand2
                            className={cn(
                              "h-3.5 w-3.5",
                              refiningTarget === "all" && "animate-pulse"
                            )}
                          />
                          {refiningTarget === "all"
                            ? `AI đang sửa ${docLabel}...`
                            : `AI tự sửa tất cả lỗi chưa bỏ qua (${issueCounts.open})`}
                        </Button>

                        <Button
                          variant="ghost"
                          size="xs"
                          disabled={issueCounts.open === 0 || isRefining}
                          onClick={handleIgnoreAllOpen}
                        >
                          <EyeOff className="h-3 w-3" />
                          Bỏ qua tất cả
                        </Button>
                      </div>
                    )}

                    {openCritical.length > 0 && (
                      <div className="flex items-center justify-between rounded-md bg-rose-50/80 px-3 py-2 text-xs text-rose-700 dark:bg-rose-950/35 dark:text-rose-300">
                        <span>Còn {openCritical.length} lỗi bịa đặt mức Critical</span>
                        <button
                          type="button"
                          onClick={() => {
                            onClose();
                            onGoToReviewTab(activeDoc === "cv" ? "diff" : "cover");
                          }}
                          className="inline-flex items-center gap-1 font-medium underline hover:opacity-80"
                        >
                          <ArrowLeft className="h-3 w-3" />
                          Quay lại tắt Diff
                        </button>
                      </div>
                    )}

                    {activeIssues.length === 0 ? (
                      <div className="rounded-lg border border-emerald-200/70 bg-white p-4 text-xs text-emerald-700 dark:border-emerald-900/50 dark:bg-zinc-900 dark:text-emerald-300">
                        Không phát hiện lỗi nào trên {docLabel} — sẵn sàng tải xuống!
                      </div>
                    ) : (
                      activeIssues.map((iss) => {
                        const isFixingThis = refiningTarget === iss.id;

                        if (iss.status === "ignored") {
                          return (
                            <div
                              key={iss.id}
                              className="flex items-center justify-between gap-2 rounded-lg border border-zinc-200/70 bg-white/60 px-3.5 py-2.5 text-xs opacity-60 dark:border-zinc-800 dark:bg-zinc-900/60"
                            >
                              <div className="flex min-w-0 flex-1 items-center gap-1.5">
                                <Badge tone="neutral">Đã bỏ qua</Badge>
                                <span className="truncate text-zinc-500 line-through">
                                  {iss.reason}
                                </span>
                              </div>
                              <Button
                                variant="ghost"
                                size="xs"
                                onClick={() =>
                                  persistIssueStatuses(activeDoc, { [iss.id]: "open" })
                                }
                              >
                                <RotateCcw className="h-3 w-3" />
                                Hoàn tác
                              </Button>
                            </div>
                          );
                        }

                        if (iss.status === "fixed") {
                          return (
                            <div
                              key={iss.id}
                              className="rounded-lg border border-emerald-200/80 bg-emerald-50/40 px-3.5 py-2.5 text-xs dark:border-emerald-900/60 dark:bg-emerald-950/20"
                            >
                              <div className="flex items-center gap-1.5 font-medium text-emerald-700 dark:text-emerald-300">
                                <CheckCircle2 className="h-3.5 w-3.5" />
                                Đã sửa
                              </div>
                              <p className="mt-1 truncate text-zinc-500 dark:text-zinc-400">
                                {iss.reason}
                              </p>
                            </div>
                          );
                        }

                        return (
                          <div
                            key={iss.id}
                            className={cn(
                              "rounded-lg border p-3.5 text-xs",
                              iss.severity === "critical"
                                ? "border-rose-300 bg-rose-50/75 dark:border-rose-800 dark:bg-rose-950/40"
                                : "border-amber-200 bg-amber-50/55 dark:border-amber-900/60 dark:bg-amber-950/25"
                            )}
                          >
                            <div className="mb-1.5 flex items-center justify-between gap-2">
                              <span
                                className={cn(
                                  "inline-flex items-center gap-1 font-mono text-[11px] font-semibold",
                                  iss.severity === "critical"
                                    ? "text-rose-700 dark:text-rose-300"
                                    : "text-amber-800 dark:text-amber-300"
                                )}
                              >
                                <AlertTriangle className="h-3.5 w-3.5" />
                                {iss.severity === "critical"
                                  ? "CRITICAL · BỊA ĐẶT"
                                  : "CẢNH BÁO"}
                              </span>
                            </div>

                            <p className="mb-1.5 rounded bg-white/85 px-2.5 py-1.5 font-mono text-[11px] text-zinc-800 dark:bg-zinc-900/80 dark:text-zinc-200">
                              “{iss.excerpt}”
                            </p>
                            <p className="leading-relaxed text-zinc-700 dark:text-zinc-300">
                              <strong>Lý do:</strong> {iss.reason}
                            </p>
                            <p className="mt-1 leading-relaxed text-zinc-600 dark:text-zinc-400">
                              <strong>Gợi ý:</strong> {iss.suggestion}
                            </p>

                            <div className="mt-3 flex items-center justify-end gap-1.5 border-t border-black/5 pt-2.5 dark:border-white/10">
                              <Button
                                variant="ghost"
                                size="xs"
                                disabled={isRefining}
                                onClick={() =>
                                  persistIssueStatuses(activeDoc, { [iss.id]: "ignored" })
                                }
                              >
                                Bỏ qua
                              </Button>
                              <Button
                                variant="secondary"
                                size="xs"
                                disabled={isRefining || isJudgingThis}
                                onClick={() => handleRefineSingle(iss)}
                              >
                                <Wand2
                                  className={cn(
                                    "h-3.5 w-3.5 text-zinc-700 dark:text-zinc-300",
                                    isFixingThis && "animate-spin"
                                  )}
                                  strokeWidth={1.75}
                                />
                                {isFixingThis ? "Đang sửa..." : "AI sửa mục này"}
                              </Button>
                            </div>
                          </div>
                        );
                      })
                    )}
                  </div>
                </>
              )}
            </div>
          </div>

          {/* CỘT PHẢI (58%): Segmented Controls CV/CL + EN/VI + Xem trước/Sửa tay */}
          <div className="flex min-h-0 flex-col bg-zinc-100/60 lg:col-span-7 dark:bg-zinc-950">
            <div className="flex shrink-0 flex-wrap items-center justify-between gap-2.5 border-b border-zinc-200/70 bg-white px-5 py-2.5 dark:border-zinc-800 dark:bg-zinc-900">
              {/* Segmented control: CV / Cover Letter */}
              <div className="inline-flex items-center rounded-lg bg-zinc-100 p-1 dark:bg-zinc-800/90">
                <button
                  type="button"
                  onClick={() => {
                    setActiveDoc("cv");
                    setRightMode("preview");
                  }}
                  className={cn(
                    "inline-flex items-center gap-1.5 rounded-md px-3 py-1 text-xs font-medium transition-colors",
                    activeDoc === "cv"
                      ? "bg-white text-zinc-900 shadow-xs dark:bg-zinc-900 dark:text-zinc-100"
                      : "text-zinc-500 hover:text-zinc-900 dark:text-zinc-400 dark:hover:text-zinc-200"
                  )}
                >
                  <FileText className="h-3.5 w-3.5" strokeWidth={1.75} />
                  <span>CV</span>
                  {judgeReports.cv && (
                    <span className="font-mono text-[11px] text-zinc-500 dark:text-zinc-400">
                      {judgeReports.cv.overall_score.toFixed(1)}
                    </span>
                  )}
                </button>
                <button
                  type="button"
                  onClick={() => {
                    setActiveDoc("cover_letter");
                    setRightMode("preview");
                  }}
                  className={cn(
                    "inline-flex items-center gap-1.5 rounded-md px-3 py-1 text-xs font-medium transition-colors",
                    activeDoc === "cover_letter"
                      ? "bg-white text-zinc-900 shadow-xs dark:bg-zinc-900 dark:text-zinc-100"
                      : "text-zinc-500 hover:text-zinc-900 dark:text-zinc-400 dark:hover:text-zinc-200"
                  )}
                >
                  <Mail className="h-3.5 w-3.5" strokeWidth={1.75} />
                  <span>Cover Letter</span>
                  {judgeReports.cover_letter && (
                    <span className="font-mono text-[11px] text-zinc-500 dark:text-zinc-400">
                      {judgeReports.cover_letter.overall_score.toFixed(1)}
                    </span>
                  )}
                </button>
              </div>

              <div className="flex flex-wrap items-center gap-2.5">
                {/* Segmented control: Auto / EN / VI */}
                <div
                  className="inline-flex items-center rounded-lg bg-zinc-100 p-1 dark:bg-zinc-800/90"
                  title="Chọn ngôn ngữ xuất CV & Cover Letter (dịch trung thực 100% sự thật từ CV gốc)"
                >
                  <Languages className="mx-1.5 h-3.5 w-3.5 text-zinc-400" strokeWidth={1.75} />
                  {(
                    [
                      { id: "auto", label: "Auto" },
                      { id: "en", label: "EN" },
                      { id: "vi", label: "VI" },
                    ] as const
                  ).map((opt) => {
                    const cached =
                      opt.id !== "auto" && Boolean(translationsCache[opt.id]);
                    return (
                      <button
                        key={opt.id}
                        type="button"
                        disabled={translating || isRefining}
                        title={
                          cached
                            ? `Bản ${opt.label} đã lưu sẵn — chuyển tức thì (0 token)`
                            : opt.id === "auto"
                              ? "Tự động theo ngôn ngữ tài liệu gốc"
                              : `Dịch sang ${opt.label} (lưu cache cho các lần sau)`
                        }
                        onClick={() => handleChangeOutputLanguage(opt.id)}
                        className={cn(
                          "inline-flex items-center gap-1 rounded-md px-2 py-1 font-mono text-[11px] font-medium transition-colors disabled:opacity-50",
                          outputLang === opt.id
                            ? "bg-white text-zinc-900 shadow-xs dark:bg-zinc-900 dark:text-zinc-100"
                            : "text-zinc-500 hover:text-zinc-900 dark:text-zinc-400 dark:hover:text-zinc-200"
                        )}
                      >
                        <span>{opt.label}</span>
                        {cached && (
                          <span
                            className="h-1.5 w-1.5 rounded-full bg-emerald-500"
                            aria-hidden="true"
                          />
                        )}
                      </button>
                    );
                  })}
                  {outputLang !== "auto" && (
                    <button
                      type="button"
                      disabled={translating || isRefining}
                      title={`Dịch lại bản ${outputLang.toUpperCase()} (cập nhật tên & địa chỉ)`}
                      onClick={() => handleChangeOutputLanguage(outputLang, true)}
                      className="ml-0.5 rounded-md px-1.5 py-1 text-zinc-400 transition-colors hover:bg-white hover:text-zinc-900 disabled:opacity-40 dark:hover:bg-zinc-900 dark:hover:text-zinc-100"
                    >
                      <RefreshCw
                        className={cn("h-3 w-3", translating && "animate-spin")}
                        strokeWidth={1.75}
                      />
                    </button>
                  )}
                </div>

                {/* Segmented control: Xem trước / Sửa tay */}
                <div className="inline-flex rounded-lg bg-zinc-100 p-1 dark:bg-zinc-800/90">
                  <button
                    type="button"
                    onClick={() => setRightMode("preview")}
                    className={cn(
                      "inline-flex items-center gap-1.5 rounded-md px-2.5 py-1 text-xs font-medium transition-colors",
                      rightMode === "preview"
                        ? "bg-white text-zinc-900 shadow-xs dark:bg-zinc-900 dark:text-zinc-100"
                        : "text-zinc-500 hover:text-zinc-900 dark:text-zinc-400 dark:hover:text-zinc-200"
                    )}
                  >
                    <Eye className="h-3.5 w-3.5" strokeWidth={1.75} />
                    Xem trước
                  </button>
                  <button
                    type="button"
                    onClick={() => {
                      if (assembled) {
                        setDraftCv(structuredClone(assembled.cv));
                        setDraftCl(structuredClone(assembled.cover_letter));
                      }
                      setRightMode("edit");
                    }}
                    className={cn(
                      "inline-flex items-center gap-1.5 rounded-md px-2.5 py-1 text-xs font-medium transition-colors",
                      rightMode === "edit"
                        ? "bg-white text-zinc-900 shadow-xs dark:bg-zinc-900 dark:text-zinc-100"
                        : "text-zinc-500 hover:text-zinc-900 dark:text-zinc-400 dark:hover:text-zinc-200"
                    )}
                  >
                    <Pencil className="h-3.5 w-3.5" strokeWidth={1.75} />
                    Sửa tay
                  </button>
                </div>

                {rightMode === "preview" && activeDoc === "cv" && assembled?.has_original_file && (
                  <label
                    className="flex cursor-pointer items-center gap-1.5 text-xs text-zinc-600 dark:text-zinc-300"
                    title="Giữ nguyên font, màu sắc, thứ tự mục & bố cục từ file CV gốc"
                  >
                    <input
                      type="checkbox"
                      checked={preserveStyle}
                      onChange={(e) => setPreserveStyle(e.target.checked)}
                      className="h-3.5 w-3.5 rounded border-zinc-300 accent-zinc-900 dark:accent-zinc-100"
                    />
                    <span>Giữ style gốc ({assembled.original_file_ext})</span>
                  </label>
                )}

                {rightMode === "preview" && (
                  <label className="flex cursor-pointer items-center gap-1.5 text-xs text-zinc-600 dark:text-zinc-300">
                    <input
                      type="checkbox"
                      checked={compact}
                      onChange={(e) => setCompact(e.target.checked)}
                      className="h-3.5 w-3.5 rounded border-zinc-300 accent-zinc-900 dark:accent-zinc-100"
                    />
                    <span>Chế độ gọn (1 trang)</span>
                  </label>
                )}
              </div>
            </div>

            <div className="relative flex-1 overflow-y-auto p-5">
              {(isRefining || translating) && (
                <div className="absolute inset-0 z-10 flex flex-col items-center justify-center gap-2.5 bg-white/85 backdrop-blur-[2px] dark:bg-zinc-950/85">
                  <RefreshCw className="h-5 w-5 animate-spin text-zinc-900 dark:text-zinc-100" strokeWidth={1.75} />
                  <p className="text-xs font-medium text-zinc-900 dark:text-zinc-100">
                    {translating
                      ? "Đang chuyển đổi ngôn ngữ CV & Cover Letter..."
                      : `AI đang biên tập lại ${docLabel} theo gợi ý của Judge...`}
                  </p>
                  <p className="text-xs text-zinc-500">
                    {translating
                      ? "Giữ nguyên 100% số liệu, công nghệ, tên công ty và sự thật từ CV gốc"
                      : "Giữ nguyên 100% sự thật từ CV gốc · Xóa mã [Fxxx] · Gộp dòng vỡ"}
                  </p>
                </div>
              )}

              {rightMode === "preview" ? (
                loadingPreview && !assembled ? (
                  <div className="mx-auto h-[620px] max-w-[680px] animate-pulse rounded-xl border border-zinc-200/80 bg-white dark:border-zinc-800 dark:bg-zinc-900" />
                ) : (
                  <div className="mx-auto max-w-[700px] space-y-3">
                    {activeDoc === "cover_letter" &&
                      assembled &&
                      assembled.total_blocks_count > 0 &&
                      assembled.accepted_blocks_count === 0 && (
                        <div className="flex flex-wrap items-center justify-between gap-2.5 rounded-lg border border-zinc-200/90 bg-white px-3.5 py-2.5 text-xs dark:border-zinc-800 dark:bg-zinc-900">
                          <span className="text-zinc-600 dark:text-zinc-300">
                            Đang xem trước <strong>bản nháp mới nhất</strong> (0/
                            {assembled.total_blocks_count} đoạn Cover Letter đã chấp nhận).
                          </span>
                          <Button
                            variant="primary"
                            size="xs"
                            disabled={acceptingAll !== null || translating || isRefining}
                            onClick={() => handleAcceptAll("cover_letter")}
                          >
                            <CheckCircle2 className="h-3.5 w-3.5" strokeWidth={1.75} />
                            {acceptingAll === "cover_letter"
                              ? "Đang áp dụng..."
                              : `Chấp nhận tất cả (${assembled.total_blocks_count}/${assembled.total_blocks_count})`}
                          </Button>
                        </div>
                      )}

                    {activeDoc === "cv" &&
                      assembled &&
                      assembled.total_diffs_count > 0 &&
                      assembled.accepted_diffs_count === 0 && (
                        <div className="flex flex-wrap items-center justify-between gap-2.5 rounded-lg border border-zinc-200/90 bg-white px-3.5 py-2.5 text-xs dark:border-zinc-800 dark:bg-zinc-900">
                          <span className="text-zinc-600 dark:text-zinc-300">
                            Chưa chấp nhận đề xuất chỉnh sửa nào (0/{assembled.total_diffs_count}{" "}
                            diff CV).
                          </span>
                          <Button
                            variant="primary"
                            size="xs"
                            disabled={acceptingAll !== null || translating || isRefining}
                            onClick={() => handleAcceptAll("cv")}
                          >
                            <CheckCircle2 className="h-3.5 w-3.5" strokeWidth={1.75} />
                            {acceptingAll === "cv"
                              ? "Đang áp dụng..."
                              : `Chấp nhận tất cả diff CV (${assembled.total_diffs_count}/${assembled.total_diffs_count})`}
                          </Button>
                        </div>
                      )}

                    <div className="overflow-hidden rounded-xl border border-zinc-200/80 bg-white shadow-xs dark:border-zinc-700">
                      <iframe
                        title={
                          activeDoc === "cv"
                            ? "Xem trước CV chuẩn ATS"
                            : "Xem trước Cover Letter"
                        }
                        srcDoc={activeHtml}
                        className="h-[620px] w-full bg-white"
                      />
                    </div>
                  </div>
                )
              ) : activeDoc === "cv" && draftCv ? (
                <div className="mx-auto max-w-[700px] space-y-4">
                  <div className="rounded-lg border border-zinc-200 bg-white p-4 dark:border-zinc-800 dark:bg-zinc-900">
                    <h4 className="mb-3 text-xs font-semibold uppercase tracking-wider text-zinc-500">
                      Thông tin ứng viên (Header)
                    </h4>
                    <div className="grid grid-cols-1 gap-2.5 sm:grid-cols-2">
                      <input
                        type="text"
                        value={draftCv.contact.full_name}
                        onChange={(e) =>
                          setDraftCv({
                            ...draftCv,
                            contact: { ...draftCv.contact, full_name: e.target.value },
                          })
                        }
                        placeholder="Họ và tên"
                        className="rounded-lg border border-zinc-200/80 bg-[#FAFAFA] px-3 py-1.5 text-xs text-zinc-900 focus:border-zinc-400 focus:bg-white focus:outline-none dark:border-zinc-800 dark:bg-zinc-950 dark:text-zinc-100"
                      />
                      <input
                        type="text"
                        value={draftCv.contact.email ?? ""}
                        onChange={(e) =>
                          setDraftCv({
                            ...draftCv,
                            contact: {
                              ...draftCv.contact,
                              email: e.target.value || null,
                            },
                          })
                        }
                        placeholder="Email"
                        className="rounded-lg border border-zinc-200/80 bg-[#FAFAFA] px-3 py-1.5 text-xs text-zinc-900 focus:border-zinc-400 focus:bg-white focus:outline-none dark:border-zinc-800 dark:bg-zinc-950 dark:text-zinc-100"
                      />
                      <input
                        type="text"
                        value={draftCv.contact.phone ?? ""}
                        onChange={(e) =>
                          setDraftCv({
                            ...draftCv,
                            contact: {
                              ...draftCv.contact,
                              phone: e.target.value || null,
                            },
                          })
                        }
                        placeholder="Số điện thoại"
                        className="rounded-lg border border-zinc-200/80 bg-[#FAFAFA] px-3 py-1.5 text-xs text-zinc-900 focus:border-zinc-400 focus:bg-white focus:outline-none dark:border-zinc-800 dark:bg-zinc-950 dark:text-zinc-100"
                      />
                      <input
                        type="text"
                        value={draftCv.contact.location ?? ""}
                        onChange={(e) =>
                          setDraftCv({
                            ...draftCv,
                            contact: {
                              ...draftCv.contact,
                              location: e.target.value || null,
                            },
                          })
                        }
                        placeholder="Địa chỉ / Thành phố"
                        className="rounded-lg border border-zinc-200/80 bg-[#FAFAFA] px-3 py-1.5 text-xs text-zinc-900 focus:border-zinc-400 focus:bg-white focus:outline-none dark:border-zinc-800 dark:bg-zinc-950 dark:text-zinc-100"
                      />
                    </div>
                  </div>

                  {draftCv.sections.map((sec, sIdx) => (
                    <div
                      key={`${sec.section}-${sIdx}`}
                      className="rounded-lg border border-zinc-200 bg-white p-4 dark:border-zinc-800 dark:bg-zinc-900"
                    >
                      <div className="mb-3 flex items-center justify-between">
                        <h4 className="text-xs font-semibold uppercase tracking-wider text-zinc-600 dark:text-zinc-400">
                          {sec.title}
                        </h4>
                        <button
                          type="button"
                          onClick={() => {
                            const next = structuredClone(draftCv);
                            next.sections[sIdx].bullets.push({
                              fact_id: `M${Date.now().toString().slice(-3)}`,
                              role: sec.bullets[sec.bullets.length - 1]?.role ?? null,
                              period: sec.bullets[sec.bullets.length - 1]?.period ?? null,
                              text: "",
                              is_tailored: true,
                              diff_id: null,
                            });
                            setDraftCv(next);
                          }}
                          className="inline-flex items-center gap-1 rounded-lg px-2 py-1 text-xs font-medium text-zinc-600 hover:bg-zinc-100 hover:text-zinc-900 dark:text-zinc-400 dark:hover:bg-zinc-800 dark:hover:text-zinc-100"
                        >
                          <Plus className="h-3 w-3" />
                          Thêm dòng
                        </button>
                      </div>

                      <div className="space-y-2.5">
                        {sec.bullets.map((b, bIdx) => (
                          <div key={`${b.fact_id}-${bIdx}`} className="space-y-1">
                            {(b.role || b.period) && (
                              <div className="text-[11px] font-medium text-zinc-500">
                                {b.role}
                                {b.role && b.period ? ` · ${b.period}` : b.period}
                              </div>
                            )}
                            <div className="flex items-start gap-2">
                              <textarea
                                rows={2}
                                value={b.text}
                                onChange={(e) => {
                                  const next = structuredClone(draftCv);
                                  next.sections[sIdx].bullets[bIdx].text = e.target.value;
                                  setDraftCv(next);
                                }}
                                className="w-full resize-y rounded-lg border border-zinc-200/80 bg-[#FAFAFA] px-3 py-2 text-[13.5px] leading-relaxed text-zinc-900 focus:border-zinc-400 focus:bg-white focus:outline-none dark:border-zinc-800 dark:bg-zinc-950 dark:text-zinc-100"
                              />
                              <button
                                type="button"
                                title="Xóa dòng này"
                                onClick={() => {
                                  const next = structuredClone(draftCv);
                                  next.sections[sIdx].bullets.splice(bIdx, 1);
                                  setDraftCv(next);
                                }}
                                className="mt-1.5 rounded p-1 text-zinc-400 hover:bg-rose-50 hover:text-rose-600 dark:hover:bg-rose-950/50 dark:hover:text-rose-400"
                              >
                                <Trash2 className="h-3.5 w-3.5" />
                              </button>
                            </div>
                          </div>
                        ))}
                      </div>
                    </div>
                  ))}
                </div>
              ) : activeDoc === "cover_letter" && draftCl ? (
                <div className="mx-auto max-w-[700px] space-y-4">
                  <div className="rounded-lg border border-zinc-200 bg-white p-4 dark:border-zinc-800 dark:bg-zinc-900">
                    <label className="mb-1.5 block text-xs font-semibold text-zinc-600 dark:text-zinc-400">
                      Tiêu đề thư ứng tuyển
                    </label>
                    <input
                      type="text"
                      value={draftCl.subject}
                      onChange={(e) =>
                        setDraftCl({ ...draftCl, subject: e.target.value })
                      }
                      className="w-full rounded-lg border border-zinc-200/80 bg-[#FAFAFA] px-3 py-2 text-sm text-zinc-900 focus:border-zinc-400 focus:bg-white focus:outline-none dark:border-zinc-800 dark:bg-zinc-950 dark:text-zinc-100"
                    />
                  </div>

                  {draftCl.blocks.length === 0 ? (
                    <div className="rounded-lg border border-dashed border-zinc-300 bg-white p-6 text-center text-xs text-zinc-500 dark:border-zinc-800 dark:bg-zinc-900">
                      Chưa có đoạn Cover Letter nào được duyệt. Bạn có thể bấm «Thêm đoạn»
                      để tự soạn hoặc quay lại Tab Cover Letter chấp nhận các đoạn AI viết.
                      <div className="mt-3">
                        <Button
                          variant="secondary"
                          size="xs"
                          onClick={() =>
                            setDraftCl({
                              ...draftCl,
                              blocks: [
                                {
                                  block_id: "CL_M1",
                                  block_type: "body_match",
                                  text: "",
                                  source_fact_ids: [],
                                },
                              ],
                            })
                          }
                        >
                          <Plus className="h-3 w-3" />
                          Thêm đoạn
                        </Button>
                      </div>
                    </div>
                  ) : (
                    draftCl.blocks.map((b, idx) => (
                      <div
                        key={`${b.block_id}-${idx}`}
                        className="rounded-lg border border-zinc-200 bg-white p-4 dark:border-zinc-800 dark:bg-zinc-900"
                      >
                        <div className="mb-2 flex items-center justify-between">
                          <span className="font-mono text-xs font-medium text-zinc-500">
                            Đoạn {idx + 1} · {b.block_type}
                          </span>
                          <button
                            type="button"
                            title="Xóa đoạn này"
                            onClick={() => {
                              const next = structuredClone(draftCl);
                              next.blocks.splice(idx, 1);
                              setDraftCl(next);
                            }}
                            className="rounded p-1 text-zinc-400 hover:bg-rose-50 hover:text-rose-600 dark:hover:bg-rose-950/50"
                          >
                            <Trash2 className="h-3.5 w-3.5" />
                          </button>
                        </div>
                        <textarea
                          rows={4}
                          value={b.text}
                          onChange={(e) => {
                            const next = structuredClone(draftCl);
                            next.blocks[idx].text = e.target.value;
                            setDraftCl(next);
                          }}
                          className="w-full resize-y rounded-lg border border-zinc-200/80 bg-[#FAFAFA] px-3 py-2 text-[14px] leading-relaxed text-zinc-900 focus:border-zinc-400 focus:bg-white focus:outline-none dark:border-zinc-800 dark:bg-zinc-950 dark:text-zinc-100"
                        />
                      </div>
                    ))
                  )}
                </div>
              ) : null}
            </div>

            <div className="flex shrink-0 flex-wrap items-center justify-between gap-2 border-t border-zinc-200 bg-white px-5 py-3 dark:border-zinc-800 dark:bg-zinc-900">
              {rightMode === "edit" ? (
                <>
                  <span className="text-xs text-zinc-500">
                    Lưu chỉnh sửa sẽ cập nhật bản xem trước và file PDF/DOCX xuất ra.
                  </span>
                  <div className="flex items-center gap-2">
                    <Button
                      variant="ghost"
                      size="sm"
                      disabled={savingManual}
                      onClick={() => {
                        if (assembled) {
                          setDraftCv(structuredClone(assembled.cv));
                          setDraftCl(structuredClone(assembled.cover_letter));
                        }
                        setRightMode("preview");
                      }}
                    >
                      Hủy
                    </Button>
                    <Button
                      variant="primary"
                      size="sm"
                      disabled={savingManual}
                      onClick={handleSaveManualEdits}
                    >
                      <Save className="h-3.5 w-3.5" />
                      {savingManual ? "Đang lưu..." : "Lưu thay đổi"}
                    </Button>
                  </div>
                </>
              ) : (
                <>
                  {blockingErrorCount > 0 ? (
                    <span className="text-xs text-rose-600 dark:text-rose-400">
                      Đang chặn tải: còn {blockingErrorCount} mục đã duyệt bị Verifier báo lỗi.
                    </span>
                  ) : (
                    <span className="text-xs text-zinc-500">
                      {activeDoc === "cover_letter"
                        ? `Thư ứng tuyển A4 tối giản · 1 trang (${compact ? "10pt / lề 18mm" : "10.8pt / lề 22mm"})`
                        : preserveStyle && assembled?.original_style
                          ? `Giữ style gốc (${assembled.original_style.primary_font} · ${assembled.original_style.layout_columns} cột)`
                          : `Khổ A4 · 1 cột chuẩn ATS (${compact ? "9pt / lề 9mm" : "9.8pt / lề 12mm"})`}
                    </span>
                  )}

                  <div className="flex items-center gap-2">
                    <Button
                      variant="primary"
                      size="sm"
                      disabled={blockingErrorCount > 0 || downloading !== null || isRefining}
                      onClick={() => handleDownload("pdf")}
                    >
                      <Download className="h-3.5 w-3.5" />
                      {downloading === `${activeDoc}-pdf`
                        ? "Đang tạo..."
                        : `Tải ${docLabel} (PDF)`}
                    </Button>
                    <Button
                      variant="secondary"
                      size="sm"
                      disabled={blockingErrorCount > 0 || downloading !== null || isRefining}
                      onClick={() => handleDownload("docx")}
                    >
                      <Download className="h-3.5 w-3.5" />
                      {downloading === `${activeDoc}-docx`
                        ? "Đang tạo..."
                        : `Tải ${docLabel} (DOCX)`}
                    </Button>
                  </div>
                </>
              )}
            </div>
          </div>
        </div>
      </div>
    </div>
  );
}
