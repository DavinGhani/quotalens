/**
 * Shimmer skeleton placeholders mirroring the redesigned hairline surfaces.
 */

export function KpiGridSkeleton() {
  return (
    <div
      className="surface-card grid grid-cols-1 divide-y divide-slate-200/80 overflow-hidden rounded-2xl sm:grid-cols-2 sm:divide-y-0 sm:divide-x xl:grid-cols-4"
      aria-busy="true"
    >
      {Array.from({ length: 4 }).map((_, idx) => (
        <div key={idx} className="p-6">
          <div className="h-3.5 w-32 rounded skeleton-shimmer" />
          <div className="mt-3.5 h-8 w-40 rounded skeleton-shimmer" />
          <div className="mt-3 h-3 w-36 rounded skeleton-shimmer" />
        </div>
      ))}
    </div>
  );
}

export function OverviewChartsSkeleton() {
  return (
    <div
      className="surface-card grid grid-cols-1 divide-y divide-slate-200/80 overflow-hidden rounded-2xl xl:grid-cols-12 xl:divide-x xl:divide-y-0"
      aria-busy="true"
    >
      <div className="p-6 xl:col-span-8">
        <div className="h-4 w-48 rounded skeleton-shimmer" />
        <div className="mt-6 h-64 w-full rounded-lg skeleton-shimmer" />
      </div>
      <div className="p-6 xl:col-span-4">
        <div className="h-4 w-40 rounded skeleton-shimmer" />
        <div className="mt-6 h-8 w-full rounded-lg skeleton-shimmer" />
        <div className="mt-6 space-y-4">
          {Array.from({ length: 3 }).map((_, idx) => (
            <div key={idx} className="h-12 w-full rounded-lg skeleton-shimmer" />
          ))}
        </div>
      </div>
    </div>
  );
}

export function TableSkeleton({ rows = 6 }: { rows?: number }) {
  return (
    <div className="surface-card overflow-hidden rounded-2xl p-6" aria-busy="true">
      <div className="h-4 w-44 rounded skeleton-shimmer" />
      <div className="mt-5 space-y-3.5">
        {Array.from({ length: rows }).map((_, idx) => (
          <div key={idx} className="grid grid-cols-6 gap-4 py-1.5">
            <div className="h-4 rounded skeleton-shimmer" />
            <div className="col-span-2 h-4 rounded skeleton-shimmer" />
            <div className="h-4 rounded skeleton-shimmer" />
            <div className="h-4 rounded skeleton-shimmer" />
            <div className="h-4 rounded skeleton-shimmer" />
          </div>
        ))}
      </div>
    </div>
  );
}

export function DealInspectorSkeleton() {
  return (
    <div className="space-y-6" aria-busy="true">
      <div className="surface-card rounded-2xl p-6">
        <div className="flex flex-wrap items-center justify-between gap-5">
          <div className="space-y-3">
            <div className="h-5 w-40 rounded skeleton-shimmer" />
            <div className="h-7 w-72 rounded skeleton-shimmer" />
            <div className="h-3.5 w-80 max-w-full rounded skeleton-shimmer" />
          </div>
          <div className="grid grid-cols-3 gap-4">
            <div className="h-16 w-32 rounded-xl skeleton-shimmer" />
            <div className="h-16 w-32 rounded-xl skeleton-shimmer" />
            <div className="h-16 w-32 rounded-xl skeleton-shimmer" />
          </div>
        </div>
      </div>

      <div className="surface-card grid grid-cols-1 divide-y divide-slate-200/80 overflow-hidden rounded-2xl xl:grid-cols-2 xl:divide-x xl:divide-y-0">
        <div className="p-6">
          <div className="h-4 w-40 rounded skeleton-shimmer" />
          <div className="mt-5 space-y-4">
            {Array.from({ length: 5 }).map((_, i) => (
              <div key={i} className="h-10 w-full rounded skeleton-shimmer" />
            ))}
          </div>
        </div>
        <div className="p-6">
          <div className="h-4 w-44 rounded skeleton-shimmer" />
          <div className="mt-5 h-16 w-full rounded-xl skeleton-shimmer" />
          <div className="mt-5 space-y-5">
            {Array.from({ length: 4 }).map((_, i) => (
              <div key={i} className="h-9 w-full rounded skeleton-shimmer" />
            ))}
          </div>
        </div>
      </div>

      <div className="surface-card grid grid-cols-1 divide-y divide-slate-200/80 overflow-hidden rounded-2xl xl:grid-cols-2 xl:divide-x xl:divide-y-0">
        <div className="p-6">
          <div className="h-4 w-44 rounded skeleton-shimmer" />
          <div className="mt-5 h-44 w-full rounded-xl skeleton-shimmer" />
        </div>
        <div className="p-6">
          <div className="h-4 w-40 rounded skeleton-shimmer" />
          <div className="mt-5 h-44 w-full rounded-xl skeleton-shimmer" />
        </div>
      </div>
    </div>
  );
}
