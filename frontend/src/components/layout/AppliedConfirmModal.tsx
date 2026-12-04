'use client';

import React, { useEffect, useState } from 'react';
import { ExternalLink } from 'lucide-react';
import { Button } from '@/components/ui/button';
import { Dialog, DialogContent, DialogDescription, DialogHeader, DialogTitle } from '@/components/ui/dialog';
import { usePreferences } from '@/context/PreferencesContext';
import {
  clearPendingApplication,
  getPendingApplication,
  PendingApplicationData,
  recordJobApplication,
} from '@/lib/api';
import { toast } from 'sonner';
import { CompanyLogo } from '@/components/ui/CompanyLogo';
import { fetchResumeLibrary, listResumeVersions, type LibraryResume, type ResumeVersion } from '@/lib/resumes';

export function AppliedConfirmModal() {
  const { currentUser, isHydrated } = usePreferences();
  if (!isHydrated || !currentUser) return null;
  return <ApplicationConfirmation key={currentUser.username} username={currentUser.username} />;
}

function ApplicationConfirmation({ username }: { username: string }) {
  const [pending, setPending] = useState<PendingApplicationData | null>(null);
  const [isSubmitting, setIsSubmitting] = useState(false);
  const [error, setError] = useState('');
  const [versions, setVersions] = useState<ResumeVersion[]>([]);
  const [libraryResumes, setLibraryResumes] = useState<LibraryResume[]>([]);
  const [selectedVersionId, setSelectedVersionId] = useState('');
  const [loadingVersions, setLoadingVersions] = useState(false);

  useEffect(() => {
    const timers = new Set<ReturnType<typeof setTimeout>>();
    const checkForPending = () => {
      if (document.visibilityState !== 'visible') return;
      const data = getPendingApplication();
      // Pending applications belong to the account that opened the employer site.
      if (data?.username === username) setPending(data);
    };
    const scheduleCheck = () => {
      const timer = setTimeout(() => { timers.delete(timer); checkForPending(); }, 400);
      timers.add(timer);
    };
    window.addEventListener('focus', scheduleCheck);
    document.addEventListener('visibilitychange', scheduleCheck);
    scheduleCheck();
    return () => {
      timers.forEach(clearTimeout);
      window.removeEventListener('focus', scheduleCheck);
      document.removeEventListener('visibilitychange', scheduleCheck);
    };
  }, [username]);

  useEffect(() => {
    if (!pending) return;
    let alive = true;
    setVersions([]);
    setLibraryResumes([]);
    setSelectedVersionId('');
    setLoadingVersions(true);
    Promise.all([
      listResumeVersions(pending.jobId).catch(() => []),
      fetchResumeLibrary().catch(() => []),
    ]).then(([items, lib]) => {
      if (!alive) return;
      setVersions(items);
      setLibraryResumes(lib);
      if (items.length > 0) {
        setSelectedVersionId(items[0].id);
      } else {
        const primary = lib.find((r) => r.isPrimary) ?? lib[0];
        if (primary) setSelectedVersionId(primary.id);
      }
    }).catch(() => {
      // Resume selection is optional; application confirmation remains available.
    }).finally(() => { if (alive) setLoadingVersions(false); });
    return () => { alive = false; };
  }, [pending?.jobId]);

  const dismiss = () => {
    if (isSubmitting) return;
    const latest = getPendingApplication();
    if (latest?.timestamp === pending?.timestamp && latest?.jobId === pending?.jobId) {
      clearPendingApplication();
    }
    setPending(null);
    setError('');
  };

  const handleConfirm = async () => {
    if (!pending || pending.username !== username || isSubmitting) return;
    setIsSubmitting(true);
    setError('');
    try {
      await recordJobApplication({
        username,
        jobId: pending.jobId,
        jobTitle: pending.jobTitle,
        companyName: pending.companyName,
        companyLogoUrl: pending.companyLogoUrl,
        applyUrl: pending.applyUrl,
        status: 'applied',
        resume_version_id: selectedVersionId,
      });
      const latest = getPendingApplication();
      if (latest?.timestamp === pending.timestamp && latest.jobId === pending.jobId) {
        clearPendingApplication();
      }
      setPending(null);
      toast.success('Application added to your history');
    } catch {
      setError('Your application was not recorded. Try again when the connection is available.');
    } finally {
      setIsSubmitting(false);
    }
  };

  return (
    <Dialog open={pending !== null} onOpenChange={open => { if (!open) dismiss(); }}>
      <DialogContent showCloseButton={false} className="sm:max-w-md p-6 space-y-2" aria-busy={isSubmitting}>
        <DialogHeader>
          <DialogTitle className="text-xl font-semibold leading-snug">Did you submit an application?</DialogTitle>
          <DialogDescription>Only add this job to your application history after you submit it on the employer’s website.</DialogDescription>
        </DialogHeader>
        {pending && (
          <div className="flex items-start gap-3 rounded-lg border border-border p-4">
            <CompanyLogo name={pending.companyName} logoUrl={pending.companyLogoUrl} size="sm" />
            <div className="min-w-0 space-y-1">
              <p className="text-sm font-medium break-words">{pending.jobTitle}</p>
              <p className="text-sm text-muted-foreground">{pending.companyName}</p>
              <a href={pending.applyUrl} target="_blank" rel="noopener noreferrer" className="inline-flex items-center gap-1 text-sm text-primary underline underline-offset-4">
                Employer website <ExternalLink aria-hidden="true" className="size-3.5" />
              </a>
            </div>
          </div>
        )}
        {pending && <div className="space-y-2">
          <label htmlFor="applied-resume-version" className="block text-sm font-medium">Resume used for this application</label>
          <select id="applied-resume-version" value={selectedVersionId} onChange={event => setSelectedVersionId(event.target.value)} disabled={isSubmitting || loadingVersions} className="min-h-10 w-full rounded-md border border-input bg-background px-3 text-sm">
            <option value="">No saved resume selected</option>
            {versions.length > 0 && (
              <optgroup label="Tailored Versions for This Role">
                {versions.map(version => <option key={version.id} value={version.id}>{version.template === 'compact' ? 'Compact' : 'Classic'} · {new Date(version.createdAt).toLocaleDateString()} · {version.id.slice(-8)}</option>)}
              </optgroup>
            )}
            {libraryResumes.length > 0 && (
              <optgroup label="Saved Library Resumes">
                {libraryResumes.map(resume => <option key={resume.id} value={resume.id}>{resume.fileName}{resume.isPrimary ? ' (Primary)' : ''}</option>)}
              </optgroup>
            )}
          </select>
          <p className="text-xs text-muted-foreground">Select your uploaded resume or create a role-tailored export in <a href={`/resumes?jobId=${encodeURIComponent(pending.jobId)}`} className="underline underline-offset-2">Resume Studio</a>.</p>
        </div>}
        {error && <p role="alert" className="text-sm text-destructive">{error}</p>}
        <div className="flex flex-col-reverse sm:flex-row gap-3 pt-2">
          <Button type="button" variant="outline" disabled={isSubmitting} onClick={dismiss} className="flex-1">Not yet</Button>
          <Button type="button" disabled={isSubmitting} onClick={handleConfirm} className="flex-1">{isSubmitting ? 'Recording…' : 'Yes, I applied'}</Button>
        </div>
      </DialogContent>
    </Dialog>
  );
}
