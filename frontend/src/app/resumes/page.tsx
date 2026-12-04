'use client';

import { Suspense, useCallback, useEffect, useState } from 'react';
import Link from 'next/link';
import {
  Bot,
  ClipboardPaste,
  Eye,
  FileText,
  FolderOpen,
  Loader2,
  Trash2,
  UploadCloud,
} from 'lucide-react';
import { usePreferences } from '@/context/PreferencesContext';
import { Button } from '@/components/ui/button';
import {
  Dialog,
  DialogContent,
  DialogDescription,
  DialogFooter,
  DialogHeader,
  DialogTitle,
} from '@/components/ui/dialog';
import { ResumeAnalyzerChat } from '@/components/resumes/ResumeAnalyzerChat';
import {
  deleteLibraryResume,
  fetchResumeLibrary,
  pasteLibraryResume,
  uploadLibraryResume,
  type LibraryResume,
} from '@/lib/resumes';

type StudioTab = 'analyzer' | 'library';

function MyResumesManager({
  resumes,
  loading,
  onLibraryUpdated,
  onAnalyzeResume,
  onPreviewResume,
}: {
  resumes: LibraryResume[];
  loading: boolean;
  onLibraryUpdated: () => Promise<void>;
  onAnalyzeResume: (resume: LibraryResume) => void;
  onPreviewResume: (resume: LibraryResume) => void;
}) {
  const [mode, setMode] = useState<'upload' | 'paste'>('upload');
  const [pasteName, setPasteName] = useState('');
  const [pasteText, setPasteText] = useState('');
  const [busy, setBusy] = useState(false);
  const [deletingId, setDeletingId] = useState<string | null>(null);
  const [statusMessage, setStatusMessage] = useState('');
  const [error, setError] = useState('');

  async function handleFileUpload(file: File | null) {
    if (!file) return;
    setBusy(true);
    setError('');
    setStatusMessage('');
    try {
      const saved = await uploadLibraryResume(file);
      await onLibraryUpdated();
      setStatusMessage(`Added "${saved.fileName}" (${saved.extractedSkills.length} skills extracted).`);
    } catch (err) {
      setError(err instanceof Error ? err.message : 'Could not upload that resume.');
    } finally {
      setBusy(false);
    }
  }

  async function handlePasteSubmit(e: React.FormEvent) {
    e.preventDefault();
    if (!pasteText.trim()) return;
    setBusy(true);
    setError('');
    setStatusMessage('');
    try {
      const saved = await pasteLibraryResume({
        resumeText: pasteText,
        fileName: pasteName.trim() || 'pasted_resume.txt',
      });
      setPasteName('');
      setPasteText('');
      await onLibraryUpdated();
      setStatusMessage(`Saved "${saved.fileName}" (${saved.extractedSkills.length} skills extracted).`);
    } catch (err) {
      setError(err instanceof Error ? err.message : 'Could not parse and save pasted resume.');
    } finally {
      setBusy(false);
    }
  }

  async function handleDelete(resume: LibraryResume) {
    setDeletingId(resume.id);
    setError('');
    setStatusMessage('');
    try {
      await deleteLibraryResume(resume.id);
      await onLibraryUpdated();
      setStatusMessage(`Removed "${resume.fileName}".`);
    } catch (err) {
      setError(err instanceof Error ? err.message : 'Could not remove that resume.');
    } finally {
      setDeletingId(null);
    }
  }

  return (
    <div className="space-y-6">
      {/* Add Resume Card */}
      <section className="rounded-xl border border-border bg-card p-5 space-y-4">
        <div className="flex flex-wrap items-center justify-between gap-3">
          <div>
            <h2 className="text-base font-semibold">Add a resume to your library</h2>
            <p className="text-xs text-muted-foreground">
              Upload a PDF or UTF-8 TXT file, or paste your resume text. Resumes added during onboarding or in Settings appear here automatically.
            </p>
          </div>
          <div className="inline-flex rounded-lg border border-border bg-muted/40 p-1 text-xs">
            <button
              type="button"
              onClick={() => setMode('upload')}
              className={`inline-flex min-h-10 items-center gap-1.5 rounded-md px-3 py-1.5 font-medium transition-colors focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-ring ${
                mode === 'upload' ? 'bg-background text-foreground shadow-xs' : 'text-muted-foreground hover:text-foreground'
              }`}
            >
              <UploadCloud className="size-3.5" />
              Upload file
            </button>
            <button
              type="button"
              onClick={() => setMode('paste')}
              className={`inline-flex min-h-10 items-center gap-1.5 rounded-md px-3 py-1.5 font-medium transition-colors focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-ring ${
                mode === 'paste' ? 'bg-background text-foreground shadow-xs' : 'text-muted-foreground hover:text-foreground'
              }`}
            >
              <ClipboardPaste className="size-3.5" />
              Paste text
            </button>
          </div>
        </div>

        {mode === 'upload' ? (
          <label className="flex cursor-pointer flex-col items-center justify-center gap-2 rounded-xl border border-dashed border-primary/40 bg-primary/5 p-6 text-center transition-colors hover:border-primary hover:bg-primary/10 focus-within:ring-2 focus-within:ring-ring">
            <UploadCloud className="size-7 text-primary" />
            <div className="space-y-1">
              <p className="text-sm font-medium text-foreground">
                {busy ? 'Extracting text and skills…' : 'Choose a PDF or TXT resume'}
              </p>
              <p className="text-xs text-muted-foreground">Selectable PDF or UTF-8 TXT, up to 10 MB</p>
            </div>
            <input
              type="file"
              accept=".pdf,.txt"
              disabled={busy}
              className="sr-only"
              onChange={(e) => {
                const file = e.target.files?.[0] ?? null;
                void handleFileUpload(file);
                e.target.value = '';
              }}
            />
          </label>
        ) : (
          <form onSubmit={handlePasteSubmit} className="space-y-3">
            <div>
              <label htmlFor="library-paste-name" className="mb-1 block text-xs font-medium">
                Resume label
              </label>
              <input
                id="library-paste-name"
                type="text"
                value={pasteName}
                onChange={(e) => setPasteName(e.target.value)}
                placeholder="e.g. Fullstack_Resume_2026.txt"
                className="min-h-10 w-full rounded-md border border-input bg-background px-3 text-sm focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-ring"
              />
            </div>
            <div>
              <label htmlFor="library-paste-text" className="mb-1 block text-xs font-medium">
                Resume text
              </label>
              <textarea
                id="library-paste-text"
                value={pasteText}
                onChange={(e) => setPasteText(e.target.value)}
                rows={7}
                required
                placeholder="Paste your plain-text or markdown resume here…"
                className="w-full rounded-md border border-input bg-background p-3 font-mono text-xs focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-ring"
              />
            </div>
            <Button type="submit" disabled={busy || !pasteText.trim()} className="gap-2">
              <ClipboardPaste className="size-4" />
              {busy ? 'Saving…' : 'Save & extract skills'}
            </Button>
          </form>
        )}

        {statusMessage && (
          <p role="status" className="rounded-lg border border-emerald-500/30 bg-emerald-500/10 px-3.5 py-2.5 text-xs text-emerald-700 dark:text-emerald-300">
            {statusMessage}
          </p>
        )}
        {error && (
          <p role="alert" className="rounded-lg border border-destructive/30 bg-destructive/10 px-3.5 py-2.5 text-xs text-destructive">
            {error}
          </p>
        )}
      </section>

      {/* Saved Resumes List */}
      <section className="space-y-3" aria-labelledby="saved-resumes-heading">
        <div className="flex items-center justify-between">
          <h2 id="saved-resumes-heading" className="text-lg font-semibold">
            Saved resumes ({resumes.length})
          </h2>
        </div>

        {loading ? (
          <div className="flex items-center gap-2 rounded-xl border border-border bg-card p-6 text-sm text-muted-foreground">
            <Loader2 className="size-4 animate-spin" />
            <span>Loading your resume library…</span>
          </div>
        ) : resumes.length === 0 ? (
          <div className="rounded-xl border border-dashed border-border bg-card p-8 text-center text-sm text-muted-foreground">
            You haven&apos;t uploaded a resume yet. Upload a PDF/TXT or paste your resume above to unlock ResumeLens AI audits.
          </div>
        ) : (
          <div className="grid gap-4 md:grid-cols-2">
            {resumes.map((resume) => (
              <article
                key={resume.id}
                className="flex flex-col justify-between rounded-xl border border-border bg-card p-5 space-y-4"
              >
                <div className="space-y-3">
                  <div className="flex items-start justify-between gap-2">
                    <div className="flex min-w-0 items-center gap-2.5">
                      <div className="flex size-9 shrink-0 items-center justify-center rounded-lg bg-primary/10 text-primary">
                        <FileText className="size-4" />
                      </div>
                      <div className="min-w-0">
                        <h3 className="truncate text-sm font-semibold text-foreground">{resume.fileName}</h3>
                        <p className="text-xs text-muted-foreground">
                          {resume.extractedSkills.length} extracted skills ·{' '}
                          {resume.resumeText.split(/\s+/).filter(Boolean).length} words
                        </p>
                      </div>
                    </div>

                    <div className="flex shrink-0 items-center gap-1.5">
                      {(resume.isPrimary || resume.source === 'onboarding' || resume.source === 'profile') && (
                        <span className="rounded-full bg-primary/10 px-2.5 py-0.5 text-xs font-semibold text-primary">
                          {resume.source === 'onboarding' ? 'Onboarding' : 'Primary'}
                        </span>
                      )}
                    </div>
                  </div>

                  {resume.extractedSkills.length > 0 && (
                    <div className="flex flex-wrap gap-1.5">
                      {resume.extractedSkills.slice(0, 10).map((skill) => (
                        <span
                          key={skill}
                          className="rounded-md border border-border bg-secondary/50 px-2 py-0.5 text-xs font-medium text-foreground"
                        >
                          {skill}
                        </span>
                      ))}
                      {resume.extractedSkills.length > 10 && (
                        <span className="px-1.5 py-0.5 text-xs text-muted-foreground">
                          +{resume.extractedSkills.length - 10} more
                        </span>
                      )}
                    </div>
                  )}

                  {resume.resumeText && (
                    <p className="line-clamp-3 rounded-lg bg-muted/40 p-2.5 font-mono text-xs text-muted-foreground">
                      {resume.resumeText}
                    </p>
                  )}
                </div>

                <div className="flex flex-wrap items-center justify-between gap-2 border-t border-border pt-3">
                  <div className="flex flex-wrap items-center gap-2">
                    <Button
                      type="button"
                      size="sm"
                      onClick={() => onAnalyzeResume(resume)}
                      className="min-h-10 gap-1.5 text-xs"
                    >
                      <Bot className="size-3.5" />
                      Audit with ResumeLens AI
                    </Button>
                    <Button
                      type="button"
                      variant="outline"
                      size="sm"
                      onClick={() => onPreviewResume(resume)}
                      className="min-h-10 gap-1.5 text-xs"
                    >
                      <Eye className="size-3.5" />
                      Preview
                    </Button>
                  </div>

                  {resume.id !== 'profile-primary' && resume.id !== 'profile' && (
                    <Button
                      type="button"
                      variant="ghost"
                      size="sm"
                      disabled={deletingId === resume.id}
                      onClick={() => void handleDelete(resume)}
                      className="min-h-10 gap-1 text-xs text-destructive hover:bg-destructive/10 hover:text-destructive"
                    >
                      <Trash2 className="size-3.5" />
                      {deletingId === resume.id ? 'Removing…' : 'Delete'}
                    </Button>
                  )}
                </div>
              </article>
            ))}
          </div>
        )}
      </section>
    </div>
  );
}

function ResumeStudioContent() {
  const { currentUser, isHydrated, openAuthModal } = usePreferences();

  const [activeTab, setActiveTab] = useState<StudioTab>('analyzer');
  const [resumes, setResumes] = useState<LibraryResume[]>([]);
  const [loadingResumes, setLoadingResumes] = useState(true);
  const [libraryError, setLibraryError] = useState('');
  const [preselectedForChat, setPreselectedForChat] = useState<LibraryResume | null>(null);
  const [previewTarget, setPreviewTarget] = useState<LibraryResume | null>(null);

  const loadLibrary = useCallback(async (signal?: AbortSignal) => {
    if (!currentUser) {
      setResumes([]);
      setLoadingResumes(false);
      return;
    }
    setLoadingResumes(true);
    setLibraryError('');
    try {
      const list = await fetchResumeLibrary(signal);
      if (!signal?.aborted) setResumes(list);
    } catch (err) {
      if (!signal?.aborted) {
        setLibraryError(err instanceof Error ? err.message : 'Could not load your saved resumes.');
      }
    } finally {
      if (!signal?.aborted) setLoadingResumes(false);
    }
  }, [currentUser]);

  useEffect(() => {
    const controller = new AbortController();
    void loadLibrary(controller.signal);
    return () => controller.abort();
  }, [loadLibrary]);

  const primaryResume =
    resumes.find((r) => r.isPrimary || r.source === 'onboarding' || r.source === 'profile') ?? resumes[0] ?? null;

  return (
    <main className="mx-auto w-full max-w-6xl space-y-6 px-4 py-8 sm:px-6">
      {/* Page Header */}
      <header className="flex flex-col gap-3 sm:flex-row sm:items-end sm:justify-between">
        <div className="space-y-1.5">
          <h1 className="text-3xl font-medium tracking-[-0.015em]">
            Audit and manage your resumes
          </h1>
          <p className="max-w-2xl text-sm text-muted-foreground">
            Compare your saved resumes against target roles or job descriptions in ResumeLens AI
          </p>
        </div>

        <div className="flex flex-wrap items-center gap-4 text-sm">
          <Link href="/explore" className="rounded-sm text-primary underline underline-offset-4 focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-ring">
            Browse jobs
          </Link>
          <Link href="/profile" className="rounded-sm text-primary underline underline-offset-4 focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-ring">
            Account &amp; Settings
          </Link>
        </div>
      </header>

      {!isHydrated ? (
        <p role="status" className="text-sm text-muted-foreground">
          Loading account…
        </p>
      ) : !currentUser ? (
        <div className="space-y-3 rounded-xl border border-border bg-card p-6">
          <h2 className="text-lg font-semibold">Sign in to open Resume Studio</h2>
          <p className="text-sm text-muted-foreground">
            Access your uploaded resumes and run ResumeLens AI audits against target roles.
          </p>
          <Button onClick={openAuthModal}>Sign in</Button>
        </div>
      ) : (
        <div className="space-y-6">
          {/* Active Resume Summary Strip */}
          <section
            aria-label="Active resume summary"
            className="flex flex-col gap-3 rounded-xl border border-border bg-card p-4 sm:flex-row sm:items-center sm:justify-between"
          >
            {loadingResumes ? (
              <div className="flex items-center gap-2 text-xs text-muted-foreground">
                <Loader2 className="size-4 animate-spin" />
                <span>Syncing your resumes…</span>
              </div>
            ) : primaryResume ? (
              <>
                <div className="flex min-w-0 items-center gap-3">
                  <div className="flex size-10 shrink-0 items-center justify-center rounded-lg border border-primary/20 bg-primary/10 text-primary">
                    <FileText className="size-5" />
                  </div>
                  <div className="min-w-0">
                    <div className="flex flex-wrap items-center gap-2">
                      <span className="truncate text-sm font-semibold text-foreground">
                        {primaryResume.fileName}
                      </span>
                      <span className="rounded-full bg-primary/10 px-2 py-0.5 text-xs font-medium text-primary">
                        {resumes.length === 1 ? 'Active Resume' : `${resumes.length} Resumes Saved`}
                      </span>
                    </div>
                    <p className="text-xs text-muted-foreground">
                      {primaryResume.extractedSkills.length} extracted skills
                      {primaryResume.inferredSeniority ? ` · ${primaryResume.inferredSeniority} level` : ''}
                      {primaryResume.experienceYears !== null && primaryResume.experienceYears !== undefined
                        ? ` · ${primaryResume.experienceYears}+ yrs exp`
                        : ''}
                    </p>
                  </div>
                </div>

                <div className="flex flex-wrap items-center gap-2">
                  <Button
                    type="button"
                    variant="outline"
                    size="sm"
                    onClick={() => setPreviewTarget(primaryResume)}
                    className="min-h-10 gap-1.5 text-xs"
                  >
                    <Eye className="size-3.5" />
                    Preview
                  </Button>
                  <Button
                    type="button"
                    variant="outline"
                    size="sm"
                    onClick={() => setActiveTab('library')}
                    className="min-h-10 gap-1.5 text-xs"
                  >
                    <FolderOpen className="size-3.5" />
                    My Resumes ({resumes.length})
                  </Button>
                </div>
              </>
            ) : (
              <div className="flex w-full flex-wrap items-center justify-between gap-3">
                <p className="text-sm text-muted-foreground">
                  No resume uploaded yet. Add one in My Resumes or directly inside ResumeLens AI.
                </p>
                <Button type="button" size="sm" onClick={() => setActiveTab('library')} className="min-h-10">
                  Upload or paste resume
                </Button>
              </div>
            )}
          </section>

          {libraryError && (
            <p role="alert" className="rounded-lg border border-destructive/30 bg-destructive/10 px-4 py-2.5 text-xs text-destructive">
              {libraryError}
            </p>
          )}

          {/* Unified Studio Tab Switcher */}
          <div
            role="tablist"
            aria-label="Resume Studio sections"
            className="flex flex-wrap gap-1.5 rounded-xl border border-border bg-muted/40 p-1.5"
          >
            <button
              type="button"
              role="tab"
              aria-selected={activeTab === 'analyzer'}
              onClick={() => setActiveTab('analyzer')}
              className={`flex w-full sm:w-auto sm:flex-1 min-w-0 sm:min-w-[160px] min-h-11 items-center justify-center gap-2 rounded-lg px-4 py-2.5 text-sm font-medium transition-colors focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-ring ${
                activeTab === 'analyzer'
                  ? 'bg-background text-foreground shadow-xs'
                  : 'text-muted-foreground hover:text-foreground'
              }`}
            >
              <Bot className="size-4 text-primary" />
              <span>ResumeLens AI</span>
            </button>
            <button
              type="button"
              role="tab"
              aria-selected={activeTab === 'library'}
              onClick={() => setActiveTab('library')}
              className={`flex w-full sm:w-auto sm:flex-1 min-w-0 sm:min-w-[160px] min-h-11 items-center justify-center gap-2 rounded-lg px-4 py-2.5 text-sm font-medium transition-colors focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-ring ${
                activeTab === 'library'
                  ? 'bg-background text-foreground shadow-xs'
                  : 'text-muted-foreground hover:text-foreground'
              }`}
            >
              <FolderOpen className="size-4 text-primary" />
              <span>My Resumes ({resumes.length})</span>
            </button>
          </div>

          {/* Tab Panels */}
          {activeTab === 'analyzer' && (
            <ResumeAnalyzerChat
              resumes={resumes}
              loadingResumes={loadingResumes}
              preselectedResume={preselectedForChat}
              onClearPreselected={() => setPreselectedForChat(null)}
              onLibraryUpdated={() => loadLibrary()}
            />
          )}

          {activeTab === 'library' && (
            <MyResumesManager
              resumes={resumes}
              loading={loadingResumes}
              onLibraryUpdated={() => loadLibrary()}
              onAnalyzeResume={(resume) => {
                setPreselectedForChat(resume);
                setActiveTab('analyzer');
              }}
              onPreviewResume={(resume) => setPreviewTarget(resume)}
            />
          )}
        </div>
      )}

      {/* Resume Preview Dialog */}
      <Dialog open={Boolean(previewTarget)} onOpenChange={(open) => { if (!open) setPreviewTarget(null); }}>
        <DialogContent className="sm:max-w-2xl">
          <DialogHeader>
            <DialogTitle>{previewTarget?.fileName ?? 'Resume Preview'}</DialogTitle>
            <DialogDescription>
              {previewTarget
                ? `${previewTarget.extractedSkills.length} extracted skills · ${previewTarget.resumeText.split(/\s+/).filter(Boolean).length} words`
                : ''}
            </DialogDescription>
          </DialogHeader>

          {previewTarget && (
            <div className="space-y-4">
              {previewTarget.extractedSkills.length > 0 && (
                <div className="flex flex-wrap gap-1.5">
                  {previewTarget.extractedSkills.map((skill) => (
                    <span
                      key={skill}
                      className="rounded-md border border-border bg-secondary/60 px-2 py-0.5 text-xs font-medium text-foreground"
                    >
                      {skill}
                    </span>
                  ))}
                </div>
              )}
              <pre className="max-h-[55vh] overflow-y-auto whitespace-pre-wrap break-words rounded-lg border border-border bg-muted/30 p-4 font-sans text-xs leading-relaxed text-foreground">
                {previewTarget.resumeText || 'No extracted text available for this resume.'}
              </pre>
            </div>
          )}

          <DialogFooter showCloseButton>
            {previewTarget && (
              <Button
                type="button"
                onClick={() => {
                  const target = previewTarget;
                  setPreviewTarget(null);
                  setPreselectedForChat(target);
                  setActiveTab('analyzer');
                }}
                className="gap-1.5"
              >
                <Bot className="size-4" />
                Audit with ResumeLens AI
              </Button>
            )}
          </DialogFooter>
        </DialogContent>
      </Dialog>
    </main>
  );
}

export default function ResumesPage() {
  return (
    <Suspense fallback={<p role="status" className="p-8">Loading Resume Studio…</p>}>
      <ResumeStudioContent />
    </Suspense>
  );
}
