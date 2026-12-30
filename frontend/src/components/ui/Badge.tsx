import * as React from "react";
import { cn } from "@/lib/utils";

export type BadgeTone = "neutral" | "matched" | "adjacent" | "missing" | "accent";

export interface BadgeProps extends React.HTMLAttributes<HTMLSpanElement> {
  tone?: BadgeTone;
  mono?: boolean;
}

const TONE_STYLES: Record<BadgeTone, string> = {
  neutral:
    "bg-zinc-100 text-zinc-600 dark:bg-zinc-800/80 dark:text-zinc-300",
  matched:
    "bg-emerald-50 text-emerald-700 dark:bg-emerald-950/50 dark:text-emerald-300",
  adjacent:
    "bg-amber-50 text-amber-800 dark:bg-amber-950/50 dark:text-amber-300",
  missing:
    "bg-rose-50 text-rose-700 dark:bg-rose-950/50 dark:text-rose-300",
  accent:
    "bg-indigo-50 text-indigo-700 dark:bg-indigo-950/50 dark:text-indigo-300",
};

export function Badge({
  tone = "neutral",
  mono = false,
  className,
  ...props
}: BadgeProps) {
  return (
    <span
      className={cn(
        "inline-flex items-center rounded-md px-2 py-0.5 text-[11.5px] font-medium leading-tight",
        mono && "font-mono tracking-tight",
        TONE_STYLES[tone],
        className
      )}
      {...props}
    />
  );
}
