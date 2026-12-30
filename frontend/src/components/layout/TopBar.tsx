import { useEffect, useRef, useState } from "react";
import {
  BookOpen,
  ChevronDown,
  Clock,
  Download,
  FilePlus2,
  History,
  Info,
  LogOut,
  Moon,
  Shield,
  Sun,
  Trash2,
} from "lucide-react";
import { Badge } from "@/components/ui/Badge";
import { Button } from "@/components/ui/Button";
import { cn } from "@/lib/utils";
import type {
  HealthStatus,
  SessionState,
  SessionSummary,
  UserPublic,
} from "@/types/api";

interface TopBarProps {
  currentUser: UserPublic;
  session: SessionState | null;
  history: SessionSummary[];
  health: HealthStatus | null;
  darkMode: boolean;
  onToggleDark: () => void;
  onOpenTutorial: () => void;
  onOpenNewInput: () => void;
  onOpenExportModal: () => void;
  onSelectSession: (sessionId: string) => void;
  onDeleteSession: (sessionId: string) => void;
  onGoAdmin: () => void;
  onLogout: () => void;
}

function formatTimeVi(iso: string): string {
  if (!iso) return "";
  try {
    return new Date(iso).toLocaleString("vi-VN", {
      day: "2-digit",
      month: "2-digit",
      hour: "2-digit",
      minute: "2-digit",
    });
  } catch {
    return "";
  }
}

function getInitials(name: string): string {
  const parts = name.trim().split(/\s+/).filter(Boolean);
  if (parts.length === 0) return "U";
  if (parts.length === 1) return parts[0].slice(0, 2).toUpperCase();
  return (parts[0][0] + parts[parts.length - 1][0]).toUpperCase();
}

export function TopBar({
  currentUser,
  session,
  history,
  health,
  darkMode,
  onToggleDark,
  onOpenTutorial,
  onOpenNewInput,
  onOpenExportModal,
  onSelectSession,
  onDeleteSession,
  onGoAdmin,
  onLogout,
}: TopBarProps) {
  const [infoOpen, setInfoOpen] = useState(false);
  const [historyOpen, setHistoryOpen] = useState(false);
  const [userMenuOpen, setUserMenuOpen] = useState(false);
  const infoRef = useRef<HTMLDivElement>(null);
  const historyRef = useRef<HTMLDivElement>(null);
  const userRef = useRef<HTMLDivElement>(null);

  useEffect(() => {
    if (!infoOpen && !historyOpen && !userMenuOpen) return;
    const onDown = (e: MouseEvent) => {
      if (infoRef.current && !infoRef.current.contains(e.target as Node)) {
        setInfoOpen(false);
      }
      if (historyRef.current && !historyRef.current.contains(e.target as Node)) {
        setHistoryOpen(false);
      }
      if (userRef.current && !userRef.current.contains(e.target as Node)) {
        setUserMenuOpen(false);
      }
    };
    document.addEventListener("mousedown", onDown);
    return () => document.removeEventListener("mousedown", onDown);
  }, [infoOpen, historyOpen, userMenuOpen]);

  return (
    <header className="sticky top-0 z-30 border-b border-zinc-200/70 bg-white/80 backdrop-blur-sm dark:border-zinc-800 dark:bg-zinc-900/80">
      <div className="mx-auto flex h-14 max-w-6xl items-center justify-between px-4 sm:px-6">
        {/* Trái: Logo + thông số kỹ thuật ẩn trong icon (i) */}
        <div className="flex min-w-0 items-center gap-2.5">
          <div className="flex items-center gap-2.5">
            <div className="flex h-7 w-7 items-center justify-center rounded-lg bg-zinc-900 font-mono text-xs font-semibold text-white dark:bg-zinc-100 dark:text-zinc-900">
              G
            </div>
            <span className="text-sm font-semibold tracking-tight text-zinc-900 dark:text-zinc-100">
              grounded-cv-jd-tailor
            </span>
          </div>

          {(session || health) && (
            <div ref={infoRef} className="relative">
              <button
                type="button"
                onClick={() => setInfoOpen((v) => !v)}
                aria-label="Thông tin kỹ thuật phiên"
                title="Thông tin phiên & cấu hình hệ thống"
                className="flex h-7 w-7 items-center justify-center rounded-lg text-zinc-400 transition-colors hover:bg-zinc-100 hover:text-zinc-900 dark:hover:bg-zinc-800 dark:hover:text-zinc-100"
              >
                <Info className="h-4 w-4" strokeWidth={1.75} />
              </button>

              {infoOpen && (
                <div className="absolute left-0 top-full z-40 mt-2 w-64 rounded-xl border border-zinc-200/80 bg-white p-4 text-xs shadow-xs dark:border-zinc-800 dark:bg-zinc-900">
                  <div className="mb-2 font-semibold text-zinc-900 dark:text-zinc-100">
                    Thông tin hệ thống
                  </div>
                  <dl className="space-y-1.5 text-zinc-600 dark:text-zinc-400">
                    {session && (
                      <div className="flex items-center justify-between gap-2">
                        <dt>Mã phiên</dt>
                        <dd className="font-mono text-[11px] text-zinc-800 dark:text-zinc-200">
                          {session.session_id}
                        </dd>
                      </div>
                    )}
                    {session?.target_role && (
                      <div className="flex items-center justify-between gap-2">
                        <dt>Vị trí</dt>
                        <dd className="truncate text-right text-zinc-800 dark:text-zinc-200">
                          {session.target_role}
                        </dd>
                      </div>
                    )}
                    {health && (
                      <>
                        <div className="flex items-center justify-between gap-2">
                          <dt>Lưu trữ &amp; RAG</dt>
                          <dd className="font-mono text-[11px] text-zinc-800 dark:text-zinc-200">
                            {health.storage_backend}
                          </dd>
                        </div>
                        <div className="flex items-center justify-between gap-2">
                          <dt>LLM</dt>
                          <dd className="font-mono text-[11px] text-zinc-800 dark:text-zinc-200">
                            {health.llm_provider}
                          </dd>
                        </div>
                        <div className="flex items-center justify-between gap-2">
                          <dt>Embedding</dt>
                          <dd className="font-mono text-[11px] text-zinc-800 dark:text-zinc-200">
                            {health.embedding_provider}
                          </dd>
                        </div>
                      </>
                    )}
                  </dl>
                </div>
              )}
            </div>
          )}
        </div>

        {/* Phải: Lịch sử, Hướng dẫn, Nhập mới, Xuất file, Theme, User Avatar Menu */}
        <div className="flex items-center gap-2">
          <div ref={historyRef} className="relative">
            <Button
              variant="ghost"
              size="sm"
              onClick={() => setHistoryOpen((v) => !v)}
            >
              <History className="h-4 w-4" strokeWidth={1.75} />
              <span className="hidden md:inline">
                Lịch sử{history.length > 0 ? ` (${history.length})` : ""}
              </span>
            </Button>

            {historyOpen && (
              <div className="absolute right-0 top-full z-40 mt-2 w-80 rounded-xl border border-zinc-200/80 bg-white p-2 shadow-xs dark:border-zinc-800 dark:bg-zinc-900">
                <div className="flex items-center justify-between px-2.5 py-2">
                  <span className="text-xs font-semibold tracking-tight text-zinc-900 dark:text-zinc-100">
                    Lịch sử của bạn
                  </span>
                  <span className="font-mono text-[11px] text-zinc-400">
                    {history.length} phiên
                  </span>
                </div>

                {history.length === 0 ? (
                  <p className="px-2.5 py-4 text-center text-xs text-zinc-500">
                    Chưa có phiên nào được lưu.
                  </p>
                ) : (
                  <div className="max-h-80 divide-y divide-zinc-100 overflow-y-auto dark:divide-zinc-800/80">
                    {history.map((item) => {
                      const isCurrent = session?.session_id === item.session_id;
                      return (
                        <div
                          key={item.session_id}
                          className={cn(
                            "group flex items-start justify-between gap-2 px-2.5 py-2.5 transition-colors first:rounded-t-lg last:rounded-b-lg",
                            isCurrent
                              ? "bg-zinc-100/90 dark:bg-zinc-800/80"
                              : "hover:bg-zinc-50 dark:hover:bg-zinc-800/50"
                          )}
                        >
                          <button
                            type="button"
                            onClick={() => {
                              setHistoryOpen(false);
                              onSelectSession(item.session_id);
                            }}
                            className="min-w-0 flex-1 text-left"
                          >
                            <div className="truncate text-xs font-medium text-zinc-900 dark:text-zinc-100">
                              {item.target_role || item.candidate_name}
                              {item.company_name ? ` · ${item.company_name}` : ""}
                            </div>
                            <div className="mt-0.5 flex flex-wrap items-center gap-x-2 text-[11px] text-zinc-500 dark:text-zinc-400">
                              <span className="font-mono">
                                {item.accepted_diffs_count}/{item.diffs_count} CV
                              </span>
                              <span>·</span>
                              <span className="inline-flex items-center gap-0.5">
                                <Clock className="h-2.5 w-2.5" />
                                {formatTimeVi(item.updated_at)}
                              </span>
                            </div>
                          </button>

                          <button
                            type="button"
                            onClick={(e) => {
                              e.stopPropagation();
                              onDeleteSession(item.session_id);
                            }}
                            title="Xóa phiên này"
                            className="rounded p-1 text-zinc-400 opacity-0 transition-opacity hover:bg-rose-50 hover:text-rose-600 group-hover:opacity-100 dark:hover:bg-rose-950/50 dark:hover:text-rose-400"
                          >
                            <Trash2 className="h-3.5 w-3.5" />
                          </button>
                        </div>
                      );
                    })}
                  </div>
                )}
              </div>
            )}
          </div>

          <Button variant="ghost" size="sm" onClick={onOpenTutorial}>
            <BookOpen className="h-4 w-4" strokeWidth={1.75} />
            <span className="hidden lg:inline">Hướng dẫn</span>
          </Button>

          {session && (
            <Button variant="secondary" size="sm" onClick={onOpenNewInput}>
              <FilePlus2 className="h-4 w-4" strokeWidth={1.75} />
              <span className="hidden sm:inline">Nhập CV/JD mới</span>
            </Button>
          )}

          {session && (
            <Button variant="primary" size="sm" onClick={onOpenExportModal}>
              <Download className="h-4 w-4" strokeWidth={1.75} />
              <span>Chấm điểm &amp; Xuất</span>
            </Button>
          )}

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

          {/* Avatar + Tên User Dropdown */}
          <div ref={userRef} className="relative pl-1">
            <button
              type="button"
              onClick={() => setUserMenuOpen((v) => !v)}
              className="flex h-8 items-center gap-2 rounded-lg border border-zinc-200/80 bg-white pl-1.5 pr-2 text-xs font-medium text-zinc-700 transition-colors hover:border-zinc-300 hover:bg-zinc-50 dark:border-zinc-800 dark:bg-zinc-900 dark:text-zinc-200 dark:hover:bg-zinc-800"
            >
              {currentUser.avatar_url ? (
                <img
                  src={currentUser.avatar_url}
                  alt={currentUser.name}
                  className="h-5 w-5 rounded-full object-cover"
                />
              ) : (
                <div className="flex h-5 w-5 items-center justify-center rounded-full bg-zinc-900 font-mono text-[10px] font-semibold text-white dark:bg-zinc-100 dark:text-zinc-900">
                  {getInitials(currentUser.name)}
                </div>
              )}
              <span className="hidden max-w-[110px] truncate sm:inline">
                {currentUser.name}
              </span>
              <ChevronDown className="h-3.5 w-3.5 text-zinc-400" strokeWidth={1.75} />
            </button>

            {userMenuOpen && (
              <div className="absolute right-0 top-full z-40 mt-2 w-60 rounded-xl border border-zinc-200/80 bg-white p-1.5 shadow-xs dark:border-zinc-800 dark:bg-zinc-900">
                <div className="border-b border-zinc-100 px-2.5 py-2 dark:border-zinc-800">
                  <div className="flex items-center justify-between gap-2">
                    <span className="truncate text-xs font-semibold text-zinc-900 dark:text-zinc-100">
                      {currentUser.name}
                    </span>
                    <Badge tone="neutral" mono>
                      {currentUser.role}
                    </Badge>
                  </div>
                  <p className="mt-0.5 truncate text-[11px] text-zinc-500">
                    {currentUser.email}
                  </p>
                </div>

                <div className="mt-1 space-y-0.5">
                  {currentUser.role === "admin" && (
                    <button
                      type="button"
                      onClick={() => {
                        setUserMenuOpen(false);
                        onGoAdmin();
                      }}
                      className="flex w-full items-center gap-2 rounded-lg px-2.5 py-2 text-left text-xs font-medium text-zinc-700 transition-colors hover:bg-zinc-100 hover:text-zinc-900 dark:text-zinc-300 dark:hover:bg-zinc-800 dark:hover:text-zinc-100"
                    >
                      <Shield className="h-4 w-4 text-zinc-500" strokeWidth={1.75} />
                      Quản trị (Admin)
                    </button>
                  )}

                  <button
                    type="button"
                    onClick={() => {
                      setUserMenuOpen(false);
                      onLogout();
                    }}
                    className="flex w-full items-center gap-2 rounded-lg px-2.5 py-2 text-left text-xs font-medium text-rose-600 transition-colors hover:bg-rose-50 dark:text-rose-400 dark:hover:bg-rose-950/40"
                  >
                    <LogOut className="h-4 w-4" strokeWidth={1.75} />
                    Đăng xuất
                  </button>
                </div>
              </div>
            )}
          </div>
        </div>
      </div>
    </header>
  );
}
