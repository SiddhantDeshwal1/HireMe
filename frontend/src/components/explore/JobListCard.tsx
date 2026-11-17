'use client';

import React, { memo } from 'react';
import { MapPin, Clock, Flame, Sparkles, Zap, Bookmark } from 'lucide-react';
import { JobPosting } from '@/types/job';
import { getCanonicalCompanyName } from '@/lib/companyLogo';
import { formatSalary } from '@/lib/currency';
import { usePreferences } from '@/context/PreferencesContext';
import { CompanyLogo } from '@/components/ui/CompanyLogo';

export interface JobListCardProps {
  job: JobPosting;
  isActive?: boolean;
  isSelected?: boolean;
  onClick?: () => void;
  onSelect?: () => void;
  isSaved?: boolean;
  onToggleSave?: (e: React.MouseEvent) => void;
}

function relativeTime(dateStr?: string | null): string {
  if (!dateStr) return '';
  try {
    const d = new Date(dateStr);
    const diffHours = (Date.now() - d.getTime()) / 3_600_000;
    if (diffHours < 1) return 'Just now';
    if (diffHours < 24) return `${Math.floor(diffHours)}h ago`;
    const days = Math.floor(diffHours / 24);
    if (days === 1) return '1d ago';
    if (days < 30) return `${days}d ago`;
    return d.toLocaleDateString('en-US', { month: 'short', day: 'numeric' });
  } catch {
    return '';
  }
}

function JobListCardComponent({
  job,
  isActive,
  isSelected,
  onClick,
  onSelect,
  isSaved,
  onToggleSave,
}: JobListCardProps) {
  const { currency } = usePreferences();
  const canonicalName = getCanonicalCompanyName(job.company.name, job.company.domain);
  const salary = formatSalary(job.salary, currency, { compact: true });
  const timeAgo = relativeTime(job.postedAt);
  const active = Boolean(isSelected ?? isActive);

  const handleClick = () => {
    if (onSelect) {
      onSelect();
    } else if (onClick) {
      onClick();
    }
  };

  const handleKeyDown = (e: React.KeyboardEvent) => {
    if (e.key === 'Enter' || e.key === ' ') {
      e.preventDefault();
      handleClick();
    }
  };

  const handleToggleSave = (e: React.MouseEvent) => {
    e.stopPropagation();
    onToggleSave?.(e);
  };

  const matchIcon =
    job.matchScore && job.matchScore >= 75
      ? <Flame className="w-3 h-3 text-emerald-600" />
      : job.matchScore && job.matchScore >= 50
        ? <Sparkles className="w-3 h-3 text-navy-500" />
        : job.matchScore && job.matchScore >= 25
          ? <Zap className="w-3 h-3 text-amber-500" />
          : null;

  return (
    <div
      role="button"
      tabIndex={0}
      onClick={handleClick}
      onKeyDown={handleKeyDown}
      className={`w-full text-left px-4 py-3.5 border-l-[3px] transition-all cursor-pointer job-card-contain gpu-layer ${
        active
          ? 'border-l-navy-600 bg-navy-50/70 dark:bg-navy-950/20'
          : 'border-l-transparent hover:border-l-navy-300 hover:bg-secondary/40'
      }`}
    >
      <div className="flex items-start gap-3">
        <CompanyLogo
          name={job.company.name}
          domain={job.company.domain}
          logoUrl={job.company.logoUrl}
          size="sm"
        />

        {/* Content */}
        <div className="flex-1 min-w-0">
          <div className="flex items-start justify-between gap-2">
            <p className={`text-sm font-semibold leading-snug line-clamp-2 ${active ? 'text-navy-700 dark:text-navy-300' : 'text-foreground'}`}>
              {job.title}
            </p>
            <div className="flex items-center gap-1 shrink-0 mt-0.5">
              {matchIcon && <span>{matchIcon}</span>}
              {onToggleSave ? (
                <button
                  type="button"
                  onClick={handleToggleSave}
                  className={`p-1 rounded-md transition-colors ${
                    isSaved
                      ? 'text-navy-600 dark:text-navy-400'
                      : 'text-muted-foreground/60 hover:text-foreground'
                  }`}
                  aria-label={isSaved ? 'Remove bookmark' : 'Save job'}
                >
                  <Bookmark className={`w-3.5 h-3.5 ${isSaved ? 'fill-current' : ''}`} />
                </button>
              ) : isSaved ? (
                <span className="p-1 text-navy-600 dark:text-navy-400" title="Saved role">
                  <Bookmark className="w-3.5 h-3.5 fill-current" />
                </span>
              ) : null}
            </div>
          </div>

          <p className="text-xs text-muted-foreground font-medium mt-0.5 truncate">
            {canonicalName}
          </p>

          <div className="flex items-center gap-3 mt-1.5 text-xs text-muted-foreground">
            <span className="flex items-center gap-1 truncate">
              <MapPin className="w-3 h-3 shrink-0" />
              <span className="truncate">
                {job.workSetup === 'remote' ? 'Remote' : (job.location?.city || job.location?.country || 'Location N/A')}
              </span>
            </span>
            {salary && (
              <span className="text-emerald-600 dark:text-emerald-400 font-semibold shrink-0">
                {salary}
              </span>
            )}
          </div>

          {timeAgo && (
            <div className="flex items-center gap-1 mt-1 text-[11px] text-muted-foreground/70">
              <Clock className="w-3 h-3 shrink-0" />
              <span>{timeAgo}</span>
            </div>
          )}
        </div>
      </div>
    </div>
  );
}

function areJobListCardPropsEqual(
  prevProps: JobListCardProps,
  nextProps: JobListCardProps
): boolean {
  const prevActive = Boolean(prevProps.isSelected ?? prevProps.isActive);
  const nextActive = Boolean(nextProps.isSelected ?? nextProps.isActive);
  if (prevActive !== nextActive) return false;

  if (Boolean(prevProps.isSaved) !== Boolean(nextProps.isSaved)) return false;
  if (Boolean(prevProps.onToggleSave) !== Boolean(nextProps.onToggleSave)) return false;
  if (Boolean(prevProps.onSelect) !== Boolean(nextProps.onSelect)) return false;
  if (Boolean(prevProps.onClick) !== Boolean(nextProps.onClick)) return false;

  if (prevProps.job !== nextProps.job) {
    if (
      prevProps.job.id !== nextProps.job.id ||
      prevProps.job.title !== nextProps.job.title ||
      prevProps.job.matchScore !== nextProps.job.matchScore ||
      prevProps.job.postedAt !== nextProps.job.postedAt ||
      prevProps.job.workSetup !== nextProps.job.workSetup ||
      prevProps.job.company?.name !== nextProps.job.company?.name ||
      prevProps.job.company?.domain !== nextProps.job.company?.domain ||
      prevProps.job.company?.logoUrl !== nextProps.job.company?.logoUrl ||
      prevProps.job.location?.city !== nextProps.job.location?.city ||
      prevProps.job.location?.country !== nextProps.job.location?.country ||
      prevProps.job.salary?.min !== nextProps.job.salary?.min ||
      prevProps.job.salary?.max !== nextProps.job.salary?.max ||
      prevProps.job.salary?.currency !== nextProps.job.salary?.currency
    ) {
      return false;
    }
  }

  return true;
}

export const JobListCard = memo(JobListCardComponent, areJobListCardPropsEqual);
export default JobListCard;
