import { useCallback, useEffect, useMemo, useState } from "react";
import {
  Activity,
  ArrowLeft,
  BarChart3,
  ChevronLeft,
  ChevronRight,
  Cpu,
  DollarSign,
  ExternalLink,
  FileText,
  Lock,
  Moon,
  RefreshCw,
  Search,
  Shield,
  Sparkles,
  Sun,
  Trash2,
  Unlock,
  Users,
  type LucideIcon,
} from "lucide-react";
import { Badge } from "@/components/ui/Badge";
import { Button } from "@/components/ui/Button";
import {
  deleteAdminSession,
  fetchAdminOverview,
  fetchAdminSessions,
  fetchAdminUsage,
  fetchAdminUsers,
  updateAdminUser,
} from "@/lib/api";
import { cn } from "@/lib/utils";
import type {
  AdminOverviewResponse,
  AdminSessionItem,
  AdminUsageResponse,
  AdminUserItem,
  UserPublic,
} from "@/types/api";

interface AdminDashboardProps {
  currentUser: UserPublic;
  darkMode: boolean;
  onToggleDark: () => void;
  onBackToApp: () => void;
  onOpenSession: (sessionId: string) => void;
}

type AdminTab = "overview" | "users" | "sessions" | "usage";
type UsageRange = "7d" | "30d" | "all";
type ChartMetric = "tokens" | "cost";

const ENDPOINT_LABELS: Record<string, string> = {
  parse_cv: "Phân tích CV",
  parse_jd: "Phân tích JD",
  coverage: "Đối chiếu Coverage",
  tailor_cv: "Tối ưu CV",
  cover_letter: "Viết Cover Letter",
  verify: "Kiểm chứng",
  judge_cv: "Judge CV",
  judge_cover_letter: "Judge Cover Letter",
  refine_from_judge: "AI sửa theo Judge",
  translate_document: "Dịch CV / Cover Letter",
  embedding: "Embedding",
};

function formatDateTime(iso: string | null): string {
  if (!iso) return "—";
  try {
    return new Date(iso).toLocaleString("vi-VN", {
      day: "2-digit",
      month: "2-digit",
      year: "numeric",
      hour: "2-digit",
      minute: "2-digit",
    });
  } catch {
    return iso;
  }
}

function formatShortDate(ymd: string): string {
  const parts = ymd.split("-");
  if (parts.length === 3) return `${parts[2]}/${parts[1]}`;
  return ymd;
}

function formatNumber(n: number): string {
  return new Intl.NumberFormat("vi-VN").format(Math.round(n));
}

function formatUsd(cost: number): string {
  if (cost === 0) return "$0.00";
  if (cost < 0.01) return `$${cost.toFixed(5)}`;
  if (cost < 1) return `$${cost.toFixed(4)}`;
  return `$${cost.toFixed(2)}`;
}

function getInitials(name: string): string {
  const parts = name.trim().split(/\s+/).filter(Boolean);
  if (parts.length === 0) return "U";
  if (parts.length === 1) return parts[0].slice(0, 2).toUpperCase();
  return (parts[0][0] + parts[parts.length - 1][0]).toUpperCase();
}

export function AdminDashboard({
  currentUser,
  darkMode,
  onToggleDark,
  onBackToApp,
  onOpenSession,
}: AdminDashboardProps) {
  const [activeTab, setActiveTab] = useState<AdminTab>("overview");
  const [error, setError] = useState<string | null>(null);

  // Overview state
  const [overview, setOverview] = useState<AdminOverviewResponse | null>(null);
  const [overviewLoading, setOverviewLoading] = useState(false);

  // Users state
  const [users, setUsers] = useState<AdminUserItem[]>([]);
  const [userSearch, setUserSearch] = useState("");
  const [usersLoading, setUsersLoading] = useState(false);
  const [busyUserId, setBusyUserId] = useState<string | null>(null);

  // Sessions state
  const [sessions, setSessions] = useState<AdminSessionItem[]>([]);
  const [sessionUserFilter, setSessionUserFilter] = useState("");
  const [sessionsLoading, setSessionsLoading] = useState(false);

  // Usage state
  const [usage, setUsage] = useState<AdminUsageResponse | null>(null);
  const [usageRange, setUsageRange] = useState<UsageRange>("30d");
  const [usageUserFilter, setUsageUserFilter] = useState("");
  const [usageModelFilter, setUsageModelFilter] = useState("");
  const [usagePage, setUsagePage] = useState(1);
  const [usageLoading, setUsageLoading] = useState(false);
  const [chartMetric, setChartMetric] = useState<ChartMetric>("tokens");

  const loadOverview = useCallback(async () => {
    setOverviewLoading(true);
    setError(null);
    try {
      const data = await fetchAdminOverview();
      setOverview(data);
    } catch (err) {
      setError(err instanceof Error ? err.message : String(err));
    } finally {
      setOverviewLoading(false);
    }
  }, []);

  const loadUsers = useCallback(async (q = "") => {
    setUsersLoading(true);
    setError(null);
    try {
      const data = await fetchAdminUsers(q);
      setUsers(data);
    } catch (err) {
      setError(err instanceof Error ? err.message : String(err));
    } finally {
      setUsersLoading(false);
    }
  }, []);

  const loadSessions = useCallback(async (userId = "") => {
    setSessionsLoading(true);
    setError(null);
    try {
      const data = await fetchAdminSessions(userId);
      setSessions(data);
    } catch (err) {
      setError(err instanceof Error ? err.message : String(err));
    } finally {
      setSessionsLoading(false);
    }
  }, []);

  const loadUsage = useCallback(async () => {
    setUsageLoading(true);
    setError(null);
    try {
      const data = await fetchAdminUsage({
        range: usageRange,
        user_id: usageUserFilter || undefined,
        model: usageModelFilter || undefined,
        page: usagePage,
        page_size: 15,
      });
      setUsage(data);
    } catch (err) {
      setError(err instanceof Error ? err.message : String(err));
    } finally {
      setUsageLoading(false);
    }
  }, [usageRange, usageUserFilter, usageModelFilter, usagePage]);

  // Initial load users for filter dropdowns + active tab data
  useEffect(() => {
    fetchAdminUsers("").then(setUsers).catch(() => {});
  }, []);

  useEffect(() => {
    if (activeTab === "overview") loadOverview();
    if (activeTab === "users") loadUsers(userSearch);
    if (activeTab === "sessions") loadSessions(sessionUserFilter);
    if (activeTab === "usage") loadUsage();
  }, [
    activeTab,
    loadOverview,
    loadUsers,
    loadSessions,
    loadUsage,
    userSearch,
    sessionUserFilter,
  ]);

  const handleToggleUserActive = async (u: AdminUserItem) => {
    setBusyUserId(u.id);
    setError(null);
    try {
      await updateAdminUser(u.id, { is_active: !u.is_active });
      await loadUsers(userSearch);
    } catch (err) {
      setError(err instanceof Error ? err.message : String(err));
    } finally {
      setBusyUserId(null);
    }
  };

  const handleChangeUserRole = async (
    u: AdminUserItem,
    role: "user" | "admin"
  ) => {
    setBusyUserId(u.id);
    setError(null);
    try {
      await updateAdminUser(u.id, { role });
      await loadUsers(userSearch);
    } catch (err) {
      setError(err instanceof Error ? err.message : String(err));
    } finally {
      setBusyUserId(null);
    }
  };

  const handleDeleteSession = async (sessionId: string) => {
    if (!window.confirm("Bạn có chắc muốn xóa phiên làm việc này?")) return;
    setError(null);
    try {
      await deleteAdminSession(sessionId);
      await loadSessions(sessionUserFilter);
      if (overview) loadOverview();
    } catch (err) {
      setError(err instanceof Error ? err.message : String(err));
    }
  };

  const handleRefreshActive = () => {
    if (activeTab === "overview") loadOverview();
    else if (activeTab === "users") loadUsers(userSearch);
    else if (activeTab === "sessions") loadSessions(sessionUserFilter);
    else loadUsage();
  };

  const maxDailyValue = useMemo(() => {
    if (!usage || usage.daily_series.length === 0) return 1;
    const maxVal = Math.max(
      ...usage.daily_series.map((d) =>
        chartMetric === "tokens" ? d.tokens : d.cost_usd
      )
    );
    return maxVal > 0 ? maxVal : 1;
  }, [usage, chartMetric]);

  const totalPages = usage
    ? Math.max(1, Math.ceil(usage.total_logs / usage.page_size))
    : 1;

  return (
    <div className="flex min-h-screen flex-col bg-[#FAFAFA] text-zinc-900 dark:bg-zinc-950 dark:text-zinc-100">
      {/* Header */}
      <header className="sticky top-0 z-30 border-b border-zinc-200/70 bg-white/80 backdrop-blur-sm dark:border-zinc-800 dark:bg-zinc-900/80">
        <div className="mx-auto flex h-14 max-w-6xl items-center justify-between px-4 sm:px-6">
          <div className="flex items-center gap-3">
            <Button variant="secondary" size="sm" onClick={onBackToApp}>
              <ArrowLeft className="h-4 w-4" strokeWidth={1.75} />
              <span>Quay lại ứng dụng</span>
            </Button>
            <div className="h-4 w-px bg-zinc-200 dark:bg-zinc-800" />
            <div className="flex items-center gap-2">
              <div className="flex h-7 w-7 items-center justify-center rounded-lg bg-zinc-900 text-white dark:bg-zinc-100 dark:text-zinc-900">
                <Shield className="h-3.5 w-3.5" strokeWidth={1.75} />
              </div>
              <span className="text-sm font-semibold tracking-tight">
                Quản trị hệ thống
              </span>
            </div>
          </div>

          <div className="flex items-center gap-2">
            <Button variant="ghost" size="sm" onClick={handleRefreshActive}>
              <RefreshCw className="h-4 w-4" strokeWidth={1.75} />
              <span className="hidden sm:inline">Làm mới</span>
            </Button>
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
          </div>
        </div>
      </header>

      {/* 4 Tabs Navigation */}
      <nav className="sticky top-14 z-20 border-b border-zinc-200/70 bg-white/80 backdrop-blur-sm dark:border-zinc-800 dark:bg-zinc-900/80">
        <div className="mx-auto flex max-w-6xl items-center gap-1 overflow-x-auto px-4 sm:px-6">
          {(
            [
              { id: "overview", label: "Tổng quan", icon: Activity },
              { id: "users", label: "Quản lý người dùng", icon: Users },
              { id: "sessions", label: "Quản lý phiên", icon: FileText },
              { id: "usage", label: "API Usage & Chi phí", icon: BarChart3 },
            ] as const
          ).map((tab) => {
            const Icon = tab.icon;
            const active = activeTab === tab.id;
            return (
              <button
                key={tab.id}
                type="button"
                onClick={() => setActiveTab(tab.id)}
                className={cn(
                  "flex shrink-0 items-center gap-2 border-b-2 px-4 py-3 text-sm font-medium transition-colors",
                  active
                    ? "border-zinc-900 text-zinc-900 dark:border-zinc-100 dark:text-zinc-100"
                    : "border-transparent text-zinc-500 hover:text-zinc-900 dark:text-zinc-400 dark:hover:text-zinc-200"
                )}
              >
                <Icon className="h-4 w-4" strokeWidth={1.75} />
                <span className="tracking-tight">{tab.label}</span>
              </button>
            );
          })}
        </div>
      </nav>

      {/* Main Content */}
      <main className="mx-auto w-full max-w-6xl flex-1 px-4 py-8 sm:px-6">
        {error && (
          <div className="mb-5 flex items-center justify-between rounded-md border border-rose-200 bg-rose-50 px-4 py-2.5 text-xs text-rose-700 dark:border-rose-900 dark:bg-rose-950/40 dark:text-rose-300">
            <span>{error}</span>
            <button
              type="button"
              onClick={() => setError(null)}
              className="font-medium underline"
            >
              Đóng
            </button>
          </div>
        )}

        {/* TAB 1: TỔNG QUAN */}
        {activeTab === "overview" && (
          <div className="space-y-6">
            <div className="grid grid-cols-1 gap-4 sm:grid-cols-2 lg:grid-cols-4">
              <KpiCard
                icon={Users}
                label="Tổng số người dùng"
                value={overview ? formatNumber(overview.total_users) : "—"}
                sub={
                  overview
                    ? `${overview.active_users} tài khoản đang hoạt động`
                    : "Đang tải..."
                }
              />
              <KpiCard
                icon={FileText}
                label="Tổng số phiên CV/JD"
                value={overview ? formatNumber(overview.total_sessions) : "—"}
                sub="Tất cả phiên trong hệ thống"
              />
              <KpiCard
                icon={Sparkles}
                label="Lượt chạy LLM Judge"
                value={overview ? formatNumber(overview.total_judge_runs) : "—"}
                sub={
                  overview
                    ? `${formatNumber(overview.total_api_requests)} tổng lượt gọi API`
                    : ""
                }
              />
              <KpiCard
                icon={DollarSign}
                label="Chi phí API ước tính"
                value={overview ? formatUsd(overview.total_cost_usd) : "—"}
                sub={
                  overview
                    ? `${formatNumber(overview.total_tokens)} tokens đã dùng`
                    : ""
                }
              />
            </div>

            <div className="grid grid-cols-1 gap-6 lg:grid-cols-2">
              {/* Phiên làm việc gần đây */}
              <section className="overflow-hidden rounded-xl border border-zinc-200/80 bg-white dark:border-zinc-800 dark:bg-zinc-900">
                <div className="flex items-center justify-between border-b border-zinc-100 px-5 py-3.5 dark:border-zinc-800">
                  <h2 className="text-sm font-semibold tracking-tight">Phiên làm việc gần đây</h2>
                  <button
                    type="button"
                    onClick={() => setActiveTab("sessions")}
                    className="text-xs font-medium text-zinc-500 hover:text-zinc-900 dark:hover:text-zinc-100"
                  >
                    Xem tất cả →
                  </button>
                </div>
                <div className="divide-y divide-zinc-100 dark:divide-zinc-800/80">
                  {overviewLoading && !overview ? (
                    <p className="p-4 text-xs text-zinc-400">Đang tải...</p>
                  ) : !overview || overview.recent_sessions.length === 0 ? (
                    <p className="p-4 text-xs text-zinc-500">Chưa có phiên nào.</p>
                  ) : (
                    overview.recent_sessions.map((s) => (
                      <div
                        key={s.session_id}
                        className="flex items-center justify-between gap-3 px-4 py-3 text-xs"
                      >
                        <div className="min-w-0">
                          <div className="truncate font-medium text-zinc-900 dark:text-zinc-100">
                            {s.target_role || s.candidate_name || s.session_id}
                          </div>
                          <div className="mt-0.5 truncate text-[11px] text-zinc-500">
                            {s.owner_name} ({s.owner_email}) ·{" "}
                            {formatDateTime(s.updated_at)}
                          </div>
                        </div>
                        <div className="flex shrink-0 items-center gap-2">
                          {s.cv_judge_score !== null && (
                            <Badge tone="accent" mono>
                              CV {s.cv_judge_score.toFixed(1)}
                            </Badge>
                          )}
                          <Button
                            variant="ghost"
                            size="xs"
                            onClick={() => onOpenSession(s.session_id)}
                          >
                            Xem
                          </Button>
                        </div>
                      </div>
                    ))
                  )}
                </div>
              </section>

              {/* Hoạt động LLM API gần đây */}
              <section className="overflow-hidden rounded-xl border border-zinc-200/80 bg-white dark:border-zinc-800 dark:bg-zinc-900">
                <div className="flex items-center justify-between border-b border-zinc-100 px-5 py-3.5 dark:border-zinc-800">
                  <h2 className="text-sm font-semibold tracking-tight">Hoạt động LLM API gần đây</h2>
                  <button
                    type="button"
                    onClick={() => setActiveTab("usage")}
                    className="text-xs font-medium text-zinc-500 hover:text-zinc-900 dark:hover:text-zinc-100"
                  >
                    Chi tiết Usage →
                  </button>
                </div>
                <div className="divide-y divide-zinc-100 dark:divide-zinc-800/80">
                  {overviewLoading && !overview ? (
                    <p className="p-4 text-xs text-zinc-400">Đang tải...</p>
                  ) : !overview || overview.recent_logs.length === 0 ? (
                    <p className="p-4 text-xs text-zinc-500">Chưa có log API nào.</p>
                  ) : (
                    overview.recent_logs.slice(0, 8).map((log) => (
                      <div
                        key={log.id}
                        className="flex items-center justify-between gap-3 px-4 py-2.5 text-xs"
                      >
                        <div className="min-w-0">
                          <div className="flex items-center gap-2">
                            <span className="font-medium text-zinc-900 dark:text-zinc-100">
                              {ENDPOINT_LABELS[log.endpoint] || log.endpoint}
                            </span>
                            <Badge tone="neutral" mono>
                              {log.model}
                            </Badge>
                          </div>
                          <div className="mt-0.5 truncate text-[11px] text-zinc-500">
                            {log.user_email || "Hệ thống"} ·{" "}
                            {formatDateTime(log.created_at)}
                          </div>
                        </div>
                        <div className="shrink-0 text-right font-mono text-[11px]">
                          <div className="text-zinc-800 dark:text-zinc-200">
                            {formatNumber(log.total_tokens)} tok
                          </div>
                          <div className="text-zinc-500">
                            {formatUsd(log.estimated_cost_usd)} ·{" "}
                            {log.status === "success" ? (
                              <span className="text-emerald-600 dark:text-emerald-400">
                                {log.latency_ms}ms
                              </span>
                            ) : (
                              <span className="text-rose-600 dark:text-rose-400">
                                lỗi
                              </span>
                            )}
                          </div>
                        </div>
                      </div>
                    ))
                  )}
                </div>
              </section>
            </div>
          </div>
        )}

        {/* TAB 2: QUẢN LÝ NGƯỜI DÙNG */}
        {activeTab === "users" && (
          <div className="space-y-4">
            <div className="flex flex-wrap items-center justify-between gap-3">
              <div className="relative w-full max-w-sm">
                <Search className="pointer-events-none absolute left-3 top-1/2 h-4 w-4 -translate-y-1/2 text-zinc-400" />
                <input
                  type="text"
                  value={userSearch}
                  onChange={(e) => setUserSearch(e.target.value)}
                  placeholder="Tìm theo tên hoặc email..."
                  className="h-9 w-full rounded-lg border border-zinc-200/80 bg-white pl-9 pr-3 text-xs text-zinc-900 placeholder:text-zinc-400 focus:border-zinc-400 focus:outline-none dark:border-zinc-800 dark:bg-zinc-900 dark:text-zinc-100"
                />
              </div>
              <div className="text-xs text-zinc-500">
                Hiển thị <span className="font-mono font-medium">{users.length}</span> người dùng
              </div>
            </div>

            <div className="overflow-x-auto rounded-lg border border-zinc-200 bg-white dark:border-zinc-800 dark:bg-zinc-900">
              <table className="w-full min-w-[820px] border-collapse text-left text-xs">
                <thead>
                  <tr className="border-b border-zinc-200 bg-zinc-50/70 text-[11px] font-semibold uppercase tracking-wide text-zinc-500 dark:border-zinc-800 dark:bg-zinc-900/60 dark:text-zinc-400">
                    <th className="px-4 py-3">Người dùng</th>
                    <th className="px-3 py-3">Đăng nhập</th>
                    <th className="px-3 py-3">Vai trò</th>
                    <th className="px-3 py-3 text-right">Phiên</th>
                    <th className="px-3 py-3 text-right">Tokens</th>
                    <th className="px-3 py-3">Đăng nhập cuối</th>
                    <th className="px-3 py-3">Trạng thái</th>
                    <th className="px-4 py-3 text-right">Thao tác</th>
                  </tr>
                </thead>
                <tbody className="divide-y divide-zinc-100 dark:divide-zinc-800/80">
                  {usersLoading && users.length === 0 ? (
                    <tr>
                      <td colSpan={8} className="px-4 py-6 text-center text-zinc-400">
                        Đang tải danh sách người dùng...
                      </td>
                    </tr>
                  ) : users.length === 0 ? (
                    <tr>
                      <td colSpan={8} className="px-4 py-6 text-center text-zinc-500">
                        Không tìm thấy người dùng phù hợp.
                      </td>
                    </tr>
                  ) : (
                    users.map((u) => {
                      const isSelf = u.id === currentUser.id;
                      const isBusy = busyUserId === u.id;
                      return (
                        <tr
                          key={u.id}
                          className="hover:bg-zinc-50/60 dark:hover:bg-zinc-800/30"
                        >
                          <td className="px-4 py-3">
                            <div className="flex items-center gap-2.5">
                              {u.avatar_url ? (
                                <img
                                  src={u.avatar_url}
                                  alt={u.name}
                                  className="h-7 w-7 rounded-full object-cover"
                                />
                              ) : (
                                <div className="flex h-7 w-7 shrink-0 items-center justify-center rounded-full bg-zinc-900 font-mono text-[10px] font-semibold text-white dark:bg-zinc-100 dark:text-zinc-900">
                                  {getInitials(u.name)}
                                </div>
                              )}
                              <div className="min-w-0">
                                <div className="flex items-center gap-1.5 font-medium text-zinc-900 dark:text-zinc-100">
                                  <span className="truncate">{u.name}</span>
                                  {isSelf && (
                                    <Badge tone="accent" mono>
                                      Bạn
                                    </Badge>
                                  )}
                                </div>
                                <div className="truncate text-[11px] text-zinc-500">
                                  {u.email}
                                </div>
                              </div>
                            </div>
                          </td>
                          <td className="px-3 py-3">
                            <Badge tone="neutral">
                              {u.auth_provider === "google" ? "Google" : "Email"}
                            </Badge>
                          </td>
                          <td className="px-3 py-3">
                            <select
                              value={u.role}
                              disabled={isSelf || isBusy}
                              onChange={(e) =>
                                handleChangeUserRole(
                                  u,
                                  e.target.value as "user" | "admin"
                                )
                              }
                              title={
                                isSelf
                                  ? "Không thể tự thay đổi quyền của chính mình"
                                  : "Đổi vai trò người dùng"
                              }
                              className="h-7 rounded-md border border-zinc-200 bg-white px-2 font-mono text-[11px] text-zinc-800 disabled:opacity-50 dark:border-zinc-700 dark:bg-zinc-950 dark:text-zinc-200"
                            >
                              <option value="user">user</option>
                              <option value="admin">admin</option>
                            </select>
                          </td>
                          <td className="px-3 py-3 text-right font-mono">
                            {formatNumber(u.sessions_count)}
                          </td>
                          <td className="px-3 py-3 text-right font-mono">
                            <div>{formatNumber(u.total_tokens)}</div>
                            <div className="text-[10px] text-zinc-400">
                              {formatUsd(u.total_cost_usd)}
                            </div>
                          </td>
                          <td className="px-3 py-3 text-zinc-500">
                            {formatDateTime(u.last_login_at)}
                          </td>
                          <td className="px-3 py-3">
                            <Badge tone={u.is_active ? "matched" : "missing"}>
                              {u.is_active ? "Hoạt động" : "Đã khóa"}
                            </Badge>
                          </td>
                          <td className="px-4 py-3 text-right">
                            <Button
                              variant={u.is_active ? "danger" : "success"}
                              size="xs"
                              disabled={isSelf || isBusy}
                              title={
                                isSelf
                                  ? "Không thể tự khóa tài khoản của chính mình"
                                  : u.is_active
                                    ? "Khóa tài khoản"
                                    : "Mở khóa tài khoản"
                              }
                              onClick={() => handleToggleUserActive(u)}
                            >
                              {u.is_active ? (
                                <>
                                  <Lock className="h-3 w-3" />
                                  Khóa
                                </>
                              ) : (
                                <>
                                  <Unlock className="h-3 w-3" />
                                  Mở khóa
                                </>
                              )}
                            </Button>
                          </td>
                        </tr>
                      );
                    })
                  )}
                </tbody>
              </table>
            </div>
          </div>
        )}

        {/* TAB 3: QUẢN LÝ PHIÊN LÀM VIỆC */}
        {activeTab === "sessions" && (
          <div className="space-y-4">
            <div className="flex flex-wrap items-center justify-between gap-3">
              <div className="flex items-center gap-2">
                <label className="text-xs font-medium text-zinc-600 dark:text-zinc-400">
                  Lọc theo người dùng:
                </label>
                <select
                  value={sessionUserFilter}
                  onChange={(e) => setSessionUserFilter(e.target.value)}
                  className="h-8 rounded-md border border-zinc-200 bg-white px-2.5 text-xs text-zinc-800 dark:border-zinc-800 dark:bg-zinc-900 dark:text-zinc-100"
                >
                  <option value="">Tất cả người dùng</option>
                  {users.map((u) => (
                    <option key={u.id} value={u.id}>
                      {u.name} ({u.email})
                    </option>
                  ))}
                </select>
              </div>
              <div className="text-xs text-zinc-500">
                Tổng cộng <span className="font-mono font-medium">{sessions.length}</span> phiên
              </div>
            </div>

            <div className="overflow-x-auto rounded-lg border border-zinc-200 bg-white dark:border-zinc-800 dark:bg-zinc-900">
              <table className="w-full min-w-[820px] border-collapse text-left text-xs">
                <thead>
                  <tr className="border-b border-zinc-200 bg-zinc-50/70 text-[11px] font-semibold uppercase tracking-wide text-zinc-500 dark:border-zinc-800 dark:bg-zinc-900/60 dark:text-zinc-400">
                    <th className="px-4 py-3">Chủ sở hữu</th>
                    <th className="px-3 py-3">Vị trí / Ứng viên</th>
                    <th className="px-3 py-3">Cập nhật</th>
                    <th className="px-3 py-3 text-right">Duyệt CV</th>
                    <th className="px-3 py-3">Điểm Judge (CV / Thư)</th>
                    <th className="px-3 py-3">Trạng thái</th>
                    <th className="px-4 py-3 text-right">Thao tác</th>
                  </tr>
                </thead>
                <tbody className="divide-y divide-zinc-100 dark:divide-zinc-800/80">
                  {sessionsLoading && sessions.length === 0 ? (
                    <tr>
                      <td colSpan={7} className="px-4 py-6 text-center text-zinc-400">
                        Đang tải danh sách phiên...
                      </td>
                    </tr>
                  ) : sessions.length === 0 ? (
                    <tr>
                      <td colSpan={7} className="px-4 py-6 text-center text-zinc-500">
                        Chưa có phiên làm việc nào.
                      </td>
                    </tr>
                  ) : (
                    sessions.map((s) => (
                      <tr
                        key={s.session_id}
                        className="hover:bg-zinc-50/60 dark:hover:bg-zinc-800/30"
                      >
                        <td className="px-4 py-3">
                          <div className="font-medium text-zinc-900 dark:text-zinc-100">
                            {s.owner_name}
                          </div>
                          <div className="text-[11px] text-zinc-500">
                            {s.owner_email || "Không xác định"}
                          </div>
                        </td>
                        <td className="px-3 py-3">
                          <div className="font-medium text-zinc-900 dark:text-zinc-100">
                            {s.target_role || "Chưa đặt vị trí"}
                            {s.company_name ? ` · ${s.company_name}` : ""}
                          </div>
                          <div className="font-mono text-[11px] text-zinc-500">
                            {s.candidate_name} · {s.session_id}
                          </div>
                        </td>
                        <td className="px-3 py-3 text-zinc-500">
                          {formatDateTime(s.updated_at)}
                        </td>
                        <td className="px-3 py-3 text-right font-mono">
                          {s.accepted_diffs_count}/{s.diffs_count}
                        </td>
                        <td className="px-3 py-3">
                          <div className="flex items-center gap-1.5">
                            <Badge
                              tone={
                                s.cv_judge_score !== null ? "accent" : "neutral"
                              }
                              mono
                            >
                              CV: {s.cv_judge_score !== null ? s.cv_judge_score.toFixed(1) : "—"}
                            </Badge>
                            <Badge
                              tone={
                                s.cl_judge_score !== null ? "accent" : "neutral"
                              }
                              mono
                            >
                              CL: {s.cl_judge_score !== null ? s.cl_judge_score.toFixed(1) : "—"}
                            </Badge>
                          </div>
                        </td>
                        <td className="px-3 py-3">
                          {s.verified_passed === true ? (
                            <Badge tone="matched">Hợp lệ</Badge>
                          ) : s.verified_passed === false ? (
                            <Badge tone="missing">Có cảnh báo</Badge>
                          ) : (
                            <Badge tone="neutral">Bản nháp</Badge>
                          )}
                        </td>
                        <td className="px-4 py-3 text-right">
                          <div className="inline-flex items-center gap-1.5">
                            <Button
                              variant="secondary"
                              size="xs"
                              onClick={() => onOpenSession(s.session_id)}
                            >
                              <ExternalLink className="h-3 w-3" />
                              Xem
                            </Button>
                            <Button
                              variant="danger"
                              size="xs"
                              onClick={() => handleDeleteSession(s.session_id)}
                            >
                              <Trash2 className="h-3 w-3" />
                              Xóa
                            </Button>
                          </div>
                        </td>
                      </tr>
                    ))
                  )}
                </tbody>
              </table>
            </div>
          </div>
        )}

        {/* TAB 4: API USAGE & CHI PHÍ */}
        {activeTab === "usage" && (
          <div className="space-y-6">
            {/* Bộ lọc */}
            <div className="flex flex-wrap items-center justify-between gap-3 rounded-xl border border-zinc-200/80 bg-white px-4 py-3 dark:border-zinc-800 dark:bg-zinc-900">
              <div className="flex flex-wrap items-center gap-2.5">
                <div className="inline-flex rounded-lg bg-zinc-100 p-1 dark:bg-zinc-800/90">
                  {(
                    [
                      { id: "7d", label: "7 ngày" },
                      { id: "30d", label: "30 ngày" },
                      { id: "all", label: "Tất cả" },
                    ] as const
                  ).map((r) => (
                    <button
                      key={r.id}
                      type="button"
                      onClick={() => {
                        setUsageRange(r.id);
                        setUsagePage(1);
                      }}
                      className={cn(
                        "rounded-md px-2.5 py-1 text-xs font-medium transition-colors",
                        usageRange === r.id
                          ? "bg-white text-zinc-900 shadow-xs dark:bg-zinc-900 dark:text-zinc-100"
                          : "text-zinc-500 hover:text-zinc-900 dark:text-zinc-400 dark:hover:text-zinc-100"
                      )}
                    >
                      {r.label}
                    </button>
                  ))}
                </div>

                <select
                  value={usageUserFilter}
                  onChange={(e) => {
                    setUsageUserFilter(e.target.value);
                    setUsagePage(1);
                  }}
                  className="h-8 rounded-md border border-zinc-200 bg-white px-2.5 text-xs text-zinc-800 dark:border-zinc-800 dark:bg-zinc-950 dark:text-zinc-100"
                >
                  <option value="">Tất cả người dùng</option>
                  {users.map((u) => (
                    <option key={u.id} value={u.id}>
                      {u.name} ({u.email})
                    </option>
                  ))}
                </select>

                <select
                  value={usageModelFilter}
                  onChange={(e) => {
                    setUsageModelFilter(e.target.value);
                    setUsagePage(1);
                  }}
                  className="h-8 rounded-md border border-zinc-200 bg-white px-2.5 font-mono text-xs text-zinc-800 dark:border-zinc-800 dark:bg-zinc-950 dark:text-zinc-100"
                >
                  <option value="">Tất cả model</option>
                  {(usage?.available_models ?? []).map((m) => (
                    <option key={m} value={m}>
                      {m}
                    </option>
                  ))}
                </select>
              </div>

              {usageLoading && (
                <span className="text-xs text-zinc-400">Đang cập nhật...</span>
              )}
            </div>

            {/* 4 Thẻ KPI Usage */}
            <div className="grid grid-cols-1 gap-4 sm:grid-cols-2 lg:grid-cols-4">
              <KpiCard
                icon={Activity}
                label="Tổng Request"
                value={usage ? formatNumber(usage.total_requests) : "—"}
                sub={`Khoảng lọc: ${usageRange}`}
              />
              <KpiCard
                icon={Cpu}
                label="Tổng Token"
                value={usage ? formatNumber(usage.total_tokens) : "—"}
                sub={
                  usage
                    ? `In: ${formatNumber(usage.total_prompt_tokens)} · Out: ${formatNumber(usage.total_completion_tokens)}`
                    : ""
                }
              />
              <KpiCard
                icon={DollarSign}
                label="Chi phí ước tính ($)"
                value={usage ? formatUsd(usage.total_cost_usd) : "—"}
                sub="Theo bảng giá từng model"
              />
              <KpiCard
                icon={BarChart3}
                label="Tỷ lệ lỗi & Latency TB"
                value={
                  usage ? `${(usage.error_rate * 100).toFixed(1)}%` : "—"
                }
                sub={
                  usage
                    ? `Latency TB: ${formatNumber(usage.avg_latency_ms)} ms`
                    : ""
                }
              />
            </div>

            {/* Biểu đồ Token / Chi phí theo ngày */}
            <section className="rounded-xl border border-zinc-200/80 bg-white p-5 dark:border-zinc-800 dark:bg-zinc-900">
              <div className="mb-4 flex flex-wrap items-center justify-between gap-2">
                <div>
                  <h2 className="text-sm font-semibold tracking-tight">
                    Xu hướng sử dụng API theo ngày
                  </h2>
                  <p className="mt-0.5 text-xs text-zinc-500">
                    Di chuột vào từng cột để xem chi tiết tokens, chi phí và số request.
                  </p>
                </div>
                <div className="inline-flex rounded-lg bg-zinc-100 p-1 dark:bg-zinc-800/90">
                  <button
                    type="button"
                    onClick={() => setChartMetric("tokens")}
                    className={cn(
                      "rounded-md px-2.5 py-1 text-xs font-medium transition-colors",
                      chartMetric === "tokens"
                        ? "bg-white text-zinc-900 shadow-xs dark:bg-zinc-900 dark:text-zinc-100"
                        : "text-zinc-500 hover:text-zinc-900 dark:text-zinc-400"
                    )}
                  >
                    Tokens
                  </button>
                  <button
                    type="button"
                    onClick={() => setChartMetric("cost")}
                    className={cn(
                      "rounded-md px-2.5 py-1 text-xs font-medium transition-colors",
                      chartMetric === "cost"
                        ? "bg-white text-zinc-900 shadow-xs dark:bg-zinc-900 dark:text-zinc-100"
                        : "text-zinc-500 hover:text-zinc-900 dark:text-zinc-400"
                    )}
                  >
                    Chi phí ($)
                  </button>
                </div>
              </div>

              {!usage || usage.daily_series.length === 0 ? (
                <div className="flex h-44 items-center justify-center text-xs text-zinc-400">
                  Chưa có dữ liệu gọi API trong khoảng thời gian này.
                </div>
              ) : (
                <div className="flex h-48 items-end gap-2 overflow-x-auto pt-4">
                  {usage.daily_series.map((pt) => {
                    const val =
                      chartMetric === "tokens" ? pt.tokens : pt.cost_usd;
                    const heightPct = Math.max(
                      6,
                      Math.round((val / maxDailyValue) * 100)
                    );
                    return (
                      <div
                        key={pt.date}
                        className="group flex min-w-[34px] flex-1 flex-col items-center gap-1.5"
                      >
                        <div className="relative flex h-36 w-full items-end justify-center">
                          <div
                            style={{ height: `${heightPct}%` }}
                            title={`${pt.date}: ${formatNumber(pt.tokens)} tokens · ${formatUsd(pt.cost_usd)} · ${pt.requests} reqs`}
                            className="w-full max-w-[36px] rounded-t-md bg-zinc-800 transition-colors group-hover:bg-zinc-950 dark:bg-zinc-300 dark:group-hover:bg-white"
                          />
                        </div>
                        <span className="font-mono text-[10px] text-zinc-400">
                          {formatShortDate(pt.date)}
                        </span>
                      </div>
                    );
                  })}
                </div>
              )}
            </section>

            {/* Breakdown theo Model & theo Tính năng */}
            <div className="grid grid-cols-1 gap-6 lg:grid-cols-2">
              <section className="rounded-lg border border-zinc-200 bg-white dark:border-zinc-800 dark:bg-zinc-900">
                <div className="border-b border-zinc-100 px-4 py-3 dark:border-zinc-800">
                  <h3 className="text-sm font-semibold">Phân bổ theo Model</h3>
                </div>
                <div className="overflow-x-auto">
                  <table className="w-full border-collapse text-left text-xs">
                    <thead>
                      <tr className="border-b border-zinc-100 text-[11px] text-zinc-500 dark:border-zinc-800">
                        <th className="px-4 py-2.5">Model</th>
                        <th className="px-3 py-2.5 text-right">Reqs</th>
                        <th className="px-3 py-2.5 text-right">Tokens</th>
                        <th className="px-4 py-2.5 text-right">Chi phí</th>
                      </tr>
                    </thead>
                    <tbody className="divide-y divide-zinc-100 dark:divide-zinc-800/80">
                      {(usage?.by_model ?? []).length === 0 ? (
                        <tr>
                          <td colSpan={4} className="px-4 py-4 text-center text-zinc-400">
                            Chưa có dữ liệu.
                          </td>
                        </tr>
                      ) : (
                        usage!.by_model.map((m) => (
                          <tr key={`${m.subkey}-${m.key}`}>
                            <td className="px-4 py-2.5">
                              <span className="font-mono font-medium text-zinc-900 dark:text-zinc-100">
                                {m.key}
                              </span>
                              <span className="ml-1.5 text-[11px] text-zinc-400">
                                ({m.subkey})
                              </span>
                            </td>
                            <td className="px-3 py-2.5 text-right font-mono">
                              {formatNumber(m.requests)}
                            </td>
                            <td className="px-3 py-2.5 text-right font-mono">
                              {formatNumber(m.tokens)}
                            </td>
                            <td className="px-4 py-2.5 text-right font-mono">
                              {formatUsd(m.cost_usd)}
                            </td>
                          </tr>
                        ))
                      )}
                    </tbody>
                  </table>
                </div>
              </section>

              <section className="rounded-lg border border-zinc-200 bg-white dark:border-zinc-800 dark:bg-zinc-900">
                <div className="border-b border-zinc-100 px-4 py-3 dark:border-zinc-800">
                  <h3 className="text-sm font-semibold">Phân bổ theo Tính năng</h3>
                </div>
                <div className="overflow-x-auto">
                  <table className="w-full border-collapse text-left text-xs">
                    <thead>
                      <tr className="border-b border-zinc-100 text-[11px] text-zinc-500 dark:border-zinc-800">
                        <th className="px-4 py-2.5">Tính năng</th>
                        <th className="px-3 py-2.5 text-right">Reqs</th>
                        <th className="px-3 py-2.5 text-right">Tokens</th>
                        <th className="px-4 py-2.5 text-right">Chi phí</th>
                      </tr>
                    </thead>
                    <tbody className="divide-y divide-zinc-100 dark:divide-zinc-800/80">
                      {(usage?.by_endpoint ?? []).length === 0 ? (
                        <tr>
                          <td colSpan={4} className="px-4 py-4 text-center text-zinc-400">
                            Chưa có dữ liệu.
                          </td>
                        </tr>
                      ) : (
                        usage!.by_endpoint.map((ep) => (
                          <tr key={ep.key}>
                            <td className="px-4 py-2.5">
                              <span className="font-medium text-zinc-900 dark:text-zinc-100">
                                {ENDPOINT_LABELS[ep.key] || ep.key}
                              </span>
                              <span className="ml-1.5 font-mono text-[10px] text-zinc-400">
                                {ep.key}
                              </span>
                            </td>
                            <td className="px-3 py-2.5 text-right font-mono">
                              {formatNumber(ep.requests)}
                            </td>
                            <td className="px-3 py-2.5 text-right font-mono">
                              {formatNumber(ep.tokens)}
                            </td>
                            <td className="px-4 py-2.5 text-right font-mono">
                              {formatUsd(ep.cost_usd)}
                            </td>
                          </tr>
                        ))
                      )}
                    </tbody>
                  </table>
                </div>
              </section>
            </div>

            {/* Top Users */}
            <section className="rounded-lg border border-zinc-200 bg-white dark:border-zinc-800 dark:bg-zinc-900">
              <div className="border-b border-zinc-100 px-4 py-3 dark:border-zinc-800">
                <h3 className="text-sm font-semibold">
                  Top người dùng tiêu tốn API nhất
                </h3>
              </div>
              <div className="overflow-x-auto">
                <table className="w-full border-collapse text-left text-xs">
                  <thead>
                    <tr className="border-b border-zinc-100 text-[11px] text-zinc-500 dark:border-zinc-800">
                      <th className="px-4 py-2.5">Người dùng</th>
                      <th className="px-3 py-2.5 text-right">Requests</th>
                      <th className="px-3 py-2.5 text-right">Tổng Tokens</th>
                      <th className="px-4 py-2.5 text-right">Chi phí ước tính</th>
                    </tr>
                  </thead>
                  <tbody className="divide-y divide-zinc-100 dark:divide-zinc-800/80">
                    {(usage?.top_users ?? []).length === 0 ? (
                      <tr>
                        <td colSpan={4} className="px-4 py-4 text-center text-zinc-400">
                          Chưa có dữ liệu.
                        </td>
                      </tr>
                    ) : (
                      usage!.top_users.map((tu, idx) => (
                        <tr key={tu.user_id || `anon-${idx}`}>
                          <td className="px-4 py-2.5">
                            <span className="font-medium text-zinc-900 dark:text-zinc-100">
                              {tu.name}
                            </span>
                            {tu.email && (
                              <span className="ml-2 text-[11px] text-zinc-500">
                                {tu.email}
                              </span>
                            )}
                          </td>
                          <td className="px-3 py-2.5 text-right font-mono">
                            {formatNumber(tu.requests)}
                          </td>
                          <td className="px-3 py-2.5 text-right font-mono">
                            {formatNumber(tu.tokens)}
                          </td>
                          <td className="px-4 py-2.5 text-right font-mono font-medium">
                            {formatUsd(tu.cost_usd)}
                          </td>
                        </tr>
                      ))
                    )}
                  </tbody>
                </table>
              </div>
            </section>

            {/* Log gọi API gần nhất (phân trang) */}
            <section className="rounded-lg border border-zinc-200 bg-white dark:border-zinc-800 dark:bg-zinc-900">
              <div className="flex items-center justify-between border-b border-zinc-100 px-4 py-3 dark:border-zinc-800">
                <h3 className="text-sm font-semibold">Log gọi API gần nhất</h3>
                <span className="font-mono text-[11px] text-zinc-500">
                  {usage ? formatNumber(usage.total_logs) : 0} bản ghi
                </span>
              </div>
              <div className="overflow-x-auto">
                <table className="w-full min-w-[860px] border-collapse text-left text-xs">
                  <thead>
                    <tr className="border-b border-zinc-100 bg-zinc-50/70 text-[11px] text-zinc-500 dark:border-zinc-800 dark:bg-zinc-900/60">
                      <th className="px-4 py-2.5">Thời gian</th>
                      <th className="px-3 py-2.5">Người dùng</th>
                      <th className="px-3 py-2.5">Tính năng</th>
                      <th className="px-3 py-2.5">Model</th>
                      <th className="px-3 py-2.5 text-right">Tokens</th>
                      <th className="px-3 py-2.5 text-right">Chi phí</th>
                      <th className="px-3 py-2.5 text-right">Latency</th>
                      <th className="px-4 py-2.5 text-right">Trạng thái</th>
                    </tr>
                  </thead>
                  <tbody className="divide-y divide-zinc-100 dark:divide-zinc-800/80">
                    {(usage?.logs ?? []).length === 0 ? (
                      <tr>
                        <td colSpan={8} className="px-4 py-6 text-center text-zinc-400">
                          Chưa có log gọi API nào.
                        </td>
                      </tr>
                    ) : (
                      usage!.logs.map((log) => (
                        <tr
                          key={log.id}
                          className="hover:bg-zinc-50/60 dark:hover:bg-zinc-800/30"
                        >
                          <td className="px-4 py-2.5 font-mono text-[11px] text-zinc-500">
                            {formatDateTime(log.created_at)}
                          </td>
                          <td className="px-3 py-2.5">
                            <div className="max-w-[160px] truncate font-medium text-zinc-800 dark:text-zinc-200">
                              {log.user_name || "Hệ thống"}
                            </div>
                            {log.user_email && (
                              <div className="max-w-[160px] truncate text-[10px] text-zinc-400">
                                {log.user_email}
                              </div>
                            )}
                          </td>
                          <td className="px-3 py-2.5">
                            {ENDPOINT_LABELS[log.endpoint] || log.endpoint}
                          </td>
                          <td className="px-3 py-2.5 font-mono text-[11px]">
                            {log.model}
                          </td>
                          <td
                            className="px-3 py-2.5 text-right font-mono"
                            title={`Prompt: ${log.prompt_tokens} / Completion: ${log.completion_tokens}`}
                          >
                            {formatNumber(log.total_tokens)}
                          </td>
                          <td className="px-3 py-2.5 text-right font-mono">
                            {formatUsd(log.estimated_cost_usd)}
                          </td>
                          <td className="px-3 py-2.5 text-right font-mono text-zinc-500">
                            {formatNumber(log.latency_ms)} ms
                          </td>
                          <td className="px-4 py-2.5 text-right">
                            <Badge
                              tone={
                                log.status === "success" ? "matched" : "missing"
                              }
                              title={log.error_message || undefined}
                            >
                              {log.status === "success" ? "OK" : "Lỗi"}
                            </Badge>
                          </td>
                        </tr>
                      ))
                    )}
                  </tbody>
                </table>
              </div>

              {/* Pagination */}
              {usage && usage.total_logs > usage.page_size && (
                <div className="flex items-center justify-between border-t border-zinc-100 px-4 py-2.5 text-xs dark:border-zinc-800">
                  <span className="text-zinc-500">
                    Trang <span className="font-mono font-medium">{usage.page}</span> /{" "}
                    <span className="font-mono font-medium">{totalPages}</span>
                  </span>
                  <div className="flex items-center gap-1.5">
                    <Button
                      variant="secondary"
                      size="xs"
                      disabled={usagePage <= 1}
                      onClick={() => setUsagePage((p) => Math.max(1, p - 1))}
                    >
                      <ChevronLeft className="h-3.5 w-3.5" />
                      Trước
                    </Button>
                    <Button
                      variant="secondary"
                      size="xs"
                      disabled={usagePage >= totalPages}
                      onClick={() =>
                        setUsagePage((p) => Math.min(totalPages, p + 1))
                      }
                    >
                      Sau
                      <ChevronRight className="h-3.5 w-3.5" />
                    </Button>
                  </div>
                </div>
              )}
            </section>
          </div>
        )}
      </main>
    </div>
  );
}

function KpiCard({
  icon: Icon,
  label,
  value,
  sub,
}: {
  icon: LucideIcon;
  label: string;
  value: string;
  sub: string;
}) {
  return (
    <div className="rounded-xl border border-zinc-200/80 bg-white p-5 transition-colors hover:border-zinc-300 dark:border-zinc-800 dark:bg-zinc-900 dark:hover:border-zinc-700">
      <div className="flex items-center justify-between text-xs font-medium text-zinc-500 dark:text-zinc-400">
        <span>{label}</span>
        <Icon className="h-4 w-4 text-zinc-400" strokeWidth={1.75} />
      </div>
      <div className="mt-2.5 font-mono text-2xl font-semibold tracking-tight text-zinc-900 dark:text-zinc-100">
        {value}
      </div>
      <div className="mt-1 truncate text-xs text-zinc-400 dark:text-zinc-500">
        {sub}
      </div>
    </div>
  );
}
