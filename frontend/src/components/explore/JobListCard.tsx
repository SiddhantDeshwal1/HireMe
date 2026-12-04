'use client';

import React from 'react';
import Link from 'next/link';
import { MapPin, Bookmark } from 'lucide-react';
import { JobPosting } from '@/types/job';
import { getCanonicalCompanyName } from '@/lib/companyLogo';
import { formatSalary } from '@/lib/currency';
import { usePreferences } from '@/context/PreferencesContext';
import { CompanyLogo } from '@/components/ui/CompanyLogo';

export interface JobListCardProps {
  job: JobPosting;
  href?: string;
  isActive?: boolean;
  isSelected?: boolean;
  onClick?: () => void;
  onSelect?: () => void;
  isSaved?: boolean;
  onToggleSave?: (e: React.MouseEvent) => void;
}

function postedDate(dateStr?: string | null): string {
  if (!dateStr) return '';
  const date = new Date(dateStr);
  if (Number.isNaN(date.getTime())) return '';
  return new Intl.DateTimeFormat(undefined, { month: 'short', day: 'numeric' }).format(date);
}

export function JobListCard({ job, href, isActive, isSelected, onClick, onSelect, isSaved, onToggleSave }: JobListCardProps) {
  const { currency } = usePreferences();
  const canonicalName = getCanonicalCompanyName(job.company.name, job.company.domain);
  const salary = formatSalary(job.salary, currency, { compact: true });
  const active = Boolean(isSelected ?? isActive);
  const date = postedDate(job.postedAt);

  const select = (event: React.MouseEvent<HTMLAnchorElement>) => {
    // Retain native links on mobile and for modified clicks/new tabs.
    if ((onSelect || onClick) && window.matchMedia('(min-width: 768px)').matches &&
      event.button === 0 && !event.metaKey && !event.ctrlKey && !event.shiftKey && !event.altKey) {
      event.preventDefault();
      (onSelect || onClick)?.();
    }
  };

  return (
    <article className={`relative w-full px-4 py-4 border-l-2 transition-colors ${active ? 'border-l-primary bg-accent/50' : 'border-l-transparent hover:bg-secondary/50'}`}>
      <div className="flex items-start gap-3">
        <CompanyLogo name={job.company.name} domain={job.company.domain} logoUrl={job.company.logoUrl} size="sm" />
        <div className="min-w-0 flex-1">
          <div className="flex items-start justify-between gap-2">
            <h2 className="text-sm font-semibold leading-snug text-foreground">
              <Link href={href || `/jobs/${encodeURIComponent(job.id)}`} prefetch={false} onClick={select}
                aria-current={active ? 'true' : undefined}
                className="after:absolute after:inset-0 focus-visible:outline-none focus-visible:after:ring-2 focus-visible:after:ring-inset focus-visible:after:ring-ring">
                {job.title}
              </Link>
            </h2>
            {onToggleSave ? (
              <button type="button" onClick={onToggleSave} aria-label={isSaved ? `Unsave ${job.title}` : `Save ${job.title}`} aria-pressed={Boolean(isSaved)}
                className="relative z-10 flex h-10 w-10 pointer-coarse:h-11 pointer-coarse:w-11 shrink-0 items-center justify-center rounded-md text-muted-foreground hover:bg-secondary hover:text-foreground">
                <Bookmark aria-hidden="true" className={`h-4 w-4 ${isSaved ? 'fill-current text-primary' : ''}`} />
              </button>
            ) : isSaved ? <Bookmark aria-label="Saved" className="h-4 w-4 shrink-0 fill-current text-primary" /> : null}
          </div>
          <p className="mt-1 truncate text-sm text-muted-foreground">{canonicalName}</p>
          <p className="mt-2 flex min-w-0 items-center gap-1 text-xs text-muted-foreground">
            <MapPin aria-hidden="true" className="h-3.5 w-3.5 shrink-0" />
            <span className="truncate">{job.workSetup === 'remote' ? 'Remote' : [job.location?.city, job.location?.country].filter(Boolean).join(', ') || 'Location not listed'}</span>
          </p>
          <div className="mt-2 flex flex-wrap justify-between gap-x-3 gap-y-1 text-xs text-muted-foreground">
            <span className="font-mono tabular-nums">{salary || 'Salary not listed'}</span>
            {date && <time dateTime={job.postedAt} className="font-mono tabular-nums">Posted {date}</time>}
          </div>
        </div>
      </div>
    </article>
  );
}

export default JobListCard;
