'use client';

import React, { useEffect, useState } from 'react';
import Link from 'next/link';
import { ExternalLink, Trash2, Search, Bookmark } from 'lucide-react';
import { JobApplication } from '@/types/job';
import { deleteJobApplication, fetchJobApplications, updateApplicationStatus } from '@/lib/api';
import { usePreferences } from '@/context/PreferencesContext';
import { Button } from '@/components/ui/button';
import { Dialog, DialogContent, DialogDescription, DialogFooter, DialogHeader, DialogTitle } from '@/components/ui/dialog';
import { toast } from 'sonner';
import { CompanyLogo } from '@/components/ui/CompanyLogo';
import { linkApplicationResume, listResumeVersions, updateApplicationEvidence, type ResumeVersion } from '@/lib/resumes';

type ApplicationWithMaterials = JobApplication & {
  resume_version_id?: string;
  submission_evidence?: 'employer_page_opened' | 'user_reported' | 'confirmation_verified';
  confirmation_text?: string;
  confirmation_notes?: string;
  screening_answers?: Array<{ question?: string; answer?: string }>;
};

const EVIDENCE_LABELS = {
  employer_page_opened: 'Employer page opened',
  user_reported: 'Submission reported by you',
  confirmation_verified: 'Confirmation details saved (user supplied)',
};

const STATUS_LABELS: Record<JobApplication['status'], string> = {
  applied: 'Applied', interviewing: 'Interviewing', rejected: 'Rejected', offered: 'Offered', not_applied: 'Not applied',
  preparing: 'Preparing', screening: 'Screening', offer: 'Offer', accepted: 'Accepted', withdrawn: 'Withdrawn', closed: 'Closed',
};

function applicationDate(value: string) {
  const date = new Date(value);
  return Number.isNaN(date.getTime()) ? 'Date unavailable' : new Intl.DateTimeFormat(undefined, { month: 'short', day: 'numeric', year: 'numeric' }).format(date);
}

function ApplicationList({ username }: { username: string }) {
  const [applications, setApplications] = useState<ApplicationWithMaterials[]>([]);
  const [isLoading, setIsLoading] = useState(true);
  const [error, setError] = useState('');
  const [retry, setRetry] = useState(0);
  const [searchQuery, setSearchQuery] = useState('');
  const [statusFilter, setStatusFilter] = useState('all');
  const [removing, setRemoving] = useState<JobApplication | null>(null);
  const [isDeleting, setIsDeleting] = useState(false);
  const [deleteError, setDeleteError] = useState('');
  const [updating, setUpdating] = useState<string | null>(null);
  const [details, setDetails] = useState<ApplicationWithMaterials | null>(null);
  const [evidenceTier, setEvidenceTier] = useState<'employer_page_opened' | 'user_reported' | 'confirmation_verified'>('user_reported');
  const [confirmationText, setConfirmationText] = useState('');
  const [confirmationNotes, setConfirmationNotes] = useState('');
  const [savingEvidence, setSavingEvidence] = useState(false);
  const [availableVersions, setAvailableVersions] = useState<ResumeVersion[]>([]);
  const [selectedVersionId, setSelectedVersionId] = useState('');
  const [savingVersion, setSavingVersion] = useState(false);

  function openDetails(app: ApplicationWithMaterials) {
    setDetails(app);
    setEvidenceTier(app.submission_evidence ?? 'user_reported');
    setConfirmationText(app.confirmation_text ?? '');
    setConfirmationNotes(app.confirmation_notes ?? '');
    setSelectedVersionId(app.resume_version_id === 'default' ? '' : (app.resume_version_id ?? ''));
    setAvailableVersions([]);
    void listResumeVersions(app.job_id).then(setAvailableVersions).catch(() => toast.error('Could not load resume versions for this job.'));
  }

  async function saveLinkedVersion() {
    if (!details) return;
    setSavingVersion(true);
    try {
      const updated = await linkApplicationResume(details.id, selectedVersionId) as ApplicationWithMaterials;
      setApplications(previous => previous.map(item => item.id === updated.id ? updated : item));
      setDetails(updated);
      toast.success('Resume version linked');
    } catch {
      toast.error('Could not link this resume version.');
    } finally {
      setSavingVersion(false);
    }
  }

  async function saveEvidence() {
    if (!details) return;
    setSavingEvidence(true);
    try {
      const updated = await updateApplicationEvidence(details.id, { tier: evidenceTier, confirmationText, confirmationNotes }) as ApplicationWithMaterials;
      setApplications(previous => previous.map(item => item.id === updated.id ? updated : item));
      setDetails(updated);
      toast.success('Submission evidence updated');
    } catch {
      toast.error('Could not update submission evidence.');
    } finally {
      setSavingEvidence(false);
    }
  }

  async function changeStatus(app: JobApplication, status: JobApplication['status']) {
    if (updating) return;
    setUpdating(app.id);
    try {
      const updated = await updateApplicationStatus(app.id, status);
      setApplications(previous => previous.map(item => item.id === app.id ? updated : item));
      toast.success('Application status updated');
    } catch {
      toast.error('Could not update the application. Your previous status is unchanged.');
    } finally {
      setUpdating(null);
    }
  }

  function statusControl(app: JobApplication) {
    return <select aria-label={`Status for ${app.job_title} at ${app.company_name}`} value={app.status} disabled={updating !== null}
      onChange={event => void changeStatus(app, event.target.value as JobApplication['status'])}
      className="min-h-10 rounded-md border border-input bg-card px-2 text-sm">
      {Object.entries(STATUS_LABELS).filter(([value]) => !['not_applied', 'offered'].includes(value) || value === app.status)
        .map(([value, label]) => <option key={value} value={value}>{label}</option>)}
    </select>;
  }

  useEffect(() => {
    let alive = true;
    async function load() {
      setIsLoading(true);
      setError('');
      try {
        const data = await fetchJobApplications(username);
        if (alive) setApplications(data as ApplicationWithMaterials[]);
      } catch {
        if (alive) setError('Applications could not be loaded. Check your connection and try again.');
      } finally {
        if (alive) setIsLoading(false);
      }
    }
    void load();
    return () => { alive = false; };
  }, [username, retry]);

  const filteredApplications = applications.filter(app => {
    const query = searchQuery.trim().toLowerCase();
    return (!query || app.job_title.toLowerCase().includes(query) || app.company_name.toLowerCase().includes(query)) &&
      (statusFilter === 'all' || app.status === statusFilter);
  });

  async function confirmDelete() {
    if (!removing || isDeleting) return;
    setIsDeleting(true);
    setDeleteError('');
    try {
      const success = await deleteJobApplication(removing.id, username);
      if (!success) throw new Error('Removal failed');
      setApplications(previous => previous.filter(app => app.id !== removing.id));
      toast.success('Application removed');
      setRemoving(null);
    } catch {
      setDeleteError('The application could not be removed. Try again.');
    } finally {
      setIsDeleting(false);
    }
  }

  function removeButton(app: JobApplication) {
    return (
      <Button variant="ghost" size="icon" aria-label={`Remove ${app.job_title} from applications`} onClick={() => { setDeleteError(''); setRemoving(app); }} className="text-muted-foreground hover:text-destructive">
        <Trash2 aria-hidden="true" className="size-4" />
      </Button>
    );
  }

  return (
    <>
      <div className="flex flex-col gap-4 border-b border-border pb-6 sm:flex-row sm:items-end">
        <div className="w-full sm:max-w-md">
          <label htmlFor="application-search" className="mb-2 block text-sm font-medium">Search applications</label>
          <div className="relative">
            <Search aria-hidden="true" className="absolute left-3 top-3 size-4 text-muted-foreground" />
            <input id="application-search" type="search" name="application-search" placeholder="Role title or company…" value={searchQuery} onChange={event => setSearchQuery(event.target.value)} className="h-10 w-full rounded-lg border border-input bg-card pl-9 pr-3 text-sm" />
          </div>
        </div>
        <div className="w-full sm:w-44">
          <label htmlFor="application-status" className="mb-2 block text-sm font-medium">Status</label>
          <select id="application-status" value={statusFilter} onChange={event => setStatusFilter(event.target.value)} className="h-10 w-full rounded-lg border border-input bg-card px-3 text-sm text-foreground">
            <option value="all">All statuses</option>
            {Object.entries(STATUS_LABELS).map(([status, label]) => <option key={status} value={status}>{label}</option>)}
          </select>
        </div>
        {!isLoading && !error && <p aria-live="polite" className="text-sm text-muted-foreground sm:mb-2 sm:ml-auto">{filteredApplications.length} {filteredApplications.length === 1 ? 'application' : 'applications'}</p>}
      </div>

      {isLoading ? (
        <div role="status" className="space-y-3 py-6">
          <span className="sr-only">Loading applications…</span>
          {[1, 2, 3].map(index => <div key={index} className="h-20 animate-pulse rounded-lg border border-border bg-secondary" />)}
        </div>
      ) : error ? (
        <div className="rounded-lg border border-border bg-card p-6">
          <p role="alert" className="text-sm">{error}</p>
          <Button variant="outline" className="mt-4" onClick={() => setRetry(value => value + 1)}>Try again</Button>
        </div>
      ) : filteredApplications.length === 0 ? (
        <div className="rounded-lg border border-border bg-card px-6 py-12 text-center">
          <h2 className="text-lg font-semibold">{applications.length ? 'No matching applications' : 'No applications recorded yet'}</h2>
          <p className="mx-auto mt-2 max-w-md text-sm leading-relaxed text-muted-foreground">
            {applications.length ? 'Try another title or company, or clear your filters.' : 'After applying on an employer’s site, confirm your submission in HireMe to keep a record here.'}
          </p>
          {applications.length ? <Button variant="outline" className="mt-5" onClick={() => { setSearchQuery(''); setStatusFilter('all'); }}>Clear filters</Button> : <Link href="/explore" className="mt-5 inline-flex min-h-10 items-center rounded-lg bg-primary px-4 text-sm font-medium text-primary-foreground hover:bg-primary/90">Browse jobs</Link>}
        </div>
      ) : (
        <>
          <div className="hidden overflow-x-auto rounded-lg border border-border bg-card md:block">
            <table className="w-full text-left text-sm">
              <caption className="sr-only">Your recorded applications</caption>
              <thead className="border-b border-border bg-secondary/50 text-muted-foreground">
                <tr><th scope="col" className="px-5 py-3 font-medium">Role and company</th><th scope="col" className="px-4 py-3 font-medium">Status</th><th scope="col" className="px-4 py-3 font-medium">Applied</th><th scope="col" className="px-4 py-3 text-right font-medium">Actions</th></tr>
              </thead>
              <tbody className="divide-y divide-border">
                {filteredApplications.map(app => (
                  <tr key={app.id}>
                    <td className="max-w-sm px-5 py-4"><div className="flex items-center gap-3"><CompanyLogo name={app.company_name} logoUrl={app.company_logo_url} size="sm" /><div className="min-w-0"><Link href={`/jobs/${encodeURIComponent(app.job_id)}?returnTo=%2Fhistory`} className="font-medium leading-snug hover:underline">{app.job_title}</Link><p className="mt-1 text-muted-foreground">{app.company_name}</p></div></div></td>
                    <td className="px-4 py-4">{statusControl(app)}</td>
                    <td className="whitespace-nowrap px-4 py-4 tabular-nums text-muted-foreground"><time dateTime={app.applied_at}>{applicationDate(app.applied_at)}</time></td>
                    <td className="px-4 py-4"><div className="flex items-center justify-end gap-2"><Link href={`/interviews/new?jobId=${encodeURIComponent(app.job_id)}&applicationId=${encodeURIComponent(app.id)}`} className="inline-flex min-h-8 items-center rounded-md border border-input bg-background px-2.5 py-1 text-xs font-medium hover:bg-secondary hover:text-foreground">Mock Interview</Link><Button variant="outline" size="sm" onClick={() => openDetails(app)}>Materials</Button><a href={app.apply_url} target="_blank" rel="noopener noreferrer" className="inline-flex min-h-10 items-center gap-1.5 rounded-lg px-2 text-muted-foreground hover:text-foreground">Employer site <ExternalLink aria-hidden="true" className="size-3.5" /><span className="sr-only"> (opens in a new tab)</span></a>{removeButton(app)}</div></td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
          <ul className="divide-y divide-border rounded-lg border border-border bg-card md:hidden">
            {filteredApplications.map(app => <li key={app.id} className="p-4"><div className="flex items-start gap-3"><CompanyLogo name={app.company_name} logoUrl={app.company_logo_url} size="sm" /><div className="min-w-0 flex-1"><Link href={`/jobs/${encodeURIComponent(app.job_id)}?returnTo=%2Fhistory`} className="font-medium leading-snug hover:underline">{app.job_title}</Link><p className="mt-1 text-sm text-muted-foreground">{app.company_name}</p></div>{removeButton(app)}</div><div className="mt-4 flex flex-wrap items-center justify-between gap-3 text-xs text-muted-foreground"><span>{statusControl(app)} · <time dateTime={app.applied_at}>{applicationDate(app.applied_at)}</time></span><div className="flex items-center gap-2"><Link href={`/interviews/new?jobId=${encodeURIComponent(app.job_id)}&applicationId=${encodeURIComponent(app.id)}`} className="inline-flex min-h-8 items-center rounded-md border border-input bg-background px-2.5 py-1 text-xs font-medium hover:bg-secondary hover:text-foreground">Mock Interview</Link><a href={app.apply_url} target="_blank" rel="noopener noreferrer" className="inline-flex min-h-10 items-center gap-1.5 hover:text-foreground">Employer site <ExternalLink aria-hidden="true" className="size-3.5" /><span className="sr-only"> (opens in a new tab)</span></a><Button variant="outline" size="sm" onClick={() => openDetails(app)}>Materials</Button></div></div></li>)}
          </ul>
        </>
      )}

      <Dialog open={Boolean(removing)} onOpenChange={open => { if (!open && !isDeleting) setRemoving(null); }}>
        <DialogContent>
          <DialogHeader><DialogTitle>Remove this application?</DialogTitle><DialogDescription>{removing?.job_title} at {removing?.company_name} will be removed from your records. This does not withdraw your application with the employer.</DialogDescription></DialogHeader>
          {deleteError && <p role="alert" className="text-sm text-destructive">{deleteError}</p>}
          <DialogFooter><Button variant="outline" disabled={isDeleting} onClick={() => setRemoving(null)}>Keep application</Button><Button variant="destructive" disabled={isDeleting} onClick={confirmDelete}>{isDeleting ? 'Removing…' : 'Remove application'}</Button></DialogFooter>
        </DialogContent>
      </Dialog>
      <Dialog open={Boolean(details)} onOpenChange={open => { if (!open && !savingEvidence) setDetails(null); }}>
        <DialogContent className="max-h-[85vh] overflow-y-auto">
          <DialogHeader><DialogTitle>Application materials</DialogTitle><DialogDescription>{details?.job_title} at {details?.company_name}. Keep the evidence level aligned with what you can confirm.</DialogDescription></DialogHeader>
          {details && <div className="space-y-4 text-sm">
            <div className="space-y-2"><label htmlFor="linked-resume-version" className="block font-medium">Resume version used</label><select id="linked-resume-version" value={selectedVersionId} onChange={event => setSelectedVersionId(event.target.value)} className="min-h-10 w-full rounded-md border border-input bg-background px-3"><option value="">No saved version linked</option>{availableVersions.map(version => <option key={version.id} value={version.id}>{version.template} · {new Date(version.createdAt).toLocaleDateString()} · {version.id.slice(-8)}</option>)}</select><Button variant="outline" size="sm" disabled={savingVersion} onClick={() => void saveLinkedVersion()}>{savingVersion ? 'Saving…' : 'Save resume link'}</Button><p className="text-xs text-muted-foreground">Choose only the file you actually submitted.</p></div>
            <div><p className="font-medium">Screening answers</p>{details.screening_answers?.length ? <ul className="mt-1 space-y-2">{details.screening_answers.map((answer, index) => <li key={index}><strong>{answer.question || `Question ${index + 1}`}</strong><p className="whitespace-pre-wrap text-muted-foreground">{answer.answer || 'No answer saved'}</p></li>)}</ul> : <p className="mt-1 text-muted-foreground">No screening answers saved.</p>}</div>
            <div className="space-y-2"><label htmlFor="evidence-tier" className="block font-medium">Submission evidence</label><select id="evidence-tier" value={evidenceTier} onChange={event => setEvidenceTier(event.target.value as typeof evidenceTier)} className="min-h-10 w-full rounded-md border border-input bg-background px-3">{Object.entries(EVIDENCE_LABELS).map(([value, label]) => <option key={value} value={value}>{label}</option>)}</select></div>
            <div className="space-y-2"><label htmlFor="confirmation-text" className="block font-medium">Confirmation reference or text</label><textarea id="confirmation-text" value={confirmationText} onChange={event => setConfirmationText(event.target.value)} maxLength={2000} rows={3} className="w-full rounded-md border border-input bg-background p-2" /></div>
            <div className="space-y-2"><label htmlFor="confirmation-notes" className="block font-medium">Private notes</label><textarea id="confirmation-notes" value={confirmationNotes} onChange={event => setConfirmationNotes(event.target.value)} maxLength={2000} rows={3} className="w-full rounded-md border border-input bg-background p-2" /></div>
          </div>}
          <DialogFooter><Button variant="outline" onClick={() => setDetails(null)}>Close</Button><Button disabled={savingEvidence} onClick={() => void saveEvidence()}>{savingEvidence ? 'Saving…' : 'Save evidence'}</Button></DialogFooter>
        </DialogContent>
      </Dialog>
    </>
  );
}

export default function ApplicationHistoryPage() {
  const { currentUser, isHydrated, openAuthModal } = usePreferences();
  return (
    <div className="mx-auto w-full max-w-7xl space-y-6 px-4 py-8 sm:px-6 lg:px-8">
      <div className="flex flex-col justify-between gap-4 border-b border-border pb-6 sm:flex-row sm:items-center">
        <div><h1 className="text-2xl font-semibold tracking-tight sm:text-3xl">Applications</h1><p className="mt-2 text-sm text-muted-foreground">A record of the applications you have confirmed.</p></div>
        <Link href="/saved-roles" className="inline-flex min-h-10 items-center gap-2 self-start rounded-lg border border-border bg-card px-4 text-sm font-medium hover:bg-secondary"><Bookmark aria-hidden="true" className="size-4" />Saved jobs</Link>
      </div>
      {!isHydrated ? <p role="status" className="text-sm text-muted-foreground">Loading applications…</p> : !currentUser ? <div className="rounded-lg border border-border bg-card p-6"><h2 className="text-lg font-semibold">Sign in to view your applications</h2><p className="mt-2 text-sm text-muted-foreground">Keep your application records together in your account.</p><Button className="mt-4" onClick={openAuthModal}>Sign in</Button></div> : <ApplicationList key={currentUser.username} username={currentUser.username} />}
    </div>
  );
}
