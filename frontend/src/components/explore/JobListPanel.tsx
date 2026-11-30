'use client';

import React from 'react';
import { ChevronLeft, ChevronRight, RotateCw } from 'lucide-react';
import { JobPosting, JobFilters, PaginationDetails } from '@/types/job';
import { JobListCard } from './JobListCard';
import { useListScroll } from './useListScroll';
import { usePreferences } from '@/context/PreferencesContext';
import { LoadingFeedSkeleton } from '@/components/dashboard/LoadingFeedSkeleton';

interface JobListPanelProps {
  jobs: JobPosting[];
  returnHref?: string;
  isSampleData?: boolean;
  isLoading: boolean;
  pagination: PaginationDetails;
  selectedJobId: string | null;
  filters: JobFilters;
  onSelectJob: (id: string) => void;
  onFilterChange: (partial: Partial<JobFilters>) => void;
  onRefresh?: () => void;
  isRefreshing?: boolean;
}

function getPaginationPages(current: number, total: number): (number | '...')[] {
  if (total <= 5) return Array.from({ length: total }, (_, i) => i + 1);
  if (current <= 3) return [1, 2, 3, 4, '...', total];
  if (current >= total - 2) return [1, '...', total - 3, total - 2, total - 1, total];
  return [1, '...', current - 1, current, current + 1, '...', total];
}

export function JobListPanel({
  jobs,
  returnHref = "/explore",
  isSampleData = false,
  isLoading,
  pagination,
  selectedJobId,
  filters,
  onSelectJob,
  onFilterChange,
  onRefresh,
  isRefreshing = false,
}: JobListPanelProps) {
  const { isJobSaved, toggleSaveJob } = usePreferences();
  const { ref, rememberScroll } = useListScroll(returnHref, !isLoading);
  return (
    <div className="flex flex-col h-full min-h-0">
      {/* Panel header */}
      <div className="px-4 py-3 border-b border-border shrink-0 bg-background">
        <div className="flex items-center justify-between gap-2">
          <div className="flex items-center gap-2 min-w-0">
            <span aria-live="polite" className="text-sm font-semibold text-foreground truncate">
              {isLoading ? 'Searching…' : `${pagination.totalMatching.toLocaleString()} roles`}
            </span>
            <span className="text-xs text-muted-foreground shrink-0">{isSampleData ? 'Sample data' : 'Job listings'}</span>
          </div>

          <div className="flex items-center gap-2 shrink-0">
            {onRefresh && (
              <button
                type="button"
                onClick={onRefresh}
                disabled={isRefreshing || isLoading}
                className="p-2 text-muted-foreground hover:text-foreground rounded transition-colors disabled:opacity-40"
                title="Refresh jobs"
                aria-label="Refresh jobs"
              >
                <RotateCw className={`w-3.5 h-3.5 ${isRefreshing ? 'animate-spin' : ''}`} />
              </button>
            )}
            <div className="flex items-center gap-1.5">
              <span className="text-xs sm:text-sm text-muted-foreground">Sort</span>
              <select
                value={filters.sortBy}
                onChange={(e) => onFilterChange({ sortBy: e.target.value as JobFilters['sortBy'], page: 1 })}
                className="text-xs sm:text-sm font-semibold text-foreground bg-transparent border-0 cursor-pointer focus:outline-none focus:ring-2 focus:ring-ring pr-1"
                aria-label="Sort jobs"
              >
                <option value="relevant">Relevance</option>
                <option value="newest">Newest</option>
                <option value="salary">Salary</option>
              </select>
            </div>
          </div>
        </div>


      </div>

      {/* Job list */}
      <div
        ref={ref}
        onScroll={rememberScroll}
        aria-busy={isLoading}
        className="flex-1 min-h-0 overflow-y-auto divide-y divide-border/50 panel-scroll-container"
      >
        {isLoading ? (
          <div className="p-4">
            <LoadingFeedSkeleton />
          </div>
        ) : jobs.length === 0 ? (
          <div className="p-8 text-center">
            <p className="text-sm font-semibold text-foreground">No roles found</p>
            <p className="text-xs text-muted-foreground mt-1">Try adjusting your search filters</p>
          </div>
        ) : (
          jobs.map((job) => (
            <JobListCard
              key={job.id}
              job={job}
              href={`/jobs/${encodeURIComponent(job.id)}?returnTo=${encodeURIComponent(returnHref)}`}
              isSaved={isJobSaved(job.id)}
              onToggleSave={() => toggleSaveJob(job.id)}
              isActive={job.id === selectedJobId}
              onClick={() => onSelectJob(job.id)}
            />
          ))
        )}
      </div>

      {/* Pagination: ALWAYS visible when jobs exist (not hidden when totalPages <= 1) */}
      {!isLoading && jobs.length > 0 && (() => {
        const currentLimit = pagination.limit || filters.limit || 20;
        const totalMatching = pagination.totalMatching;
        const startIdx = totalMatching === 0 ? 0 : (pagination.page - 1) * currentLimit + 1;
        const endIdx = Math.min(pagination.page * currentLimit, totalMatching);
        const safeStartIdx = Math.min(startIdx, endIdx);
        const totalPages = Math.max(1, pagination.totalPages || 1);

        return (
          <div className="shrink-0 border-t border-border px-4 py-3 bg-background flex flex-col gap-2.5">
            <div className="flex items-center justify-between gap-2 text-xs sm:text-sm text-muted-foreground">
              <span>
                Showing <span className="font-semibold text-foreground">{safeStartIdx}–{endIdx}</span> of{' '}
                <span className="font-semibold text-foreground">{totalMatching.toLocaleString()}</span> roles
              </span>
              <div className="flex items-center gap-1.5">
                <span className="text-xs">Per page:</span>
                <select
                  value={currentLimit}
                  onChange={(e) => onFilterChange({ limit: Number(e.target.value), page: 1 })}
                  className="text-xs sm:text-sm font-semibold text-foreground bg-secondary/60 dark:bg-secondary/40 rounded px-2 py-0.5 border border-border cursor-pointer focus:outline-none focus:ring-2 focus:ring-ring"
                  aria-label="Jobs per page"
                >
                  <option value={20}>20</option>
                  <option value={50}>50</option>
                  <option value={100}>100</option>
                </select>
              </div>
            </div>

            <div className="flex items-center justify-between gap-2">
              <button
                type="button"
                onClick={() => onFilterChange({ page: pagination.page - 1 })}
                disabled={!pagination.hasPrevPage || pagination.page <= 1}
                className="p-1.5 rounded-lg border border-border text-muted-foreground hover:text-foreground hover:bg-secondary/70 disabled:opacity-40 disabled:cursor-not-allowed transition-colors"
                aria-label="Previous page"
              >
                <ChevronLeft className="w-4 h-4" />
              </button>

              <div className="flex items-center gap-1 overflow-x-auto py-0.5">
                {getPaginationPages(pagination.page, totalPages).map((item, idx) =>
                  item === '...' ? (
                    <span key={`el-${idx}`} className="w-8 text-center text-xs sm:text-sm text-muted-foreground">…</span>
                  ) : (
                    <button
                      key={item}
                      type="button"
                      aria-label={`Page ${item}`}
                      aria-current={item === pagination.page ? 'page' : undefined}
                      onClick={() => onFilterChange({ page: item as number })}
                      className={`w-8 h-8 rounded-lg text-xs sm:text-sm font-semibold transition-colors ${
                        item === pagination.page
                          ? 'bg-navy-600 text-white'
                          : 'text-muted-foreground hover:text-foreground hover:bg-secondary/70'
                      }`}
                    >
                      {item}
                    </button>
                  )
                )}
              </div>

              <button
                type="button"
                onClick={() => onFilterChange({ page: pagination.page + 1 })}
                disabled={!pagination.hasNextPage || pagination.page >= totalPages}
                className="p-1.5 rounded-lg border border-border text-muted-foreground hover:text-foreground hover:bg-secondary/70 disabled:opacity-40 disabled:cursor-not-allowed transition-colors"
                aria-label="Next page"
              >
                <ChevronRight className="w-4 h-4" />
              </button>
            </div>
          </div>
        );
      })()}
    </div>
  );
}
