'use client';

import { JobPosting } from '@/types/job';
import { usePreferences } from '@/context/PreferencesContext';
import { JobListCard } from '@/components/explore/JobListCard';

interface JobCardProps {
  job: JobPosting;
  viewMode?: 'gallery' | 'list';
  onSelect?: (job: JobPosting) => void;
}

// Keep existing callers compatible without another independent card implementation.
export function JobCard({ job, viewMode = 'list', onSelect }: JobCardProps) {
  const { isJobSaved, toggleSaveJob } = usePreferences();
  return <div className={`overflow-hidden rounded-lg border border-border bg-card ${viewMode === 'gallery' ? 'h-full' : ''}`}>
    <JobListCard job={job} isSaved={isJobSaved(job.id)} onSelect={onSelect ? () => onSelect(job) : undefined}
      onToggleSave={() => toggleSaveJob(job.id)} />
  </div>;
}
