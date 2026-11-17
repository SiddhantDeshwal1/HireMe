'use client';

import React, { useState, useEffect, useMemo } from 'react';
import Link from 'next/link';
import { Bookmark, Loader2, Compass, Search } from 'lucide-react';
import { usePreferences } from '@/context/PreferencesContext';
import { JobPosting } from '@/types/job';
import { fetchJobById } from '@/lib/api';
import { JobListCard } from '@/components/explore/JobListCard';
import { JobDetailPanel } from '@/components/explore/JobDetailPanel';
import { Button } from '@/components/ui/button';

export default function SavedRolesPage() {
  const { profile } = usePreferences();
  const [savedJobs, setSavedJobs] = useState<JobPosting[]>([]);
  const [isLoading, setIsLoading] = useState(true);
  const [selectedJobId, setSelectedJobId] = useState<string | null>(null);
  const [searchQuery, setSearchQuery] = useState('');

  // Load saved jobs
  useEffect(() => {
    let alive = true;
    async function load() {
      if (profile.savedJobIds.length === 0) {
        if (alive) { setSavedJobs([]); setIsLoading(false); }
        return;
      }
      setIsLoading(true);
      try {
        const jobs = await Promise.all(
          profile.savedJobIds.map(id => fetchJobById(id, profile.preferences))
        );
        if (alive) setSavedJobs(jobs.filter((j): j is JobPosting => j !== null));
      } catch (err) {
        console.error('Failed to load saved roles:', err);
      } finally {
        if (alive) setIsLoading(false);
      }
    }
    load();
    return () => { alive = false; };
  }, [profile.savedJobIds, profile.preferences]);

  // Derive active selected ID: fall back to first saved job if none selected or selection invalid
  const activeJobId = (selectedJobId && savedJobs.some(j => j.id === selectedJobId))
    ? selectedJobId
    : (savedJobs[0]?.id ?? null);

  // Derive selected job directly from loaded savedJobs without cascading effect renders
  const selectedJob = useMemo(() => {
    if (!activeJobId) return null;
    return savedJobs.find(j => j.id === activeJobId) ?? null;
  }, [savedJobs, activeJobId]);

  const filteredJobs = useMemo(() => {
    if (!searchQuery.trim()) return savedJobs;
    const q = searchQuery.toLowerCase();
    return savedJobs.filter(job =>
      job.title.toLowerCase().includes(q) ||
      job.company.name.toLowerCase().includes(q) ||
      job.skills.some(s => s.toLowerCase().includes(q))
    );
  }, [savedJobs, searchQuery]);

  return (
    <div className="flex flex-col flex-1 min-h-0 explore-viewport overflow-hidden">
      {/* Page header */}
      <div className="border-b border-border bg-background shrink-0">
        <div className="max-w-7xl mx-auto px-4 sm:px-6 lg:px-8 py-4">
          <div className="flex items-center justify-between gap-4">
            <div className="flex items-center gap-3">
              <div className="w-9 h-9 rounded-lg bg-navy-600/15 border border-navy-500/30 flex items-center justify-center">
                <Bookmark className="w-4 h-4 text-navy-600" />
              </div>
              <div>
                <h1 className="text-lg font-bold text-foreground">Saved Roles</h1>
                <p className="text-xs text-muted-foreground">
                  {profile.savedJobIds.length} bookmarked {profile.savedJobIds.length === 1 ? 'role' : 'roles'}
                </p>
              </div>
            </div>

            {savedJobs.length > 0 && (
              <div className="relative w-56">
                <Search className="w-4 h-4 absolute left-3 top-1/2 -translate-y-1/2 text-muted-foreground" />
                <input
                  type="text"
                  placeholder="Filter saved roles..."
                  value={searchQuery}
                  onChange={e => setSearchQuery(e.target.value)}
                  className="w-full h-9 pl-9 pr-3 text-sm rounded-lg border border-border bg-background focus:outline-none focus:ring-2 focus:ring-navy-500 text-foreground"
                />
              </div>
            )}
          </div>
        </div>
      </div>

      {/* Content */}
      {profile.savedJobIds.length === 0 ? (
        <div className="flex flex-col items-center justify-center flex-1 gap-4 text-center px-8">
          <div className="w-16 h-16 rounded-2xl bg-secondary/60 border border-border flex items-center justify-center">
            <Bookmark className="w-7 h-7 text-navy-500" />
          </div>
          <div>
            <h3 className="text-base font-semibold text-foreground">No saved roles yet</h3>
            <p className="text-sm text-muted-foreground mt-1">
              Bookmark roles from the explore feed to compare and track them here.
            </p>
          </div>
          <Link href="/explore">
            <Button className="bg-navy-600 hover:bg-navy-700 text-white font-semibold gap-2 rounded-lg h-10 px-5">
              <Compass className="w-4 h-4" />
              <span>Browse Roles</span>
            </Button>
          </Link>
        </div>
      ) : isLoading ? (
        <div className="flex flex-col items-center justify-center flex-1 gap-3 text-muted-foreground">
          <Loader2 className="w-8 h-8 text-navy-600 animate-spin" />
          <span className="text-sm font-medium">Loading saved roles…</span>
        </div>
      ) : (
        <>
          {/* Two-column master-detail */}
          <div className="hidden md:grid md:grid-cols-[380px_1fr] lg:grid-cols-[420px_1fr] flex-1 min-h-0 h-full overflow-hidden border-t border-border">
            {/* Left: saved job list */}
            <div className="flex flex-col w-full border-r border-border h-full min-h-0 overflow-hidden">
              {filteredJobs.length === 0 ? (
                <div className="p-8 text-center text-sm text-muted-foreground">
                  No roles match &ldquo;{searchQuery}&rdquo;
                </div>
              ) : (
                <div data-lenis-prevent className="flex-1 min-h-0 overflow-y-auto divide-y divide-border/50 panel-scroll-container">
                  {filteredJobs.map(job => (
                    <JobListCard
                      key={job.id}
                      job={job}
                      isActive={job.id === activeJobId}
                      onClick={() => setSelectedJobId(job.id)}
                    />
                  ))}
                </div>
              )}
            </div>

            {/* Right: job detail */}
            <div className="flex flex-col min-w-0 h-full min-h-0 overflow-hidden">
              <JobDetailPanel job={selectedJob} isLoading={false} />
            </div>
          </div>

          {/* Mobile: show list */}
          <div data-lenis-prevent className="md:hidden flex flex-col flex-1 min-h-0 h-full overflow-y-auto divide-y divide-border/50 panel-scroll-container border-t border-border">
            {filteredJobs.map(job => (
              <JobListCard
                key={job.id}
                job={job}
                isActive={job.id === activeJobId}
                onClick={() => setSelectedJobId(job.id)}
              />
            ))}
          </div>
        </>
      )}
    </div>
  );
}
