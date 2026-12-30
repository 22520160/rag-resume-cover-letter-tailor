import * as React from "react";
import { cn } from "@/lib/utils";

export type BadgeTone = "neutral" | "matched" | "adjacent" | "missing" | "accent";

export interface BadgeProps extends React.HTMLAttributes<HTMLSpanElement> {
  tone?: BadgeTone;
  mono?: boolean;
  dot?: boolean;
}

const TONE_STYLES: Record<BadgeTone, string> = {
  neutral:
    "bg-zinc-100 text-zinc-700 border-zinc-200/60 dark:bg-zinc-800/80 dark:text-zinc-300 dark:border-zinc-700/70",
  matched:
    "bg-emerald-50 text-emerald-700 border-emerald-200/70 dark:bg-emerald-950/45 dark:text-emerald-300 dark:border-emerald-800/60",
  adjacent:
    "bg-amber-50 text-amber-700 border-amber-200/70 dark:bg-amber-950/45 dark:text-amber-300 dark:border-amber-800/60",
  missing:
    "bg-rose-50 text-rose-700 border-rose-200/70 dark:bg-rose-950/45 dark:text-rose-300 dark:border-rose-800/60",
  accent:
    "bg-zinc-100 text-zinc-800 border-zinc-200/80 dark:bg-zinc-800 dark:text-zinc-200 dark:border-zinc-700",
};

const DOT_STYLES: Record<BadgeTone, string> = {
  neutral: "bg-zinc-400",
  matched: "bg-emerald-500",
  adjacent: "bg-amber-500",
  missing: "bg-rose-500",
  accent: "bg-zinc-700 dark:bg-zinc-300",
};

export function Badge({
  tone = "neutral",
  mono = false,
  dot,
  className,
  children,
  ...props
}: BadgeProps) {
  const showDot =
    dot !== undefined
      ? dot
      : tone === "matched" || tone === "adjacent" || tone === "missing";

  return (
    <span
      className={cn(
        "inline-flex items-center gap-1.5 rounded-md border px-2 py-0.5 text-[11.5px] font-medium leading-tight",
        mono && "font-mono tracking-tight",
        TONE_STYLES[tone],
        className
      )}
      {...props}
    >
      {showDot && (
        <span
          className={cn("h-1.5 w-1.5 shrink-0 rounded-full", DOT_STYLES[tone])}
          aria-hidden="true"
        />
      )}
      {children}
    </span>
  );
}
