'use client';

import { Skeleton } from '@/components/ui/skeleton';

export function LoadingFeedSkeleton() {
  return <div role="status" className="space-y-5">
    <span className="sr-only">Loading jobs…</span>
    {[1, 2, 3, 4].map(index => <div aria-hidden="true" key={index} className="flex min-w-0 gap-3 border-b border-border pb-5">
      <Skeleton className="h-9 w-9 shrink-0 rounded-md" />
      <div className="min-w-0 flex-1 space-y-2">
        <Skeleton className="h-4 w-4/5 rounded" />
        <Skeleton className="h-3 w-1/2 rounded" />
        <Skeleton className="h-3 w-3/5 rounded" />
      </div>
    </div>)}
  </div>;
}
