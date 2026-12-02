'use client';

import React, { useEffect, useRef, useState } from 'react';
import Link from 'next/link';
import {
  Sparkles,
  ExternalLink,
  AlertCircle,
  Send,
  Loader2,
  RefreshCw,
  BookOpen,
  FolderGit2,
  DollarSign,
  Globe,
  CheckCircle2,
  ShieldAlert,
} from 'lucide-react';
import { usePreferences } from '@/context/PreferencesContext';
import { Button } from '@/components/ui/button';
import { Badge } from '@/components/ui/badge';
import { Sheet, SheetContent, SheetHeader, SheetTitle } from '@/components/ui/sheet';
import {
  researchJob,
  fetchResearchQuota,
  type ResearchAnswer,
  type ResearchQuotaSummary,
} from '@/lib/research';

export const SUGGESTED_RESEARCH_QUESTIONS = [
  {
    label: 'What salary does this role disclose?',
    icon: DollarSign,
  },
  {
    label: 'Can I apply from India?',
    icon: Globe,
  },
  {
    label: "What evidence supports this employer's identity?",
    icon: CheckCircle2,
  },
  {
    label: 'Which requirements am I missing?',
    icon: AlertCircle,
  },
  {
    label: 'Which of my projects should I highlight?',
    icon: FolderGit2,
  },
];

interface AskHireMePanelProps {
  jobId: string;
  jobTitle?: string;
  companyName?: string;
  embedded?: boolean;
}

export function AskHireMePanel({
  jobId,
  jobTitle,
  companyName,
  embedded = false,
}: AskHireMePanelProps) {
  const { currentUser, isHydrated, openAuthModal } = usePreferences();
  const [question, setQuestion] = useState('');
  const [askedQuestion, setAskedQuestion] = useState('');
  const [answer, setAnswer] = useState<ResearchAnswer | null>(null);
  const [pending, setPending] = useState(false);
  const [error, setError] = useState('');
  const [quota, setQuota] = useState<ResearchQuotaSummary | null>(null);
  const controller = useRef<AbortController | null>(null);

  // Load daily AI quota when authenticated
  useEffect(() => {
    if (!currentUser) return;
    const ctrl = new AbortController();
    fetchResearchQuota(ctrl.signal)
      .then(res => {
        if (!ctrl.signal.aborted && res) setQuota(res);
      })
      .catch(() => {});
    return () => ctrl.abort();
  }, [currentUser]);

  useEffect(() => {
    return () => controller.current?.abort();
  }, []);

  async function handleAsk(text: string) {
    const trimmed = text.trim();
    if (!trimmed || pending) return;

    if (!currentUser) {
      openAuthModal();
      return;
    }

    controller.current?.abort();
    const request = new AbortController();
    controller.current = request;

    setPending(true);
    setError('');
    setAnswer(null);
    setAskedQuestion(trimmed);

    try {
      const result = await researchJob(jobId, trimmed, request.signal);
      if (!request.signal.aborted) {
        setAnswer(result);
        // Refresh quota after query
        fetchResearchQuota()
          .then(res => {
            if (res) setQuota(res);
          })
          .catch(() => {});
      }
    } catch (cause) {
      if (!request.signal.aborted) {
        setError(cause instanceof Error ? cause.message : 'Research could not be loaded. Please try again.');
      }
    } finally {
      if (!request.signal.aborted) {
        setPending(false);
      }
    }
  }

  function renderFormattedParagraph(text: string) {
    const parts = text.split(/(\[\d+\])/g);
    return (
      <span>
        {parts.map((part, i) => {
          const match = part.match(/^\[(\d+)\]$/);
          if (match) {
            const citationNum = match[1];
            return (
              <a
                key={i}
                href={`#citation-${citationNum}`}
                className="inline-flex items-center justify-center mx-0.5 px-1.5 py-0.5 text-xs font-semibold rounded bg-primary/10 text-primary hover:bg-primary/20 transition-colors"
                title={`Jump to Source citation [${citationNum}]`}
              >
                [{citationNum}]
              </a>
            );
          }
          return part;
        })}
      </span>
    );
  }

  return (
    <div className={`space-y-6 ${embedded ? '' : 'p-6'}`}>
      {/* Header */}
      <div className="space-y-1.5">
        <div className="flex items-center justify-between gap-2">
          <div className="flex items-center gap-2">
            <div className="flex h-8 w-8 items-center justify-center rounded-lg bg-primary/10 text-primary">
              <Sparkles className="h-4 w-4" />
            </div>
            <div>
              <h2 className="text-lg font-semibold tracking-tight">Ask HireMe</h2>
              {jobTitle && (
                <p className="text-xs text-muted-foreground line-clamp-1">
                  Contextual research for {jobTitle} {companyName ? `at ${companyName}` : ''}
                </p>
              )}
            </div>
          </div>
          {quota && (
            <div className="flex items-center gap-1.5 text-xs text-muted-foreground" title="Daily AI quotas: 20 chat, 5 web, 3 tailor">
              <Badge variant="outline" className="font-normal text-xs py-0.5 px-2">
                {quota.chat.remaining > 0 ? (
                  <span>{quota.chat.remaining} / {quota.chat.limit} AI queries left</span>
                ) : (
                  <span className="text-amber-600 dark:text-amber-400">Stored evidence mode</span>
                )}
              </Badge>
            </div>
          )}
        </div>
        <p className="text-xs text-muted-foreground leading-relaxed">
          Ask questions answered strictly from stored job records and your Career Profile. Verified facts are cited; limitations are made transparent.
        </p>
      </div>

      {/* Suggested Questions */}
      <div className="space-y-2">
        <label className="text-xs font-medium text-muted-foreground">Suggested questions</label>
        <div className="flex flex-wrap gap-2">
          {SUGGESTED_RESEARCH_QUESTIONS.map(({ label, icon: Icon }) => (
            <button
              key={label}
              type="button"
              disabled={pending}
              onClick={() => {
                setQuestion(label);
                void handleAsk(label);
              }}
              className="inline-flex items-center gap-1.5 min-h-10 rounded-md border border-border bg-card px-3 py-2 text-xs font-medium text-foreground transition-colors hover:bg-accent hover:text-accent-foreground disabled:pointer-events-none disabled:opacity-50"
            >
              <Icon className="h-3.5 w-3.5 text-primary shrink-0" />
              <span>{label}</span>
            </button>
          ))}
        </div>
      </div>

      {/* Input Form */}
      <form
        onSubmit={event => {
          event.preventDefault();
          void handleAsk(question);
        }}
        className="space-y-3"
      >
        <div className="relative">
          <textarea
            id="ask-hireme-input"
            rows={3}
            required
            minLength={3}
            maxLength={2000}
            value={question}
            onChange={e => setQuestion(e.target.value)}
            placeholder="Ask about salary, requirements, eligibility, projects to highlight, or identity evidence…"
            className="w-full rounded-lg border border-input bg-card p-3 text-sm placeholder:text-muted-foreground focus:outline-none focus:ring-2 focus:ring-ring focus:ring-offset-1 resize-none"
            onKeyDown={e => {
              if (e.key === 'Enter' && !e.shiftKey) {
                e.preventDefault();
                void handleAsk(question);
              }
            }}
          />
        </div>
        <div className="flex items-center justify-between gap-2">
          <span className="text-xs text-muted-foreground">
            Press Enter to ask · Stored facts only
          </span>
          <Button
            type="submit"
            size="sm"
            disabled={pending || question.trim().length < 3}
            className="gap-1.5 min-h-10"
          >
            {pending ? (
              <>
                <Loader2 className="h-3.5 w-3.5 animate-spin" />
                <span>Checking evidence…</span>
              </>
            ) : (
              <>
                <Send className="h-3.5 w-3.5" />
                <span>Ask HireMe</span>
              </>
            )}
          </Button>
        </div>
      </form>

      {/* Loading state */}
      {pending && (
        <div role="status" className="flex items-center gap-2.5 rounded-lg border border-border/60 bg-muted/30 p-4 text-xs text-muted-foreground">
          <Loader2 className="h-4 w-4 animate-spin text-primary shrink-0" />
          <span>Verifying listing data, eligibility checks, and your Career Profile…</span>
        </div>
      )}

      {/* Error state */}
      {error && (
        <div role="alert" className="space-y-2 rounded-lg border border-destructive/20 bg-destructive/10 p-4 text-xs text-destructive">
          <div className="flex items-center gap-2 font-medium">
            <AlertCircle className="h-4 w-4 shrink-0" />
            <span>Could not load research answer</span>
          </div>
          <p>{error}</p>
          <Button
            type="button"
            variant="outline"
            size="sm"
            onClick={() => handleAsk(askedQuestion || question)}
            className="mt-1 min-h-10 text-xs"
          >
            <RefreshCw className="mr-1 h-3 w-3" /> Retry
          </Button>
        </div>
      )}

      {/* Not signed in notice */}
      {isHydrated && !currentUser && (
        <div className="rounded-lg border border-border bg-secondary/50 p-4 text-xs space-y-2">
          <p className="font-medium text-foreground">Sign in for personalized research</p>
          <p className="text-muted-foreground">
            Questions checking your eligibility, missing skills, or candidate projects require your Career Profile.
          </p>
          <Button size="sm" variant="outline" onClick={openAuthModal} className="min-h-10 text-xs">
            Sign in
          </Button>
        </div>
      )}

      {/* Answer Section */}
      {answer && (
        <section
          aria-label="Research answer"
          aria-live="polite"
          className="space-y-5 rounded-lg border border-border bg-card p-5"
        >
          <div className="flex flex-wrap items-center justify-between gap-2 border-b border-border pb-3">
            <h3 className="font-semibold text-foreground text-sm sm:text-base">{askedQuestion}</h3>
            <Badge variant="secondary" className="text-xs font-normal">
              {answer.mode === 'llm_evidence' ? 'AI-organized stored evidence' : 'Deterministic stored evidence'}
            </Badge>
          </div>

          {/* Answer Body */}
          <div className="space-y-3 text-sm leading-relaxed text-foreground">
            {answer.answer.split('\n\n').map((paragraph, index) => (
              <p key={index} className="whitespace-pre-wrap">
                {renderFormattedParagraph(paragraph)}
              </p>
            ))}
          </div>

          {/* Source Citations */}
          <div className="space-y-3 pt-2 border-t border-border">
            <div className="flex items-center gap-1.5 text-xs font-semibold uppercase tracking-wider text-muted-foreground">
              <BookOpen className="h-3.5 w-3.5 text-primary" />
              <span>Cited Source Records</span>
            </div>
            {answer.citations.length > 0 ? (
              <div className="space-y-2.5">
                {answer.citations.map((source, idx) => (
                  <div
                    key={`${source.url}-${idx}`}
                    id={`citation-${idx + 1}`}
                    className="rounded-md border border-border/70 bg-secondary/30 p-3 text-xs transition-colors hover:border-primary/40"
                  >
                    <div className="flex items-start justify-between gap-2">
                      <div className="flex items-center gap-1.5 font-medium">
                        <span className="flex h-6 min-w-6 shrink-0 items-center justify-center rounded bg-primary/10 px-1 text-xs font-bold text-primary">
                          [{idx + 1}]
                        </span>
                        <a
                          href={source.url}
                          target="_blank"
                          rel="noopener noreferrer"
                          className="font-medium text-primary underline underline-offset-4 hover:text-primary/80 break-all inline-flex items-center gap-1"
                        >
                          <span>{source.title}</span>
                          <ExternalLink className="h-3 w-3 shrink-0" />
                          <span className="sr-only"> (opens in a new tab)</span>
                        </a>
                      </div>
                    </div>
                    {source.excerpt && (
                      <p className="mt-2 text-muted-foreground whitespace-pre-wrap pl-6 border-l-2 border-border/80 text-xs leading-relaxed">
                        {source.excerpt}
                      </p>
                    )}
                  </div>
                ))}
              </div>
            ) : (
              <p className="text-xs text-muted-foreground italic">No safe HTTPS source link is available for this listing.</p>
            )}
          </div>

          {/* Limitations */}
          {answer.limitations.length > 0 && (
            <div className="space-y-2 pt-2 border-t border-border">
              <div className="flex items-center gap-1.5 text-xs font-semibold uppercase tracking-wider text-muted-foreground">
                <ShieldAlert className="h-3.5 w-3.5 text-amber-500" />
                <span>What this answer cannot establish</span>
              </div>
              <ul className="space-y-1.5 pl-4 text-xs text-muted-foreground list-disc">
                {answer.limitations.map((limit, idx) => (
                  <li key={idx} className="leading-relaxed">
                    {limit}
                  </li>
                ))}
              </ul>
            </div>
          )}
        </section>
      )}
    </div>
  );
}

interface AskHireMeDrawerProps {
  jobId: string;
  jobTitle?: string;
  companyName?: string;
  isOpen: boolean;
  onClose: () => void;
}

export function AskHireMeDrawer({
  jobId,
  jobTitle,
  companyName,
  isOpen,
  onClose,
}: AskHireMeDrawerProps) {
  return (
    <Sheet open={isOpen} onOpenChange={open => { if (!open) onClose(); }}>
      <SheetContent
        side="right"
        className="w-full sm:max-w-xl overflow-y-auto p-0"
      >
        <SheetHeader className="sr-only">
          <SheetTitle>Ask HireMe - Contextual Job Research</SheetTitle>
        </SheetHeader>
        <div className="flex flex-col h-full">
          <div className="border-b border-border px-6 py-4 flex items-center justify-between">
            <div className="flex items-center gap-2">
              <Sparkles className="h-4 w-4 text-primary" />
              <span className="font-semibold text-sm">Ask HireMe</span>
            </div>
            <Link
              href={`/research?jobId=${encodeURIComponent(jobId)}`}
              className="inline-flex items-center min-h-10 text-xs text-muted-foreground hover:text-foreground underline underline-offset-4"
              onClick={onClose}
            >
              Open full page
            </Link>
          </div>
          <div className="flex-1 overflow-y-auto">
            <AskHireMePanel
              jobId={jobId}
              jobTitle={jobTitle}
              companyName={companyName}
            />
          </div>
        </div>
      </SheetContent>
    </Sheet>
  );
}
