import { useEffect, useState } from "react";
import { ArrowRight, Moon, ShieldCheck, Sun } from "lucide-react";
import { Button } from "@/components/ui/Button";
import {
  fetchAuthConfig,
  getGoogleLoginUrl,
  loginWithEmail,
  registerWithEmail,
} from "@/lib/api";
import type { UserPublic } from "@/types/api";

interface AuthPageProps {
  mode: "login" | "register";
  darkMode: boolean;
  onToggleDark: () => void;
  onNavigate: (path: string) => void;
  onAuthenticated: (user: UserPublic) => void;
}

function GoogleLogo() {
  return (
    <svg className="h-4 w-4" viewBox="0 0 24 24" aria-hidden="true">
      <path
        fill="#4285F4"
        d="M23.49 12.27c0-.79-.07-1.54-.2-2.27H12v4.3h6.44a5.5 5.5 0 0 1-2.39 3.61v3h3.87c2.26-2.08 3.57-5.15 3.57-8.64z"
      />
      <path
        fill="#34A853"
        d="M12 24c3.24 0 5.95-1.07 7.93-2.91l-3.87-3c-1.07.72-2.45 1.15-4.06 1.15-3.12 0-5.77-2.11-6.72-4.95H1.28v3.09A12 12 0 0 0 12 24z"
      />
      <path
        fill="#FBBC05"
        d="M5.28 14.29A7.2 7.2 0 0 1 4.9 12c0-.79.14-1.56.38-2.29V6.62H1.28A12 12 0 0 0 0 12c0 1.94.46 3.77 1.28 5.38l4-3.09z"
      />
      <path
        fill="#EA4335"
        d="M12 4.76c1.76 0 3.34.61 4.58 1.8l3.44-3.44C17.95 1.19 15.24 0 12 0A12 12 0 0 0 1.28 6.62l4 3.09C6.23 6.87 8.88 4.76 12 4.76z"
      />
    </svg>
  );
}

const OAUTH_ERRORS: Record<string, string> = {
  invalid_oauth_state: "Phiên đăng nhập Google không hợp lệ, vui lòng thử lại.",
  google_exchange_failed: "Không thể xác thực với Google. Kiểm tra lại cấu hình OAuth.",
  account_locked: "Tài khoản của bạn đã bị khóa bởi quản trị viên.",
};

export function AuthPage({
  mode,
  darkMode,
  onToggleDark,
  onNavigate,
  onAuthenticated,
}: AuthPageProps) {
  const [name, setName] = useState("");
  const [email, setEmail] = useState("");
  const [password, setPassword] = useState("");
  const [loading, setLoading] = useState(false);
  const [googleEnabled, setGoogleEnabled] = useState(false);
  const [error, setError] = useState<string | null>(() => {
    const errCode = new URLSearchParams(window.location.search).get("error");
    return errCode ? OAUTH_ERRORS[errCode] || "Đăng nhập Google thất bại." : null;
  });

  useEffect(() => {
    fetchAuthConfig()
      .then((cfg) => setGoogleEnabled(cfg.google_enabled))
      .catch(() => setGoogleEnabled(false));
  }, []);

  const handleSubmit = async (e: React.FormEvent) => {
    e.preventDefault();
    setError(null);
    setLoading(true);
    try {
      const res =
        mode === "register"
          ? await registerWithEmail(name, email, password)
          : await loginWithEmail(email, password);
      onAuthenticated(res.user);
    } catch (err) {
      setError(err instanceof Error ? err.message : String(err));
    } finally {
      setLoading(false);
    }
  };

  const handleGoogleClick = () => {
    if (!googleEnabled) {
      setError(
        "Google Login chưa bật: hãy điền GOOGLE_CLIENT_ID và GOOGLE_CLIENT_SECRET trong file .env backend rồi khởi động lại."
      );
      return;
    }
    window.location.href = getGoogleLoginUrl();
  };

  return (
    <div className="flex min-h-screen flex-col bg-[#FAFAFA] text-zinc-900 dark:bg-zinc-950 dark:text-zinc-100">
      <header className="flex h-14 items-center justify-between border-b border-zinc-200/70 bg-white/80 px-6 backdrop-blur-sm dark:border-zinc-800 dark:bg-zinc-900/80">
        <button
          type="button"
          onClick={() => onNavigate("/")}
          className="flex items-center gap-2.5 text-left transition-opacity hover:opacity-80"
        >
          <div className="flex h-7 w-7 items-center justify-center rounded-lg bg-zinc-900 font-mono text-xs font-semibold text-white dark:bg-zinc-100 dark:text-zinc-900">
            G
          </div>
          <span className="text-sm font-semibold tracking-tight">
            grounded-cv-jd-tailor
          </span>
        </button>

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
      </header>

      <main className="flex flex-1 items-center justify-center px-4 py-12">
        <div className="w-full max-w-md rounded-xl border border-zinc-200/80 bg-white p-8 dark:border-zinc-800 dark:bg-zinc-900">
          <div className="mb-6">
            <h1 className="text-xl font-semibold tracking-tight text-zinc-900 dark:text-zinc-100">
              {mode === "login" ? "Đăng nhập tài khoản" : "Tạo tài khoản mới"}
            </h1>
            <p className="mt-1.5 text-sm leading-relaxed text-zinc-500 dark:text-zinc-400">
              {mode === "login"
                ? "Lịch sử tối ưu CV, Cover Letter và báo cáo Judge được lưu riêng tư theo tài khoản của bạn."
                : "Bắt đầu tối ưu CV & soạn Cover Letter chuẩn chứng cứ, chống bịa đặt."}
            </p>
          </div>

          {error && (
            <div className="mb-4 rounded-lg border border-rose-200/70 bg-rose-50 px-3.5 py-2.5 text-xs leading-relaxed text-rose-700 dark:border-rose-900 dark:bg-rose-950/40 dark:text-rose-300">
              {error}
            </div>
          )}

          {/* Nút Tiếp tục với Google */}
          <button
            type="button"
            onClick={handleGoogleClick}
            className="flex h-10 w-full items-center justify-center gap-2.5 rounded-lg border border-zinc-200 bg-white px-4 text-sm font-medium text-zinc-800 transition-colors hover:border-zinc-300 hover:bg-zinc-50 dark:border-zinc-700 dark:bg-zinc-950 dark:text-zinc-100 dark:hover:bg-zinc-800"
          >
            <GoogleLogo />
            <span>Tiếp tục với Google</span>
          </button>

          <div className="my-5 flex items-center gap-3">
            <div className="h-px flex-1 bg-zinc-200/80 dark:bg-zinc-800" />
            <span className="text-xs text-zinc-400">hoặc dùng Email</span>
            <div className="h-px flex-1 bg-zinc-200/80 dark:bg-zinc-800" />
          </div>

          <form onSubmit={handleSubmit} className="space-y-3.5">
            {mode === "register" && (
              <div>
                <label className="mb-1.5 block text-xs font-medium text-zinc-700 dark:text-zinc-300">
                  Họ và tên
                </label>
                <input
                  type="text"
                  required
                  minLength={2}
                  value={name}
                  onChange={(e) => setName(e.target.value)}
                  placeholder="Nguyễn Văn A"
                  className="h-9 w-full rounded-lg border border-zinc-200/80 bg-[#FAFAFA] px-3 text-sm text-zinc-900 placeholder:text-zinc-400 focus:border-zinc-400 focus:bg-white focus:outline-none dark:border-zinc-800 dark:bg-zinc-950 dark:text-zinc-100"
                />
              </div>
            )}

            <div>
              <label className="mb-1.5 block text-xs font-medium text-zinc-700 dark:text-zinc-300">
                Email
              </label>
              <input
                type="email"
                required
                value={email}
                onChange={(e) => setEmail(e.target.value)}
                placeholder="ban@example.com"
                className="h-9 w-full rounded-lg border border-zinc-200/80 bg-[#FAFAFA] px-3 text-sm text-zinc-900 placeholder:text-zinc-400 focus:border-zinc-400 focus:bg-white focus:outline-none dark:border-zinc-800 dark:bg-zinc-950 dark:text-zinc-100"
              />
            </div>

            <div>
              <label className="mb-1.5 block text-xs font-medium text-zinc-700 dark:text-zinc-300">
                Mật khẩu
              </label>
              <input
                type="password"
                required
                minLength={6}
                value={password}
                onChange={(e) => setPassword(e.target.value)}
                placeholder="Tối thiểu 6 ký tự"
                className="h-9 w-full rounded-lg border border-zinc-200/80 bg-[#FAFAFA] px-3 text-sm text-zinc-900 placeholder:text-zinc-400 focus:border-zinc-400 focus:bg-white focus:outline-none dark:border-zinc-800 dark:bg-zinc-950 dark:text-zinc-100"
              />
            </div>

            <Button
              type="submit"
              variant="primary"
              size="md"
              disabled={loading}
              className="mt-2 w-full"
            >
              {loading
                ? "Đang xử lý..."
                : mode === "login"
                  ? "Đăng nhập"
                  : "Đăng ký tài khoản"}
              <ArrowRight className="h-4 w-4" strokeWidth={1.75} />
            </Button>
          </form>

          <div className="mt-6 border-t border-zinc-100 pt-4 text-center text-xs text-zinc-500 dark:border-zinc-800 dark:text-zinc-400">
            {mode === "login" ? (
              <>
                Chưa có tài khoản?{" "}
                <button
                  type="button"
                  onClick={() => {
                    setError(null);
                    onNavigate("/register");
                  }}
                  className="font-medium text-zinc-900 underline underline-offset-4 hover:text-zinc-700 dark:text-zinc-100 dark:hover:text-zinc-300"
                >
                  Đăng ký ngay
                </button>
              </>
            ) : (
              <>
                Đã có tài khoản?{" "}
                <button
                  type="button"
                  onClick={() => {
                    setError(null);
                    onNavigate("/login");
                  }}
                  className="font-medium text-zinc-900 underline underline-offset-4 hover:text-zinc-700 dark:text-zinc-100 dark:hover:text-zinc-300"
                >
                  Đăng nhập
                </button>
              </>
            )}
          </div>

          <div className="mt-4 flex items-center justify-center gap-1.5 text-xs text-zinc-400">
            <ShieldCheck className="h-4 w-4" strokeWidth={1.75} />
            <span>Dữ liệu CV của mỗi người dùng được cô lập riêng biệt.</span>
          </div>
        </div>
      </main>
    </div>
  );
}
