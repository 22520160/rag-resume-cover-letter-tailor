interface PipelineSkeletonProps {
  stage: "ingesting" | "retrieving" | "drafting";
}

const STAGES: { id: PipelineSkeletonProps["stage"]; label: string }[] = [
  { id: "ingesting", label: "01. Đang tách CV & JD thành fact nguyên tử" },
  { id: "retrieving", label: "02. Truy hồi lai Dual-Index (pgvector + FTS)" },
  { id: "drafting", label: "03. Viết nháp có trích dẫn & Kiểm chứng hậu sinh" },
];

export function PipelineSkeleton({ stage }: PipelineSkeletonProps) {
  const activeIdx = STAGES.findIndex((s) => s.id === stage);

  return (
    <div className="mx-auto w-full max-w-6xl px-4 py-9 sm:px-6">
      <div className="mb-8 flex flex-wrap items-center gap-6 rounded-xl border border-zinc-200/80 bg-white px-5 py-3.5 dark:border-zinc-800 dark:bg-zinc-900">
        {STAGES.map((s, idx) => {
          const isDone = idx < activeIdx;
          const isActive = idx === activeIdx;
          return (
            <div key={s.id} className="flex items-center gap-2 text-xs">
              <span
                className={`h-1.5 w-1.5 rounded-full ${
                  isDone
                    ? "bg-emerald-500"
                    : isActive
                      ? "animate-pulse bg-zinc-900 dark:bg-zinc-100"
                      : "bg-zinc-300 dark:bg-zinc-700"
                }`}
              />
              <span
                className={
                  isActive
                    ? "font-semibold text-zinc-900 dark:text-zinc-100"
                    : isDone
                      ? "text-emerald-700 dark:text-emerald-400"
                      : "text-zinc-400 dark:text-zinc-500"
                }
              >
                {s.label}
              </span>
            </div>
          );
        })}
      </div>

      {/* 70/30 Focused Workspace Skeleton */}
      <div className="grid grid-cols-1 gap-8 lg:grid-cols-12">
        <div className="divide-y divide-zinc-100 rounded-xl border border-zinc-200/80 bg-white lg:col-span-8 dark:divide-zinc-800 dark:border-zinc-800 dark:bg-zinc-900">
          {[1, 2, 3].map((i) => (
            <div key={i} className="space-y-3 p-5">
              <div className="flex justify-between">
                <div className="h-5 w-20 animate-pulse rounded-md bg-zinc-200/80 dark:bg-zinc-800" />
                <div className="h-7 w-28 animate-pulse rounded-lg bg-zinc-100 dark:bg-zinc-800/70" />
              </div>
              <div className="h-4 w-full animate-pulse rounded bg-zinc-100 dark:bg-zinc-800/60" />
              <div className="h-12 w-full animate-pulse rounded-lg bg-zinc-50 dark:bg-zinc-800/40" />
              <div className="h-3 w-1/3 animate-pulse rounded bg-zinc-100 dark:bg-zinc-800/60" />
            </div>
          ))}
        </div>

        <div className="space-y-4 lg:col-span-4">
          <div className="space-y-3 rounded-xl border border-zinc-200/80 bg-white p-5 dark:border-zinc-800 dark:bg-zinc-900">
            <div className="h-4 w-36 animate-pulse rounded bg-zinc-200/80 dark:bg-zinc-800" />
            <div className="h-24 w-full animate-pulse rounded-lg bg-zinc-50 dark:bg-zinc-800/50" />
          </div>
        </div>
      </div>
    </div>
  );
}
