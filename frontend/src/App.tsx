import { useCallback, useEffect, useMemo, useState } from "react";
import { AdminDashboard } from "@/components/admin/AdminDashboard";
import { AuthLoadingPage } from "@/components/auth/AuthLoadingPage";
import { AuthPage } from "@/components/auth/AuthPage";
import { CoverLetterColumn } from "@/components/cover-letter/CoverLetterColumn";
import { CvDiffColumn } from "@/components/diff/CvDiffColumn";
import { ExportJudgeModal } from "@/components/export/ExportJudgeModal";
import { JdRequirementsColumn } from "@/components/jd/JdRequirementsColumn";
import { LandingPage } from "@/components/landing/LandingPage";
import { EmptyState } from "@/components/layout/EmptyState";
import type { InspectedSource } from "@/components/layout/EvidenceSidebar";
import { PipelineSkeleton } from "@/components/layout/PipelineSkeleton";
import { TopBar } from "@/components/layout/TopBar";
import { TutorialModal } from "@/components/layout/TutorialModal";
import {
  GuardrailApiError,
  captureAuthTokenFromUrlHash,
  deleteSessionById,
  fetchHealth,
  fetchMe,
  fetchSessionById,
  fetchSessions,
  ingestCvFile,
  ingestCvText,
  ingestJd,
  ingestJdFile,
  ingestPair,
  logoutUser,
  runDraftAndVerify,
  updateDecisions,
} from "@/lib/api";
import type { GuardrailViolation } from "@/lib/guardrails";
import { cn } from "@/lib/utils";
import type {
  CvFact,
  HealthStatus,
  JdReq,
  JudgeReport,
  JudgeReportsStore,
  OutputLanguage,
  SessionState,
  SessionSummary,
  UserDecision,
  UserPublic,
  VerificationIssue,
} from "@/types/api";

type WorkspaceTab = "jd" | "diff" | "cover";
const ACTIVE_SESSION_KEY = "cv-tailor-active-session";
const EMPTY_REPORTS: JudgeReportsStore = { cv: null, cover_letter: null };

function judgeCacheKey(sessionId: string): string {
  return `judge_report_${sessionId}`;
}

function normalizeReport(
  rep: JudgeReport | null | undefined,
  target: "cv" | "cover_letter"
): JudgeReport | null {
  if (!rep) return null;
  return {
    ...rep,
    target,
    judged_at: rep.judged_at || "",
    stale: Boolean(rep.stale),
    issues: (rep.issues || []).map((iss, idx) => ({
      ...iss,
      id: iss.id || `${target}-${idx}`,
      target,
      status: iss.status || "open",
    })),
  };
}

function readLocalJudgeReports(sessionId: string): JudgeReportsStore {
  try {
    const raw = localStorage.getItem(judgeCacheKey(sessionId));
    if (!raw) return { ...EMPTY_REPORTS };
    const parsed = JSON.parse(raw);
    if (
      parsed &&
      typeof parsed === "object" &&
      "groundedness_score" in parsed &&
      !("cv" in parsed)
    ) {
      const allIssues = Array.isArray(parsed.issues) ? parsed.issues : [];
      return {
        cv: normalizeReport(
          {
            ...parsed,
            issues: allIssues.filter(
              (i: { target?: string }) => i.target === "cv"
            ),
          },
          "cv"
        ),
        cover_letter: normalizeReport(
          {
            ...parsed,
            issues: allIssues.filter(
              (i: { target?: string }) => i.target === "cover_letter"
            ),
          },
          "cover_letter"
        ),
      };
    }
    return {
      cv: normalizeReport(parsed?.cv, "cv"),
      cover_letter: normalizeReport(parsed?.cover_letter, "cover_letter"),
    };
  } catch {
    return { ...EMPTY_REPORTS };
  }
}

function writeLocalJudgeReports(sessionId: string, reports: JudgeReportsStore) {
  try {
    localStorage.setItem(judgeCacheKey(sessionId), JSON.stringify(reports));
  } catch {
    // Ignore storage quota errors
  }
}

function mergeJudgeReports(
  dbReports: JudgeReportsStore | undefined,
  localReports: JudgeReportsStore
): JudgeReportsStore {
  const dbCv = normalizeReport(dbReports?.cv, "cv");
  const dbCl = normalizeReport(dbReports?.cover_letter, "cover_letter");
  return {
    cv: dbCv ?? localReports.cv,
    cover_letter: dbCl ?? localReports.cover_letter,
  };
}

function syncSessionUrl(sessionId: string | null) {
  const url = new URL(window.location.href);
  if (sessionId) {
    url.searchParams.set("session", sessionId);
    localStorage.setItem(ACTIVE_SESSION_KEY, sessionId);
  } else {
    url.searchParams.delete("session");
    localStorage.removeItem(ACTIVE_SESSION_KEY);
  }
  window.history.replaceState({}, "", url.toString());
}

export function App() {
  const [darkMode, setDarkMode] = useState<boolean>(() => {
    return localStorage.getItem("cv-tailor-theme") === "dark";
  });

  // Client-side routing (/login, /register, /, /admin, /privacy)
  const [pathname, setPathname] = useState<string>(
    () => window.location.pathname || "/"
  );
  const [isOAuthCallback] = useState<boolean>(
    () => typeof window !== "undefined" && window.location.hash.includes("token=")
  );
  const [currentUser, setCurrentUser] = useState<UserPublic | null>(null);
  const [authLoading, setAuthLoading] = useState<boolean>(true);

  const [health, setHealth] = useState<HealthStatus | null>(null);
  const [session, setSession] = useState<SessionState | null>(null);
  const [history, setHistory] = useState<SessionSummary[]>([]);
  const [tutorialOpen, setTutorialOpen] = useState(false);
  const [exportModalOpen, setExportModalOpen] = useState(false);
  const [pipelineStage, setPipelineStage] = useState<
    null | "ingesting" | "retrieving" | "drafting"
  >(null);
  const [error, setError] = useState<string | null>(null);
  const [guardrailError, setGuardrailError] = useState<GuardrailViolation | null>(
    null
  );

  const [judgeReports, setJudgeReports] = useState<JudgeReportsStore>({
    ...EMPTY_REPORTS,
  });

  const [activeTab, setActiveTab] = useState<WorkspaceTab>("jd");
  const [focusedDiffIndex, setFocusedDiffIndex] = useState(0);
  const [inspected, setInspected] = useState<InspectedSource>(null);

  const navigate = useCallback((to: string, replace = false) => {
    if (replace) {
      window.history.replaceState({}, "", to);
    } else {
      window.history.pushState({}, "", to);
    }
    const nextPath = new URL(to, window.location.origin).pathname;
    setPathname(nextPath);
  }, []);

  useEffect(() => {
    const onPopState = () => setPathname(window.location.pathname || "/");
    window.addEventListener("popstate", onPopState);
    return () => window.removeEventListener("popstate", onPopState);
  }, []);

  useEffect(() => {
    const root = document.documentElement;
    if (darkMode) {
      root.classList.add("dark");
      localStorage.setItem("cv-tailor-theme", "dark");
    } else {
      root.classList.remove("dark");
      localStorage.setItem("cv-tailor-theme", "light");
    }
  }, [darkMode]);

  // Kiểm tra trạng thái đăng nhập khi khởi động
  useEffect(() => {
    let active = true;
    captureAuthTokenFromUrlHash();
    fetchHealth()
      .then((h) => active && setHealth(h))
      .catch(() => active && setHealth(null));

    fetchMe()
      .then((user) => {
        if (!active) return;
        setCurrentUser(user);
      })
      .catch(() => {
        if (!active) return;
        setCurrentUser(null);
      })
      .finally(() => {
        if (active) setAuthLoading(false);
      });

    return () => {
      active = false;
    };
  }, []);

  // Route guard
  useEffect(() => {
    if (authLoading) return;
    if (pathname === "/privacy") return;
    const isAuthRoute = pathname === "/login" || pathname === "/register";

    if (!currentUser && pathname !== "/" && !isAuthRoute) {
      navigate("/login", true);
      return;
    }
    if (currentUser && isAuthRoute) {
      navigate("/", true);
      return;
    }
    if (currentUser && pathname === "/admin" && currentUser.role !== "admin") {
      navigate("/", true);
    }
  }, [authLoading, currentUser, pathname, navigate]);

  const hydrateSession = useCallback((loaded: SessionState) => {
    setSession(loaded);
    syncSessionUrl(loaded.session_id);
    const localCached = readLocalJudgeReports(loaded.session_id);
    const merged = mergeJudgeReports(loaded.judge_reports, localCached);
    setJudgeReports(merged);
    writeLocalJudgeReports(loaded.session_id, merged);
  }, []);

  const updateJudgeReports = useCallback(
    (updater: (prev: JudgeReportsStore) => JudgeReportsStore) => {
      setJudgeReports((prev) => {
        const next = updater(prev);
        if (session?.session_id) {
          writeLocalJudgeReports(session.session_id, next);
        }
        return next;
      });
    },
    [session?.session_id]
  );

  const refreshHistory = useCallback(() => {
    if (!currentUser) return;
    fetchSessions(20)
      .then(setHistory)
      .catch(() => {});
  }, [currentUser]);

  // Sau khi đã đăng nhập: tải lịch sử riêng của user và khôi phục phiên gần nhất (nếu hợp lệ)
  useEffect(() => {
    if (!currentUser) return;
    refreshHistory();

    if (pathname !== "/") return;
    const urlSid = new URLSearchParams(window.location.search).get("session");
    const savedSid = urlSid || localStorage.getItem(ACTIVE_SESSION_KEY);
    if (savedSid && session?.session_id !== savedSid) {
      setJudgeReports(readLocalJudgeReports(savedSid));
      fetchSessionById(savedSid)
        .then((loaded) => {
          hydrateSession(loaded);
        })
        .catch(() => {
          syncSessionUrl(null);
          setJudgeReports({ ...EMPTY_REPORTS });
        });
    }
  }, [currentUser, pathname, refreshHistory, hydrateSession, session?.session_id]);

  const handleAuthenticated = (user: UserPublic) => {
    setCurrentUser(user);
    setSession(null);
    setHistory([]);
    setJudgeReports({ ...EMPTY_REPORTS });
    setError(null);
    navigate("/", true);
  };

  const handleLogout = async () => {
    try {
      await logoutUser();
    } catch {
      // Ignore logout network errors
    }
    setCurrentUser(null);
    setSession(null);
    setHistory([]);
    setJudgeReports({ ...EMPTY_REPORTS });
    setExportModalOpen(false);
    setTutorialOpen(false);
    localStorage.removeItem(ACTIVE_SESSION_KEY);
    navigate("/", true);
  };

  const factsById = useMemo(() => {
    const map: Record<string, CvFact> = {};
    for (const f of session?.cv_facts ?? []) map[f.fact_id] = f;
    return map;
  }, [session]);

  const reqsById = useMemo(() => {
    const map: Record<string, JdReq> = {};
    for (const r of session?.jd_reqs ?? []) map[r.req_id] = r;
    return map;
  }, [session]);

  const issuesByTarget = useMemo(() => {
    const map: Record<string, VerificationIssue[]> = {};
    for (const iss of session?.verification_report?.issues ?? []) {
      if (!map[iss.target_id]) map[iss.target_id] = [];
      map[iss.target_id].push(iss);
    }
    return map;
  }, [session]);

  const blockingErrorCount = useMemo(() => {
    if (!session?.verification_report) return 0;
    const acceptedDiffs = new Set(
      session.diffs
        .filter((d) => d.user_decision === "accepted")
        .map((d) => d.diff_id)
    );
    const acceptedBlocks = new Set(
      session.cover_letter_blocks
        .filter((b) => b.user_decision === "accepted")
        .map((b) => b.block_id)
    );
    return session.verification_report.issues.filter(
      (iss) =>
        iss.severity === "error" &&
        ((iss.target_type === "cv_diff" && acceptedDiffs.has(iss.target_id)) ||
          (iss.target_type === "cover_letter" &&
            acceptedBlocks.has(iss.target_id)))
    ).length;
  }, [session]);

  const handleAnalyzeSubmit = async (payload: {
    cvFile: File | null;
    cvText: string;
    jdFile: File | null;
    jdText: string;
    useLlmIngest: boolean;
    outputLanguage: OutputLanguage;
  }) => {
    setError(null);
    setGuardrailError(null);
    setPipelineStage("ingesting");
    try {
      let sessionId: string;
      if (!payload.cvFile && !payload.jdFile) {
        const pairState = await ingestPair(
          payload.cvText,
          payload.jdText,
          payload.useLlmIngest
        );
        sessionId = pairState.session_id;
      } else {
        const cvState = payload.cvFile
          ? await ingestCvFile(payload.cvFile, payload.useLlmIngest)
          : await ingestCvText(payload.cvText, payload.useLlmIngest);
        sessionId = cvState.session_id;

        setPipelineStage("retrieving");
        if (payload.jdFile) {
          await ingestJdFile(sessionId, payload.jdFile, payload.useLlmIngest);
        } else {
          await ingestJd(sessionId, payload.jdText, payload.useLlmIngest);
        }
      }

      setPipelineStage("drafting");
      const finalState = await runDraftAndVerify(
        sessionId,
        payload.outputLanguage
      );
      hydrateSession(finalState);
      refreshHistory();
      setActiveTab("jd");
      setFocusedDiffIndex(0);
      setInspected(null);
    } catch (err) {
      if (err instanceof GuardrailApiError) {
        setGuardrailError({
          error_code: err.error_code,
          field: err.field,
          message: err.message,
        });
      } else {
        setError(err instanceof Error ? err.message : String(err));
      }
    } finally {
      setPipelineStage(null);
    }
  };

  const handleSelectSession = async (sessionId: string) => {
    setError(null);
    if (pathname !== "/") {
      navigate(`/?session=${encodeURIComponent(sessionId)}`);
    }
    setJudgeReports(readLocalJudgeReports(sessionId));
    try {
      let loaded = await fetchSessionById(sessionId);
      if (
        loaded.cv_facts.length > 0 &&
        loaded.jd_reqs.length > 0 &&
        loaded.coverage.length === 0
      ) {
        setPipelineStage("drafting");
        loaded = await runDraftAndVerify(sessionId);
        setPipelineStage(null);
      }
      hydrateSession(loaded);
      setActiveTab("jd");
      setFocusedDiffIndex(0);
      setInspected(null);
      refreshHistory();
    } catch (err) {
      setPipelineStage(null);
      setError(err instanceof Error ? err.message : String(err));
    }
  };

  const handleDeleteSession = async (sessionId: string) => {
    try {
      await deleteSessionById(sessionId);
      localStorage.removeItem(judgeCacheKey(sessionId));
      if (session?.session_id === sessionId) {
        setSession(null);
        setJudgeReports({ ...EMPTY_REPORTS });
        syncSessionUrl(null);
      }
      refreshHistory();
    } catch (err) {
      setError(err instanceof Error ? err.message : String(err));
    }
  };

  const applyDecisionUpdate = useCallback(
    async (
      diffDecisions: Record<string, UserDecision>,
      clDecisions: Record<string, UserDecision>
    ) => {
      if (!session) return;
      const optimistic: SessionState = {
        ...session,
        diffs: session.diffs.map((d) =>
          diffDecisions[d.diff_id]
            ? { ...d, user_decision: diffDecisions[d.diff_id] }
            : d
        ),
        cover_letter_blocks: session.cover_letter_blocks.map((b) =>
          clDecisions[b.block_id]
            ? { ...b, user_decision: clDecisions[b.block_id] }
            : b
        ),
      };
      setSession(optimistic);

      if (
        Object.keys(diffDecisions).length > 0 ||
        Object.keys(clDecisions).length > 0
      ) {
        updateJudgeReports((prev) => ({
          cv:
            Object.keys(diffDecisions).length > 0 && prev.cv
              ? { ...prev.cv, stale: true }
              : prev.cv,
          cover_letter:
            Object.keys(clDecisions).length > 0 && prev.cover_letter
              ? { ...prev.cover_letter, stale: true }
              : prev.cover_letter,
        }));
      }

      try {
        const synced = await updateDecisions(
          session.session_id,
          diffDecisions,
          clDecisions
        );
        hydrateSession(synced);
        refreshHistory();
      } catch (err) {
        setError(err instanceof Error ? err.message : String(err));
      }
    },
    [session, refreshHistory, hydrateSession, updateJudgeReports]
  );

  // Phím tắt duyệt nhanh trong Tab Sửa CV
  useEffect(() => {
    if (
      !currentUser ||
      pathname !== "/" ||
      !session ||
      activeTab !== "diff" ||
      session.diffs.length === 0 ||
      tutorialOpen ||
      exportModalOpen
    ) {
      return;
    }
    const onKeyDown = (e: KeyboardEvent) => {
      const tag = (e.target as HTMLElement | null)?.tagName;
      if (tag === "INPUT" || tag === "TEXTAREA" || tag === "SELECT") return;
      if (e.metaKey || e.ctrlKey || e.altKey) return;

      const key = e.key.toLowerCase();
      if (key === "j") {
        e.preventDefault();
        setFocusedDiffIndex((i) => Math.min(session.diffs.length - 1, i + 1));
      } else if (key === "k") {
        e.preventDefault();
        setFocusedDiffIndex((i) => Math.max(0, i - 1));
      } else if (key === "a") {
        e.preventDefault();
        const current = session.diffs[focusedDiffIndex];
        if (current)
          applyDecisionUpdate({ [current.diff_id]: "accepted" }, {});
      } else if (key === "r") {
        e.preventDefault();
        const current = session.diffs[focusedDiffIndex];
        if (current)
          applyDecisionUpdate({ [current.diff_id]: "rejected" }, {});
      }
    };
    window.addEventListener("keydown", onKeyDown);
    return () => window.removeEventListener("keydown", onKeyDown);
  }, [
    currentUser,
    pathname,
    session,
    activeTab,
    focusedDiffIndex,
    tutorialOpen,
    exportModalOpen,
    applyDecisionUpdate,
  ]);

  const handleJumpToTarget = (targetId: string) => {
    const diffIdx =
      session?.diffs.findIndex((d) => d.diff_id === targetId) ?? -1;
    if (diffIdx >= 0) {
      setFocusedDiffIndex(diffIdx);
      setActiveTab("diff");
    } else {
      setActiveTab("cover");
    }
    requestAnimationFrame(() => {
      document
        .getElementById(`target-${targetId}`)
        ?.scrollIntoView({ behavior: "smooth", block: "center" });
    });
  };

  if (pathname === "/privacy") {
    return (
      <div className="min-h-screen bg-[#FAFAFA] px-4 py-12 text-zinc-900 dark:bg-zinc-950 dark:text-zinc-100">
        <div className="mx-auto max-w-2xl rounded-xl border border-zinc-200/80 bg-white p-8 dark:border-zinc-800 dark:bg-zinc-900">
          <h1 className="text-xl font-semibold tracking-tight">
            Chính sách quyền riêng tư — grounded-cv-jd-tailor
          </h1>
          <div className="mt-4 space-y-3 text-sm leading-relaxed text-zinc-600 dark:text-zinc-400">
            <p>
              Ứng dụng chỉ thu thập thông tin cơ bản (Tên, Email, Ảnh đại diện) khi bạn đăng
              nhập bằng Google OAuth hoặc Email/Mật khẩu để cô lập và lưu lịch sử phiên phân
              tích CV/JD riêng tư cho tài khoản của bạn.
            </p>
            <p>
              Nội dung CV và Job Description bạn tải lên chỉ được dùng để phân tích, tối ưu hóa
              và kiểm định trong chính phiên làm việc của bạn; người dùng khác không thể truy
              cập. Bạn có thể xóa bất kỳ phiên làm việc nào bất cứ lúc nào.
            </p>
          </div>
          <button
            type="button"
            onClick={() => navigate("/")}
            className="mt-6 rounded-lg bg-zinc-900 px-4 py-2 text-xs font-medium text-white hover:bg-zinc-800 dark:bg-zinc-100 dark:text-zinc-900"
          >
            Quay lại ứng dụng
          </button>
        </div>
      </div>
    );
  }

  if (authLoading) {
    return <AuthLoadingPage isOAuthCallback={isOAuthCallback} />;
  }

  if (!currentUser) {
    if (pathname === "/login" || pathname === "/register") {
      return (
        <AuthPage
          mode={pathname === "/register" ? "register" : "login"}
          darkMode={darkMode}
          onToggleDark={() => setDarkMode((v) => !v)}
          onNavigate={(to) => navigate(to)}
          onAuthenticated={handleAuthenticated}
        />
      );
    }
    return (
      <LandingPage
        darkMode={darkMode}
        onToggleDark={() => setDarkMode((v) => !v)}
        onNavigate={(to) => navigate(to)}
      />
    );
  }

  if (pathname === "/admin" && currentUser.role === "admin") {
    return (
      <AdminDashboard
        currentUser={currentUser}
        darkMode={darkMode}
        onToggleDark={() => setDarkMode((v) => !v)}
        onBackToApp={() => navigate("/")}
        onOpenSession={handleSelectSession}
      />
    );
  }

  const approvedDiffs =
    session?.diffs.filter((d) => d.user_decision === "accepted").length ?? 0;
  const approvedBlocks =
    session?.cover_letter_blocks.filter((b) => b.user_decision === "accepted")
      .length ?? 0;

  return (
    <div className="flex min-h-screen flex-col bg-[#FAFAFA] text-zinc-900 dark:bg-zinc-950 dark:text-zinc-100">
      <TopBar
        currentUser={currentUser}
        session={session}
        history={history}
        health={health}
        darkMode={darkMode}
        onToggleDark={() => setDarkMode((v) => !v)}
        onOpenTutorial={() => setTutorialOpen(true)}
        onOpenNewInput={() => {
          setSession(null);
          setJudgeReports({ ...EMPTY_REPORTS });
          syncSessionUrl(null);
          setInspected(null);
          setExportModalOpen(false);
          setError(null);
          refreshHistory();
        }}
        onOpenExportModal={() => setExportModalOpen(true)}
        onSelectSession={handleSelectSession}
        onDeleteSession={handleDeleteSession}
        onGoAdmin={() => navigate("/admin")}
        onLogout={handleLogout}
      />

      <TutorialModal
        open={tutorialOpen}
        onClose={() => setTutorialOpen(false)}
      />

      {session && (
        <ExportJudgeModal
          open={exportModalOpen}
          session={session}
          judgeReports={judgeReports}
          blockingErrorCount={blockingErrorCount}
          onClose={() => setExportModalOpen(false)}
          onGoToReviewTab={(tab) => setActiveTab(tab)}
          onUpdateJudgeReports={updateJudgeReports}
          onSessionUpdated={hydrateSession}
        />
      )}

      {error && session && (
        <div className="border-b border-rose-200 bg-rose-50 dark:border-rose-800/60 dark:bg-rose-950/50">
          <div className="mx-auto flex max-w-6xl items-center justify-between px-4 py-2.5 text-xs text-rose-700 sm:px-6 dark:text-rose-200">
            <span>{error}</span>
            <button
              type="button"
              onClick={() => setError(null)}
              className="font-medium underline"
            >
              Đóng
            </button>
          </div>
        </div>
      )}

      {pipelineStage ? (
        <PipelineSkeleton stage={pipelineStage} />
      ) : !session ? (
        <EmptyState
          onSubmit={handleAnalyzeSubmit}
          onOpenTutorial={() => setTutorialOpen(true)}
          history={history}
          onSelectSession={handleSelectSession}
          onDeleteSession={handleDeleteSession}
          error={error}
          guardrailError={guardrailError}
          onClearGuardrailError={() => setGuardrailError(null)}
          backendReachable={health !== null}
        />
      ) : (
        <>
          <nav
            aria-label="Các bước làm việc"
            className="sticky top-14 z-20 border-b border-zinc-200/70 bg-white/80 backdrop-blur-sm dark:border-zinc-800 dark:bg-zinc-900/80"
          >
            <div className="mx-auto flex max-w-6xl items-center gap-1 overflow-x-auto px-4 sm:px-6">
              {(
                [
                  {
                    id: "jd",
                    step: "01",
                    title: "Phân tích JD",
                    meta: `${session.jd_reqs.length} yêu cầu`,
                  },
                  {
                    id: "diff",
                    step: "02",
                    title: "Sửa CV",
                    meta: `${approvedDiffs}/${session.diffs.length} đã duyệt`,
                  },
                  {
                    id: "cover",
                    step: "03",
                    title: "Cover Letter",
                    meta: `${approvedBlocks}/${session.cover_letter_blocks.length} đã duyệt`,
                    hasAlert:
                      session.verification_report !== null &&
                      !session.verification_report.passed,
                  },
                ] as const
              ).map((tab) => {
                const isActive = activeTab === tab.id;
                return (
                  <button
                    key={tab.id}
                    type="button"
                    onClick={() => {
                      setActiveTab(tab.id);
                      setInspected(null);
                    }}
                    className={cn(
                      "group relative flex shrink-0 items-center gap-2.5 border-b-2 px-4 py-3 text-sm font-medium transition-colors",
                      isActive
                        ? "border-zinc-900 text-zinc-900 dark:border-zinc-100 dark:text-zinc-100"
                        : "border-transparent text-zinc-500 hover:text-zinc-800 dark:text-zinc-400 dark:hover:text-zinc-200"
                    )}
                  >
                    <span
                      className={cn(
                        "font-mono text-xs",
                        isActive
                          ? "font-semibold text-zinc-900 dark:text-zinc-100"
                          : "text-zinc-400 dark:text-zinc-600"
                      )}
                    >
                      {tab.step}
                    </span>
                    <span className="tracking-tight">{tab.title}</span>
                    <span
                      className={cn(
                        "rounded-md border px-2 py-0.5 font-mono text-[11px]",
                        isActive
                          ? "border-zinc-200/80 bg-zinc-100 text-zinc-800 dark:border-zinc-700 dark:bg-zinc-800 dark:text-zinc-200"
                          : "border-transparent bg-zinc-100/70 text-zinc-500 dark:bg-zinc-800/60 dark:text-zinc-400"
                      )}
                    >
                      {tab.meta}
                    </span>
                    {"hasAlert" in tab && tab.hasAlert && (
                      <span
                        className="h-1.5 w-1.5 rounded-full bg-rose-500"
                        title="Bộ kiểm chứng phát hiện lỗi cần xử lý"
                      />
                    )}
                  </button>
                );
              })}
            </div>
          </nav>

          <main className="mx-auto w-full max-w-6xl flex-1 px-4 py-9 sm:px-6">
            {activeTab === "jd" && (
              <JdRequirementsColumn
                jdReqs={session.jd_reqs}
                coverage={session.coverage}
                factsById={factsById}
                reqsById={reqsById}
                inspected={inspected}
                onInspect={setInspected}
              />
            )}

            {activeTab === "diff" && (
              <CvDiffColumn
                diffs={session.diffs}
                factsById={factsById}
                reqsById={reqsById}
                report={session.verification_report}
                issuesByTarget={issuesByTarget}
                focusedDiffIndex={focusedDiffIndex}
                onFocusDiff={setFocusedDiffIndex}
                inspected={inspected}
                onInspect={setInspected}
                onDecideDiff={(diffId, decision) =>
                  applyDecisionUpdate({ [diffId]: decision }, {})
                }
                onDecideAllDiffs={(decision) => {
                  const all: Record<string, UserDecision> = {};
                  for (const d of session.diffs) all[d.diff_id] = decision;
                  applyDecisionUpdate(all, {});
                }}
                onJumpToTarget={handleJumpToTarget}
              />
            )}

            {activeTab === "cover" && (
              <CoverLetterColumn
                blocks={session.cover_letter_blocks}
                report={session.verification_report}
                factsById={factsById}
                reqsById={reqsById}
                issuesByTarget={issuesByTarget}
                inspected={inspected}
                onInspect={setInspected}
                onDecideBlock={(blockId, decision) =>
                  applyDecisionUpdate({}, { [blockId]: decision })
                }
                onDecideAllBlocks={(decision) => {
                  const all: Record<string, UserDecision> = {};
                  for (const b of session.cover_letter_blocks)
                    all[b.block_id] = decision;
                  applyDecisionUpdate({}, all);
                }}
                onJumpToTarget={handleJumpToTarget}
              />
            )}
          </main>
        </>
      )}
    </div>
  );
}

export default App;
