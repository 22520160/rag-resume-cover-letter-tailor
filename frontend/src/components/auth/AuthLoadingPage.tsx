import { useEffect, useState } from "react";
import { Loader2 } from "lucide-react";

interface AuthLoadingPageProps {
  isOAuthCallback?: boolean;
}

export function AuthLoadingPage({ isOAuthCallback = false }: AuthLoadingPageProps) {
  const [elapsedSec, setElapsedSec] = useState(0);

  useEffect(() => {
    const timer = window.setInterval(() => {
      setElapsedSec((prev) => prev + 1);
    }, 1000);
    return () => window.clearInterval(timer);
  }, []);

  const isColdStart = elapsedSec >= 4;

  return (
    <div className="flex min-h-screen flex-col items-center justify-center bg-[#FAFAFA] px-4 text-zinc-900 dark:bg-zinc-950 dark:text-zinc-100">
      <div className="flex w-full max-w-sm flex-col items-center text-center">
        {/* Logo + Brand */}
        <div className="flex items-center gap-3">
          <div className="flex h-9 w-9 items-center justify-center rounded-xl bg-zinc-900 font-mono text-sm font-semibold text-white dark:bg-zinc-100 dark:text-zinc-900">
            G
          </div>
          <span className="text-base font-semibold tracking-tight text-zinc-900 dark:text-zinc-100">
            grounded-cv-jd-tailor
          </span>
        </div>

        {/* Hairline indeterminate progress bar */}
        <div className="mt-7 h-1 w-48 overflow-hidden rounded-full bg-zinc-200/80 dark:bg-zinc-800">
          <div className="animate-indeterminate h-full w-1/3 rounded-full bg-zinc-900 dark:bg-zinc-100" />
        </div>

        {/* Primary status line */}
        <div className="mt-5 flex items-center gap-2 text-sm font-medium text-zinc-700 dark:text-zinc-300">
          <Loader2
            className="h-4 w-4 animate-spin text-zinc-500 dark:text-zinc-400"
            strokeWidth={1.75}
          />
          <span>
            {isOAuthCallback
              ? "Đang hoàn tất đăng nhập Google..."
              : "Đang xác thực phiên đăng nhập..."}
          </span>
        </div>

        {/* Smart cold-start status after 4s */}
        <div className="mt-2.5 min-h-[2.25rem]">
          {isColdStart ? (
            <p className="text-xs leading-relaxed text-zinc-500 dark:text-zinc-400">
              Đang đánh thức máy chủ backend, vui lòng chờ thêm vài giây...{" "}
              <span className="ml-1 inline-flex items-center rounded-md border border-zinc-200/80 bg-white px-1.5 py-0.5 font-mono text-[11px] font-medium text-zinc-700 dark:border-zinc-800 dark:bg-zinc-900 dark:text-zinc-300">
                {elapsedSec}s
              </span>
            </p>
          ) : (
            <p className="text-xs text-zinc-400 dark:text-zinc-500">
              Khôi phục dữ liệu phiên làm việc an toàn
            </p>
          )}
        </div>
      </div>
    </div>
  );
}
