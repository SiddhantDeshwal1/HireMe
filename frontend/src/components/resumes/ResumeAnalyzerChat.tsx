'use client';

import React, { useEffect, useRef, useState } from 'react';
import {
  AlertTriangle,
  ArrowRight,
  Bot,
  Briefcase,
  CheckCircle2,
  ClipboardPaste,
  FileText,
  Loader2,
  RotateCcw,
  Send,
  SlidersHorizontal,
  Target,
  UploadCloud,
  User,
  Wrench,
  X,
} from 'lucide-react';
import { usePreferences } from '@/context/PreferencesContext';
import { Button } from '@/components/ui/button';
import { ChatMarkdown } from '@/components/chat/ChatMarkdown';
import {
  chatResumeAnalyzer,
  pasteLibraryResume,
  uploadLibraryResume,
  type AnalyzerChatMessage,
  type LibraryResume,
  type ResumeAnalyzerChatResponse,
  type ResumeAnalyzerStructuredAudit,
} from '@/lib/resumes';

type Stage = 'select-resume' | 'target-role' | 'chat';

interface ChatEntry {
  id: string;
  role: 'assistant' | 'user';
  content: string;
  audit?: ResumeAnalyzerStructuredAudit | null;
  suggestedPrompts?: string[];
}

interface ResumeAnalyzerChatProps {
  resumes: LibraryResume[];
  loadingResumes?: boolean;
  preselectedResume?: LibraryResume | null;
  onClearPreselected?: () => void;
  onLibraryUpdated: () => Promise<void> | void;
}

const DEFAULT_FOLLOWUP_PROMPTS = [
  'Rewrite my project bullets with stronger impact',
  'How do I fix the missing metrics?',
  'Which keywords am I missing for this JD?',
  'Check my formatting and contact info',
];

function extractAudit(res: ResumeAnalyzerChatResponse): ResumeAnalyzerStructuredAudit | null {
  const base = res.analysis ?? res.structured;
  const hasTopLevel =
    (res.mistakes && res.mistakes.length > 0) ||
    (res.corrections && res.corrections.length > 0) ||
    (res.skillGaps && res.skillGaps.length > 0) ||
    (res.matchedSkills && res.matchedSkills.length > 0);

  if (!base && !hasTopLevel) return null;

  return {
    readabilityMistakes: base?.readabilityMistakes ?? [],
    writingIssues: base?.writingIssues ?? res.mistakes ?? [],
    missingMetrics: base?.missingMetrics ?? [],
    weakVerbs: base?.weakVerbs ?? [],
    matchedSkills: base?.matchedSkills ?? res.matchedSkills ?? [],
    missingSkills: base?.missingSkills ?? res.skillGaps ?? [],
    keywordGaps: base?.keywordGaps ?? [],
    concreteCorrections: base?.concreteCorrections ?? res.corrections ?? [],
    overallScore: base?.overallScore ?? null,
    summary: base?.summary,
  };
}

function AuditBreakdown({ audit }: { audit: ResumeAnalyzerStructuredAudit }) {
  const readability = audit.readabilityMistakes ?? [];
  const writing = audit.writingIssues ?? [];
  const missingMetrics = audit.missingMetrics ?? [];
  const weakVerbs = audit.weakVerbs ?? [];
  const matched = audit.matchedSkills ?? [];
  const missing = Array.from(new Set([...(audit.missingSkills ?? []), ...(audit.keywordGaps ?? [])]));
  const corrections = audit.concreteCorrections ?? [];

  const hasAny =
    readability.length > 0 ||
    writing.length > 0 ||
    missingMetrics.length > 0 ||
    weakVerbs.length > 0 ||
    matched.length > 0 ||
    missing.length > 0 ||
    corrections.length > 0 ||
    typeof audit.overallScore === 'number';

  if (!hasAny) return null;

  return (
    <div className="mt-3 space-y-3 border-t border-border/70 pt-3 text-xs">
      {typeof audit.overallScore === 'number' && (
        <div className="flex items-center justify-between rounded-lg border border-primary/20 bg-primary/5 px-3 py-2">
          <span className="font-medium text-foreground">Role Alignment & Audit Signal</span>
          <span className="font-semibold text-primary">{audit.overallScore}%</span>
        </div>
      )}

      {(readability.length > 0 || writing.length > 0 || missingMetrics.length > 0 || weakVerbs.length > 0) && (
        <div className="grid gap-2.5 sm:grid-cols-2">
          {(readability.length > 0 || writing.length > 0) && (
            <div className="rounded-lg border border-amber-500/30 bg-amber-500/5 p-3 space-y-1.5">
              <div className="flex items-center gap-1.5 font-semibold text-amber-700 dark:text-amber-400">
                <AlertTriangle className="size-3.5 shrink-0" />
                <span>Readability & Contact Checks</span>
              </div>
              <ul className="list-disc space-y-1 pl-4 text-foreground/90">
                {[...readability, ...writing].map((item, idx) => (
                  <li key={idx}>{item}</li>
                ))}
              </ul>
            </div>
          )}

          {(missingMetrics.length > 0 || weakVerbs.length > 0) && (
            <div className="rounded-lg border border-border bg-muted/40 p-3 space-y-1.5">
              <div className="flex items-center gap-1.5 font-semibold text-foreground">
                <Wrench className="size-3.5 shrink-0 text-primary" />
                <span>Missing Metrics & Weak Verbs</span>
              </div>
              <ul className="list-disc space-y-1 pl-4 text-muted-foreground">
                {missingMetrics.map((item, idx) => (
                  <li key={`m-${idx}`}>{item}</li>
                ))}
                {weakVerbs.length > 0 && (
                  <li>
                    Weak / passive verbs to strengthen:{' '}
                    <span className="font-mono text-foreground">{weakVerbs.join(', ')}</span>
                  </li>
                )}
              </ul>
            </div>
          )}
        </div>
      )}

      {(matched.length > 0 || missing.length > 0) && (
        <div className="rounded-lg border border-border bg-card p-3 space-y-2">
          <div className="flex items-center gap-1.5 font-semibold text-foreground">
            <Target className="size-3.5 shrink-0 text-primary" />
            <span>Skill & Keyword Gap Analysis</span>
          </div>
          {matched.length > 0 && (
            <div className="space-y-1">
              <span className="text-xs font-medium text-emerald-700 dark:text-emerald-400">
                Matched in your resume ({matched.length})
              </span>
              <div className="flex flex-wrap gap-1.5">
                {matched.map((skill) => (
                  <span
                    key={`ok-${skill}`}
                    className="inline-flex items-center gap-1 rounded-md border border-emerald-500/30 bg-emerald-500/10 px-2 py-0.5 text-xs font-medium text-emerald-700 dark:text-emerald-300"
                  >
                    <CheckCircle2 className="size-3" />
                    {skill}
                  </span>
                ))}
              </div>
            </div>
          )}
          {missing.length > 0 && (
            <div className="space-y-1">
              <span className="text-xs font-medium text-rose-700 dark:text-rose-400">
                Missing / Gap keywords ({missing.length})
              </span>
              <div className="flex flex-wrap gap-1.5">
                {missing.map((skill) => (
                  <span
                    key={`gap-${skill}`}
                    className="rounded-md border border-rose-500/30 bg-rose-500/10 px-2 py-0.5 text-xs font-medium text-rose-700 dark:text-rose-300"
                  >
                    + {skill}
                  </span>
                ))}
              </div>
            </div>
          )}
        </div>
      )}

      {corrections.length > 0 && (
        <div className="rounded-lg border border-primary/20 bg-primary/5 p-3 space-y-2">
          <div className="flex items-center gap-1.5 font-semibold text-foreground">
            <CheckCircle2 strokeWidth={1.5} className="size-4 shrink-0 text-primary" />
            <span>Concrete corrections</span>
          </div>
          <ul className="space-y-2">
            {corrections.map((corr, idx) => {
              if (typeof corr === 'string') {
                return (
                  <li key={idx} className="leading-relaxed text-foreground/90">
                    • {corr}
                  </li>
                );
              }
              return (
                <li key={idx} className="rounded-md border border-border bg-background/70 p-2.5 space-y-1">
                  {corr.issue && <p className="font-medium text-foreground">{corr.issue}</p>}
                  {corr.before && (
                    <p className="text-muted-foreground">
                      <span className="font-semibold text-rose-600 dark:text-rose-400">Before:</span> {corr.before}
                    </p>
                  )}
                  {corr.after && (
                    <p className="text-foreground">
                      <span className="font-semibold text-emerald-600 dark:text-emerald-400">After:</span> {corr.after}
                    </p>
                  )}
                  {corr.suggestion && <p className="text-foreground/90">{corr.suggestion}</p>}
                </li>
              );
            })}
          </ul>
        </div>
      )}
    </div>
  );
}

export function ResumeAnalyzerChat({
  resumes,
  loadingResumes = false,
  preselectedResume = null,
  onClearPreselected,
  onLibraryUpdated,
}: ResumeAnalyzerChatProps) {
  const { profile } = usePreferences();
  const [stage, setStage] = useState<Stage>('select-resume');
  const [selectedResume, setSelectedResume] = useState<LibraryResume | null>(null);
  const [targetRoleOrJd, setTargetRoleOrJd] = useState('');
  const [roleDraft, setRoleDraft] = useState('');
  const [messages, setMessages] = useState<ChatEntry[]>([]);
  const [chatInput, setChatInput] = useState('');
  const [sending, setSending] = useState(false);
  const [error, setError] = useState('');

  // Inline upload / paste inside Stage 1
  const [showInlineAdd, setShowInlineAdd] = useState(false);
  const [inlineAddMode, setInlineAddMode] = useState<'upload' | 'paste'>('upload');
  const [pastedTitle, setPastedTitle] = useState('');
  const [pastedText, setPastedText] = useState('');
  const [addingResume, setAddingResume] = useState(false);
  const [addError, setAddError] = useState('');

  const scrollAnchorRef = useRef<HTMLDivElement | null>(null);
  const chatAbortRef = useRef<AbortController | null>(null);

  useEffect(() => {
    return () => chatAbortRef.current?.abort();
  }, []);

  useEffect(() => {
    if (preselectedResume) {
      startWithResume(preselectedResume);
      onClearPreselected?.();
    }
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [preselectedResume]);

  useEffect(() => {
    scrollAnchorRef.current?.scrollIntoView({ behavior: 'smooth', block: 'nearest' });
  }, [messages, stage, sending]);

  function startWithResume(resume: LibraryResume) {
    setError('');
    setSelectedResume(resume);
    setTargetRoleOrJd('');
    setRoleDraft('');
    setShowInlineAdd(false);
    setMessages([
      {
        id: `pick-${resume.id}-${Date.now()}`,
        role: 'user',
        content: `I want to analyze **${resume.fileName}** (${resume.extractedSkills.length} detected skills).`,
      },
      {
        id: `ask-role-${Date.now()}`,
        role: 'assistant',
        content:
          'Got it! **What target role(s) or Job Description (JD) are you aiming for?** Pick one of your saved target roles below or paste a full job description.',
      },
    ]);
    setStage('target-role');
  }

  function resetConversation() {
    chatAbortRef.current?.abort();
    setStage('select-resume');
    setSelectedResume(null);
    setTargetRoleOrJd('');
    setRoleDraft('');
    setMessages([]);
    setChatInput('');
    setError('');
    setSending(false);
  }

  async function runAnalysis(targetText: string, followUpMessage?: string) {
    if (!selectedResume) return;
    const cleanTarget = targetText.trim();
    if (!cleanTarget) return;

    chatAbortRef.current?.abort();
    const controller = new AbortController();
    chatAbortRef.current = controller;

    setSending(true);
    setError('');

    const userText = followUpMessage
      ? followUpMessage.trim()
      : cleanTarget.length > 140
        ? `Target Job Description:\n\n${cleanTarget}`
        : `Target role: **${cleanTarget}**`;

    const historyForApi: AnalyzerChatMessage[] = messages
      .filter((m) => m.role === 'user' || m.role === 'assistant')
      .map((m) => ({ role: m.role, content: m.content }));

    const nextUserEntry: ChatEntry = {
      id: `user-${Date.now()}`,
      role: 'user',
      content: userText,
    };

    setMessages((prev) => [...prev, nextUserEntry]);
    if (!followUpMessage) {
      setTargetRoleOrJd(cleanTarget);
      setStage('chat');
    } else {
      setChatInput('');
    }

    try {
      const res = await chatResumeAnalyzer(
        {
          resumeId: selectedResume.id,
          targetRoleOrJd: cleanTarget,
          message: followUpMessage?.trim() || `Audit this resume against: ${cleanTarget}`,
          history: historyForApi,
          resumeText: selectedResume.resumeText,
        },
        controller.signal,
      );
      if (controller.signal.aborted) return;

      const audit = extractAudit(res);
      const replyContent =
        res.reply.trim() ||
        audit?.summary ||
        'Audit complete. Review the findings above or ask a follow-up question below.';

      setMessages((prev) => [
        ...prev,
        {
          id: `assistant-${Date.now()}`,
          role: 'assistant',
          content: replyContent,
          audit,
          suggestedPrompts:
            res.suggestedPrompts && res.suggestedPrompts.length > 0
              ? res.suggestedPrompts
              : DEFAULT_FOLLOWUP_PROMPTS,
        },
      ]);
    } catch (err) {
      if (controller.signal.aborted) return;
      const msg = err instanceof Error ? err.message : 'ResumeLens AI could not complete the analysis.';
      setError(msg);
      if (!followUpMessage) {
        // Keep stage in chat so user can retry or ask again
        setStage('chat');
      }
    } finally {
      if (!controller.signal.aborted) setSending(false);
    }
  }

  async function handleInlineUpload(file: File | null) {
    if (!file) return;
    setAddingResume(true);
    setAddError('');
    try {
      const created = await uploadLibraryResume(file);
      await onLibraryUpdated();
      startWithResume(created);
    } catch (err) {
      setAddError(err instanceof Error ? err.message : 'Could not upload that resume.');
    } finally {
      setAddingResume(false);
    }
  }

  async function handleInlinePaste(e: React.FormEvent) {
    e.preventDefault();
    if (!pastedText.trim()) return;
    setAddingResume(true);
    setAddError('');
    try {
      const created = await pasteLibraryResume({
        resumeText: pastedText,
        fileName: pastedTitle.trim() || 'pasted_resume.txt',
      });
      setPastedTitle('');
      setPastedText('');
      await onLibraryUpdated();
      startWithResume(created);
    } catch (err) {
      setAddError(err instanceof Error ? err.message : 'Could not save pasted resume.');
    } finally {
      setAddingResume(false);
    }
  }

  const quickTargetRoles = Array.from(
    new Set([
      ...(profile.preferences?.targetRoles ?? []),
      ...(selectedResume?.suggestedRoles ?? []),
    ]),
  ).slice(0, 8);

  return (
    <section
      aria-label="ResumeLens AI"
      className="flex flex-col overflow-hidden rounded-xl border border-border bg-card shadow-xs"
    >
      {/* Top Bar */}
      <div className="flex flex-wrap items-center justify-between gap-3 border-b border-border bg-muted/30 px-5 py-4">
        <div className="flex items-center gap-3">
          <div className="flex size-10 shrink-0 items-center justify-center rounded-lg border border-border bg-background text-primary">
            <FileText strokeWidth={1.5} className="size-5" aria-hidden="true" />
          </div>
          <div>
            <div className="flex items-center gap-2">
              <h2 className="text-base font-medium text-foreground">ResumeLens AI</h2>
              <span className="rounded bg-secondary px-2 py-0.5 font-mono text-xs text-muted-foreground">
                Guided audit
              </span>
            </div>
            <p className="text-xs text-muted-foreground">
              Interactive resume auditor and gap analyzer
            </p>
          </div>
        </div>

        <div className="flex flex-wrap items-center gap-2">
          {selectedResume && (
            <span className="inline-flex items-center gap-1.5 rounded-md border border-border bg-background px-2.5 py-1 text-xs text-muted-foreground">
              <FileText className="size-3.5 text-primary" />
              <span className="max-w-[180px] truncate font-medium text-foreground">
                {selectedResume.fileName}
              </span>
            </span>
          )}
          {stage !== 'select-resume' && (
            <Button
              type="button"
              variant="outline"
              size="sm"
              onClick={resetConversation}
              className="min-h-10 gap-1.5 text-xs"
            >
              <RotateCcw className="size-3.5" />
              Start new analysis
            </Button>
          )}
        </div>
      </div>

      {/* Stage Stepper */}
      <div className="flex flex-wrap items-center gap-2 border-b border-border/70 bg-background/60 px-5 py-2.5 text-xs">
        <span
          className={`inline-flex items-center gap-1.5 font-medium ${
            stage === 'select-resume' ? 'text-primary' : 'text-emerald-600 dark:text-emerald-400'
          }`}
        >
          <span className="flex size-5 items-center justify-center rounded-full border border-current text-xs">
            1
          </span>
          Select Resume
        </span>
        <ArrowRight className="size-3 text-muted-foreground" />
        <span
          className={`inline-flex items-center gap-1.5 font-medium ${
            stage === 'target-role'
              ? 'text-primary'
              : stage === 'chat'
                ? 'text-emerald-600 dark:text-emerald-400'
                : 'text-muted-foreground'
          }`}
        >
          <span className="flex size-5 items-center justify-center rounded-full border border-current text-xs">
            2
          </span>
          Target Role or JD
        </span>
        <ArrowRight className="size-3 text-muted-foreground" />
        <span
          className={`inline-flex items-center gap-1.5 font-medium ${
            stage === 'chat' ? 'text-primary' : 'text-muted-foreground'
          }`}
        >
          <span className="flex size-5 items-center justify-center rounded-full border border-current text-xs">
            3
          </span>
          Mistakes, Gaps &amp; Coaching
        </span>
      </div>

      {/* Conversation Transcript */}
      <div className="max-h-[620px] min-h-[380px] space-y-4 overflow-y-auto p-5">
        {/* Initial greeting always visible */}
        <div className="flex items-start gap-3">
          <div className="flex size-8 shrink-0 items-center justify-center rounded-lg border border-primary/20 bg-primary/10 text-primary">
            <Bot className="size-4" aria-hidden="true" />
          </div>
          <div className="max-w-3xl flex-1 rounded-xl border border-border bg-secondary/40 p-4 text-sm">
            <p className="font-medium text-foreground">
              Which resume would you like to move forward with?
            </p>
            <p className="mt-1 text-xs text-muted-foreground">
              Choose a resume from your library below (including the resume from onboarding or Settings), or upload/paste a different version.
            </p>

            {stage === 'select-resume' && (
              <div className="mt-4 space-y-3">
                {loadingResumes ? (
                  <div className="flex items-center gap-2 py-3 text-xs text-muted-foreground">
                    <Loader2 className="size-4 animate-spin" />
                    <span>Loading your saved resumes…</span>
                  </div>
                ) : resumes.length > 0 ? (
                  <div className="grid gap-2.5 sm:grid-cols-2">
                    {resumes.map((resume) => (
                      <button
                        key={resume.id}
                        type="button"
                        onClick={() => startWithResume(resume)}
                        className="group flex flex-col items-start gap-2 rounded-lg border border-border bg-card p-3.5 text-left transition-colors hover:border-primary/60 hover:bg-primary/5 focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-ring"
                      >
                        <div className="flex w-full items-start justify-between gap-2">
                          <div className="flex min-w-0 items-center gap-2">
                            <FileText className="size-4 shrink-0 text-primary" />
                            <span className="truncate text-sm font-medium text-foreground group-hover:text-primary">
                              {resume.fileName}
                            </span>
                          </div>
                          {(resume.isPrimary || resume.source === 'onboarding' || resume.source === 'profile') && (
                            <span className="shrink-0 rounded-full bg-primary/10 px-2 py-0.5 text-xs font-semibold text-primary">
                              {resume.source === 'onboarding' ? 'Onboarding' : 'Primary'}
                            </span>
                          )}
                        </div>
                        <div className="flex flex-wrap items-center gap-1.5 text-xs text-muted-foreground">
                          <span>{resume.extractedSkills.length} skills</span>
                          {resume.inferredSeniority && (
                            <span>· {resume.inferredSeniority}</span>
                          )}
                          {resume.resumeText && (
                            <span>· {resume.resumeText.split(/\s+/).filter(Boolean).length} words</span>
                          )}
                        </div>
                        {resume.extractedSkills.length > 0 && (
                          <div className="flex flex-wrap gap-1">
                            {resume.extractedSkills.slice(0, 4).map((skill) => (
                              <span
                                key={skill}
                                className="rounded bg-muted px-1.5 py-0.5 text-xs text-foreground/80"
                              >
                                {skill}
                              </span>
                            ))}
                            {resume.extractedSkills.length > 4 && (
                              <span className="text-xs text-muted-foreground">
                                +{resume.extractedSkills.length - 4} more
                              </span>
                            )}
                          </div>
                        )}
                      </button>
                    ))}
                  </div>
                ) : (
                  <div className="rounded-lg border border-dashed border-border bg-background/60 p-4 text-xs text-muted-foreground">
                    No saved resume found yet. Upload a PDF/TXT or paste your resume text below to start.
                  </div>
                )}

                {/* Quick inline Upload / Paste trigger */}
                <div>
                  <button
                    type="button"
                    onClick={() => {
                      setShowInlineAdd((prev) => !prev);
                      setAddError('');
                    }}
                    className="inline-flex min-h-10 items-center gap-1.5 rounded-md px-1 text-xs font-medium text-primary hover:underline underline-offset-4 focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-ring"
                  >
                    <UploadCloud className="size-3.5" />
                    <span>{showInlineAdd ? 'Hide upload / paste form' : 'Upload / Paste another resume'}</span>
                  </button>

                  {showInlineAdd && (
                    <div className="mt-3 rounded-lg border border-border bg-card p-4 space-y-3">
                      <div className="flex items-center justify-between gap-2">
                        <div className="inline-flex rounded-md border border-border bg-muted/40 p-0.5 text-xs">
                          <button
                            type="button"
                            onClick={() => setInlineAddMode('upload')}
                            className={`min-h-10 rounded px-3 py-1.5 font-medium transition-colors focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-ring ${
                              inlineAddMode === 'upload'
                                ? 'bg-background text-foreground shadow-xs'
                                : 'text-muted-foreground'
                            }`}
                          >
                            Upload PDF / TXT
                          </button>
                          <button
                            type="button"
                            onClick={() => setInlineAddMode('paste')}
                            className={`min-h-10 rounded px-3 py-1.5 font-medium transition-colors focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-ring ${
                              inlineAddMode === 'paste'
                                ? 'bg-background text-foreground shadow-xs'
                                : 'text-muted-foreground'
                            }`}
                          >
                            Paste text
                          </button>
                        </div>
                        <button
                          type="button"
                          onClick={() => setShowInlineAdd(false)}
                          aria-label="Close upload panel"
                          className="inline-flex min-h-10 min-w-10 items-center justify-center rounded-md text-muted-foreground hover:bg-muted hover:text-foreground focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-ring"
                        >
                          <X className="size-4" />
                        </button>
                      </div>

                      {inlineAddMode === 'upload' ? (
                        <label className="flex cursor-pointer flex-col items-center gap-2 rounded-lg border border-dashed border-primary/40 bg-primary/5 p-4 text-center transition-colors hover:border-primary focus-within:ring-2 focus-within:ring-ring">
                          <UploadCloud className="size-5 text-primary" />
                          <span className="text-xs font-medium text-foreground">
                            {addingResume ? 'Extracting resume…' : 'Choose a PDF or UTF-8 TXT resume (max 10 MB)'}
                          </span>
                          <input
                            type="file"
                            accept=".pdf,.txt"
                            disabled={addingResume}
                            className="sr-only"
                            onChange={(e) => {
                              const file = e.target.files?.[0] ?? null;
                              void handleInlineUpload(file);
                            }}
                          />
                        </label>
                      ) : (
                        <form onSubmit={handleInlinePaste} className="space-y-2.5">
                          <input
                            type="text"
                            value={pastedTitle}
                            onChange={(e) => setPastedTitle(e.target.value)}
                            placeholder="Label (e.g. Backend_Resume_v2.txt)"
                            className="min-h-10 w-full rounded-md border border-input bg-background px-3 text-xs focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-ring"
                          />
                          <textarea
                            value={pastedText}
                            onChange={(e) => setPastedText(e.target.value)}
                            rows={5}
                            required
                            placeholder="Paste your resume text here…"
                            className="w-full rounded-md border border-input bg-background p-2.5 font-mono text-xs focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-ring"
                          />
                          <Button type="submit" size="sm" disabled={addingResume || !pastedText.trim()} className="min-h-10 gap-1.5 text-xs">
                            <ClipboardPaste className="size-3.5" />
                            {addingResume ? 'Saving…' : 'Save & select resume'}
                          </Button>
                        </form>
                      )}

                      {addError && (
                        <p role="alert" className="text-xs text-destructive">
                          {addError}
                        </p>
                      )}
                    </div>
                  )}
                </div>
              </div>
            )}
          </div>
        </div>

        {/* Dynamic Chat History */}
        {messages.map((entry, idx) => {
          const isUser = entry.role === 'user';
          const isLastAssistant = !isUser && idx === messages.length - 1;
          return (
            <div
              key={entry.id}
              className={`flex items-start gap-3 ${isUser ? 'flex-row-reverse' : ''}`}
            >
              <div
                className={`flex size-8 shrink-0 items-center justify-center rounded-lg border ${
                  isUser
                    ? 'border-border bg-primary text-primary-foreground'
                    : 'border-primary/20 bg-primary/10 text-primary'
                }`}
              >
                {isUser ? <User className="size-4" aria-hidden="true" /> : <Bot className="size-4" aria-hidden="true" />}
              </div>

              <div
                className={`max-w-3xl rounded-xl border p-4 text-sm ${
                  isUser
                    ? 'border-primary/20 bg-primary/10 text-foreground'
                    : 'flex-1 border-border bg-secondary/40 text-foreground'
                }`}
              >
                <ChatMarkdown content={entry.content} />
                {entry.audit && <AuditBreakdown audit={entry.audit} />}

                {isLastAssistant && stage === 'chat' && !sending && entry.suggestedPrompts && entry.suggestedPrompts.length > 0 && (
                  <div className="mt-3 flex flex-wrap gap-1.5 border-t border-border/60 pt-3">
                    {entry.suggestedPrompts.map((prompt) => (
                      <button
                        key={prompt}
                        type="button"
                        onClick={() => void runAnalysis(targetRoleOrJd, prompt)}
                        className="min-h-10 rounded-full border border-border bg-background px-3.5 py-2 text-xs font-medium text-muted-foreground transition-colors hover:border-primary/50 hover:text-foreground focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-ring"
                      >
                        {prompt}
                      </button>
                    ))}
                  </div>
                )}
              </div>
            </div>
          );
        })}

        {/* Stage 2 Interactive Prompt Card */}
        {stage === 'target-role' && selectedResume && (
          <div className="sm:ml-11 max-w-3xl rounded-xl border border-border bg-card p-4 space-y-3">
            {quickTargetRoles.length > 0 && (
              <div className="space-y-1.5">
                <span className="block text-xs font-medium text-muted-foreground">
                  Quick pick from your target roles:
                </span>
                <div className="flex flex-wrap gap-1.5">
                  {quickTargetRoles.map((role) => (
                    <button
                      key={role}
                      type="button"
                      onClick={() => {
                        setRoleDraft(role);
                        void runAnalysis(role);
                      }}
                      className="inline-flex min-h-10 items-center gap-1 rounded-full border border-border bg-secondary/60 px-3.5 py-2 text-xs font-medium text-foreground transition-colors hover:border-primary/60 hover:bg-primary/10 hover:text-primary focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-ring"
                    >
                      <Briefcase className="size-3" />
                      {role}
                    </button>
                  ))}
                </div>
              </div>
            )}

            <form
              onSubmit={(e) => {
                e.preventDefault();
                void runAnalysis(roleDraft);
              }}
              className="space-y-2.5"
            >
              <label htmlFor="resumelens-target-input" className="block text-xs font-medium text-foreground">
                Or type a target role / paste a full Job Description (JD)
              </label>
              <textarea
                id="resumelens-target-input"
                value={roleDraft}
                onChange={(e) => setRoleDraft(e.target.value)}
                rows={4}
                placeholder="e.g. Senior Backend Engineer (Python, FastAPI, PostgreSQL) — or paste the entire job description here…"
                className="w-full rounded-lg border border-input bg-background p-3 text-xs leading-relaxed focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-ring"
              />
              <div className="flex flex-wrap items-center justify-between gap-2">
                <button
                  type="button"
                  onClick={resetConversation}
                  className="inline-flex min-h-10 items-center rounded-md px-2 text-xs text-muted-foreground hover:text-foreground hover:underline focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-ring"
                >
                  ← Switch resume
                </button>
                <Button type="submit" size="sm" disabled={sending || !roleDraft.trim()} className="min-h-10 gap-1.5 text-xs">
                  <SlidersHorizontal strokeWidth={1.5} className="size-3.5" />
                  Analyze resume
                </Button>
              </div>
            </form>
          </div>
        )}

        {/* Loading bubble */}
        {sending && (
          <div className="flex items-start gap-3">
            <div className="flex size-8 shrink-0 items-center justify-center rounded-lg border border-primary/20 bg-primary/10 text-primary">
              <Bot className="size-4" aria-hidden="true" />
            </div>
            <div className="inline-flex items-center gap-2 rounded-xl border border-border bg-secondary/40 px-4 py-3 text-xs text-muted-foreground">
              <Loader2 className="size-3.5 animate-spin text-primary" />
              <span>Auditing readability, metrics, and keyword gaps…</span>
            </div>
          </div>
        )}

        {error && (
          <div role="alert" className="sm:ml-11 rounded-lg border border-destructive/40 bg-destructive/10 px-4 py-3 text-xs text-destructive">
            {error}
          </div>
        )}

        <div ref={scrollAnchorRef} />
      </div>

      {/* Stage 3 Active Follow-up Chat Input */}
      {stage === 'chat' && (
        <form
          onSubmit={(e) => {
            e.preventDefault();
            if (!chatInput.trim() || sending) return;
            void runAnalysis(targetRoleOrJd, chatInput);
          }}
          className="border-t border-border bg-muted/20 p-4"
        >
          <div className="flex items-end gap-2">
            <label htmlFor="resumelens-followup" className="sr-only">
              Ask a follow-up question about your resume audit
            </label>
            <input
              id="resumelens-followup"
              type="text"
              value={chatInput}
              onChange={(e) => setChatInput(e.target.value)}
              disabled={sending}
              placeholder="Ask a follow-up (e.g. 'Rewrite my project bullets' or 'How do I fix missing metrics?')"
              className="min-h-11 flex-1 rounded-lg border border-input bg-background px-3.5 text-sm text-foreground focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-ring"
            />
            <Button type="submit" disabled={sending || !chatInput.trim()} className="min-h-11 gap-1.5 px-4">
              <Send className="size-4" />
              <span>Send</span>
            </Button>
          </div>
        </form>
      )}
    </section>
  );
}
