'use client';

import React, { Suspense, useState } from 'react';
import Link from 'next/link';
import { useSearchParams, useRouter } from 'next/navigation';
import { Sparkles, ArrowLeft, Briefcase, FileSearch } from 'lucide-react';
import { usePreferences } from '@/context/PreferencesContext';
import { Button } from '@/components/ui/button';
import { AskHireMePanel } from '@/components/explore/AskHireMePanel';

function ResearchContent() {
  const params = useSearchParams();
  const router = useRouter();
  const jobId = params.get('jobId') || '';
  const { currentUser, isHydrated, openAuthModal } = usePreferences();
  const [lookupId, setLookupId] = useState('');

  return (
    <main className="mx-auto w-full max-w-3xl space-y-6 px-4 py-8 sm:px-6">
      {/* Top Breadcrumb / Back button */}
      <div className="flex items-center justify-between">
        {jobId ? (
          <Link
            href={`/jobs/${encodeURIComponent(jobId)}`}
            className="inline-flex items-center gap-1.5 text-xs text-muted-foreground hover:text-foreground underline underline-offset-4"
          >
            <ArrowLeft className="h-3.5 w-3.5" />
            <span>Back to this job</span>
          </Link>
        ) : (
          <Link
            href="/explore"
            className="inline-flex items-center gap-1.5 text-xs text-muted-foreground hover:text-foreground underline underline-offset-4"
          >
            <ArrowLeft className="h-3.5 w-3.5" />
            <span>Back to Browse Jobs</span>
          </Link>
        )}
      </div>

      {/* Main Container */}
      {!isHydrated ? (
        <div role="status" className="p-8 text-center text-sm text-muted-foreground">
          Loading your account…
        </div>
      ) : !currentUser ? (
        <div className="rounded-xl border border-border bg-card p-8 text-center space-y-4">
          <div className="mx-auto flex h-12 w-12 items-center justify-center rounded-full bg-primary/10 text-primary">
            <Sparkles className="h-6 w-6" />
          </div>
          <div className="space-y-1">
            <h2 className="text-xl font-semibold">Sign in to use Ask HireMe</h2>
            <p className="text-sm text-muted-foreground max-w-md mx-auto">
              Ask HireMe checks questions against stored job facts and your signed-in Career Profile for eligibility, missing skills, and matching projects.
            </p>
          </div>
          <Button onClick={openAuthModal} className="gap-2">
            Sign in
          </Button>
        </div>
      ) : !jobId ? (
        <div className="rounded-xl border border-border bg-card p-8 space-y-6">
          <div className="flex items-start gap-4">
            <div className="flex h-12 w-12 shrink-0 items-center justify-center rounded-xl bg-primary/10 text-primary">
              <FileSearch className="h-6 w-6" />
            </div>
            <div className="space-y-1">
              <h1 className="text-2xl font-bold tracking-tight">Ask HireMe</h1>
              <p className="text-sm text-muted-foreground leading-relaxed">
                Evidence-only contextual job research. Every claim references verifiable listing records, and limitations are declared upfront.
              </p>
            </div>
          </div>

          <div className="rounded-lg border border-border/70 bg-secondary/30 p-4 space-y-3">
            <h3 className="text-sm font-semibold text-foreground">Select a job to research</h3>
            <p className="text-xs text-muted-foreground">
              You can launch Ask HireMe directly from any job listing on the Explore page, or enter a Job ID below:
            </p>
            <form
              onSubmit={e => {
                e.preventDefault();
                if (lookupId.trim()) {
                  router.push(`/research?jobId=${encodeURIComponent(lookupId.trim())}`);
                }
              }}
              className="flex gap-2"
            >
              <input
                type="text"
                placeholder="Enter Job ID (e.g. from /jobs/[id])"
                value={lookupId}
                onChange={e => setLookupId(e.target.value)}
                className="flex-1 rounded-md border border-input bg-card px-3 py-1.5 text-xs text-foreground placeholder:text-muted-foreground focus:outline-none focus:ring-1 focus:ring-ring"
              />
              <Button type="submit" size="sm" disabled={!lookupId.trim()} className="text-xs">
                Inspect
              </Button>
            </form>
          </div>

          <div className="pt-2 text-center">
            <Link
              href="/explore"
              className="inline-flex items-center justify-center gap-2 rounded-md border border-input bg-background px-4 py-2 text-sm font-medium hover:bg-accent hover:text-accent-foreground transition-colors"
            >
              <Briefcase className="h-4 w-4" />
              <span>Browse Jobs in Explore</span>
            </Link>
          </div>
        </div>
      ) : (
        <AskHireMePanel key={`${currentUser.username}:${jobId}`} jobId={jobId} embedded={true} />
      )}
    </main>
  );
}

export default function ResearchPage() {
  return (
    <Suspense
      fallback={
        <div role="status" className="p-8 text-center text-sm text-muted-foreground">
          Loading research…
        </div>
      }
    >
      <ResearchContent />
    </Suspense>
  );
}
