'use client';

import React, { useState, useEffect, useRef } from 'react';
import Link from 'next/link';
import {
  MapPin,
  Loader2,
  FileSearch,
  ExternalLink,
  Bookmark,
  Share2,
  Check,
  Clock,
  Briefcase,
  DollarSign,
  Globe,
  CheckCircle2,
  Flag,
  AlertTriangle,
  GraduationCap,
  Sparkles,
  Target,
  ChevronLeft,
  ChevronRight,
  Code2,
  Layers,
  MessageSquareText,
} from 'lucide-react';
import { JobPosting } from '@/types/job';
import { usePreferences } from '@/context/PreferencesContext';
import { useChat } from '@/context/ChatContext';
import { Button } from '@/components/ui/button';
import { Badge } from '@/components/ui/badge';
import { toast } from 'sonner';
import { setPendingApplication, fetchSimilarJobs } from '@/lib/api';
import { getCanonicalCompanyName } from '@/lib/companyLogo';
import { formatExperienceRange, formatWorkArrangement, formatEmploymentType, formatDegreeRequirements } from '@/lib/experience';
import { formatSalary } from '@/lib/currency';
import { CompanyLogo } from '@/components/ui/CompanyLogo';
import { JobEvidencePanel } from '@/components/explore/JobEvidencePanel';
import { AskHireMeDrawer } from '@/components/explore/AskHireMePanel';

// ── ATS Taxonomy & Extraction (Requirement 7) ─────────────────
interface AtsCategory {
  category: string;
  keywords: { label: string; regex: RegExp }[];
}

const ATS_CATEGORIES: AtsCategory[] = [
  {
    category: 'Languages',
    keywords: [
      { label: 'Python', regex: /\bpython\b/i },
      { label: 'Go', regex: /\b(?:golang|go)\b/i },
      { label: 'Java', regex: /\bjava\b(?!\s*script)/i },
      { label: 'TypeScript', regex: /\btypescript\b|\bts\b/i },
      { label: 'JavaScript', regex: /\bjavascript\b|\bjs\b/i },
      { label: 'C++', regex: /(?:^|[^\w+])C\+\+(?:[^\w+]|$)/i },
      { label: 'C#', regex: /(?:^|[^\w#])C\#(?:[^\w#]|$)|\bdotnet\b|\b\.net\b/i },
      { label: 'Rust', regex: /\brust\b/i },
      { label: 'SQL', regex: /\bsql\b|\bpostgresql\b|\bmysql\b/i },
      { label: 'Bash', regex: /\bbash\b|\bshell\s+script/i },
    ],
  },
  {
    category: 'Cloud/Infra',
    keywords: [
      { label: 'AWS', regex: /\baws\b|\bamazon\s+web\s+services\b/i },
      { label: 'Azure', regex: /\bazure\b/i },
      { label: 'GCP', regex: /\bgcp\b|\bgoogle\s+cloud\b/i },
      { label: 'Kubernetes', regex: /\bkubernetes\b|\bk8s\b/i },
      { label: 'Docker', regex: /\bdocker\b|\bcontainers?\b/i },
      { label: 'Terraform', regex: /\bterraform\b|\biac\b/i },
      { label: 'CI/CD', regex: /\bci\/cd\b|\bci\s*\/\s*cd\b|\bcontinuous\s+integration\b/i },
      { label: 'Linux', regex: /\blinux\b|\bunix\b/i },
    ],
  },
  {
    category: 'Systems/Architecture',
    keywords: [
      { label: 'Distributed Systems', regex: /\bdistributed\s+systems?\b/i },
      { label: 'Microservices', regex: /\bmicroservices?\b/i },
      { label: 'REST APIs', regex: /\brest(?:ful)?(?:\s+apis?)?\b/i },
      { label: 'GraphQL', regex: /\bgraphql\b/i },
      { label: 'Kafka', regex: /\bkafka\b/i },
      { label: 'Redis', regex: /\bredis\b/i },
      { label: 'PostgreSQL', regex: /\bpostgres(?:ql)?\b/i },
    ],
  },
  {
    category: 'Core Competencies',
    keywords: [
      { label: 'System Design', regex: /\bsystem\s+design\b/i },
      { label: 'Scalability', regex: /\bscalab(?:le|ility)\b/i },
      { label: 'High Availability', regex: /\bhigh\s+availability\b|\bha\b/i },
      { label: 'OOP', regex: /\boop\b|object-oriented/i },
      { label: 'Agile', regex: /\bagile\b|\bscrum\b/i },
      { label: 'Concurrency', regex: /\bconcurrency\b|\bmultithreading\b|\bconcurrent\b/i },
      { label: 'Performance Optimization', regex: /\bperformance\s+optimization\b|\bperformance\s+tuning\b|\blatency\b/i },
    ],
  },
];

export function extractAtsKeywordsByCategory(job: JobPosting): { category: string; keywords: string[] }[] {
  const basicQuals = Array.isArray(job.basicQualifications)
    ? job.basicQualifications.join(' ')
    : typeof job.basicQualifications === 'string'
    ? job.basicQualifications
    : '';

  const corpus = [
    job.title,
    job.skills.join(' '),
    basicQuals,
    job.descriptionMarkdown || '',
    job.descriptionHtml || '',
  ].join(' ');

  const result: { category: string; keywords: string[] }[] = [];

  for (const cat of ATS_CATEGORIES) {
    const matched: string[] = [];
    for (const kw of cat.keywords) {
      if (kw.label === 'Go') {
        const hasGoSkill = job.skills.some((s) => s.toLowerCase() === 'go' || s.toLowerCase() === 'golang');
        const hasGoRegex = /\bgolang\b|\bgo\s+(?:programming|language|developer|engineer|backend)\b/i.test(corpus);
        if (hasGoSkill || hasGoRegex) {
          matched.push(kw.label);
        }
      } else if (kw.regex.test(corpus)) {
        matched.push(kw.label);
      }
    }
    if (matched.length > 0) {
      result.push({ category: cat.category, keywords: matched });
    }
  }

  return result;
}

// ── Job summary Extractors (Requirement 6) ──────────────────
function getSnapshotTopSkills(job: JobPosting): string {
  if (job.skills && job.skills.length > 0) {
    return job.skills.slice(0, 5).join(', ');
  }
  const ats = extractAtsKeywordsByCategory(job);
  const flat = ats.flatMap((g) => g.keywords);
  if (flat.length > 0) {
    return flat.slice(0, 5).join(', ');
  }
  return 'Skills not listed';
}

function getSnapshotExperience(job: JobPosting): string {
  return formatExperienceRange(job) || 'Experience not listed';
}

function getSnapshotCoreFocus(job: JobPosting): string {
  const corpus = [job.title, job.skills.join(' '), job.descriptionMarkdown || ''].join(' ').toLowerCase();

  const focusMatches: string[] = [];
  const FOCUS_CANDIDATES = [
    { label: 'Distributed Systems', test: /distributed|high\s*scale|microservice/ },
    { label: 'High-Scale APIs', test: /rest\s*api|graphql|grpc|api\s*design/ },
    { label: 'Cloud Infrastructure', test: /aws|azure|gcp|cloud|kubernetes|docker|terraform/ },
    { label: 'Cloud Security', test: /security|zero\s*trust|infosec|compliance/ },
    { label: 'Frontend Architecture', test: /react|frontend|ui\/ux|web\s*app|client/ },
    { label: 'Full-Stack Delivery', test: /full\s*stack|fullstack|end-to-end/ },
    { label: 'Data Engineering', test: /data\s*pipeline|etl|kafka|spark|big\s*data/ },
    { label: 'AI & Machine Learning', test: /machine\s*learning|ai\b|deep\s*learning|llm|nlp/ },
    { label: 'Performance Optimization', test: /performance|latency|high\s*throughput|concurrency/ },
    { label: 'Site Reliability & DevOps', test: /sre|devops|reliability|observability|ci\/cd/ },
  ];

  for (const item of FOCUS_CANDIDATES) {
    if (item.test.test(corpus)) {
      focusMatches.push(item.label);
    }
    if (focusMatches.length >= 3) break;
  }

  if (focusMatches.length === 0) {
    return 'No focus areas identified';
  }
  return focusMatches.join(', ');
}

function getSnapshotWorkSetup(job: JobPosting): string {
  const emp = formatEmploymentType(job.jobType);
  const arr = formatWorkArrangement(job.workSetup);
  const loc =
    job.workSetup === 'remote'
      ? 'Remote'
      : [job.location?.city, job.location?.country].filter(Boolean).join(', ') || 'Location not listed';
  return `${emp} · ${arr} · ${loc}`;
}

// ── Structured Job Description Parser & Formatter ─────────────
interface ParsedDescBlock {
  type: 'HEADING' | 'BULLETS' | 'PARA';
  content?: string;
  items?: string[];
}

function parseInlineMarkdown(text: string): React.ReactNode {
  if (!text) return '';
  const parts: React.ReactNode[] = [];
  const regex = /(\*\*.*?\*\*|\*.*?\*|`.*?`|<(?:strong|b)[^>]*>.*?<\/(?:strong|b)>|<(?:em|i)[^>]*>.*?<\/(?:em|i)>)/gi;
  let lastIndex = 0;
  let match: RegExpExecArray | null;
  let idx = 0;

  while ((match = regex.exec(text)) !== null) {
    if (match.index > lastIndex) {
      parts.push(text.substring(lastIndex, match.index));
    }
    const token = match[0];
    if (token.startsWith('**') && token.endsWith('**')) {
      parts.push(
        <strong key={idx++} className="font-bold text-foreground">
          {token.slice(2, -2)}
        </strong>
      );
    } else if (token.startsWith('*') && token.endsWith('*')) {
      parts.push(
        <em key={idx++} className="italic text-foreground/90">
          {token.slice(1, -1)}
        </em>
      );
    } else if (token.startsWith('`') && token.endsWith('`')) {
      parts.push(
        <code key={idx++} className="px-1.5 py-0.5 rounded bg-muted font-mono text-xs">
          {token.slice(1, -1)}
        </code>
      );
    } else if (/^<(?:strong|b)[^>]*>(.*?)<\/(?:strong|b)>$/i.test(token)) {
      const inner = token.replace(/^<(?:strong|b)[^>]*>/i, '').replace(/<\/(?:strong|b)>$/i, '');
      parts.push(
        <strong key={idx++} className="font-bold text-foreground">
          {inner}
        </strong>
      );
    } else if (/^<(?:em|i)[^>]*>(.*?)<\/(?:em|i)>$/i.test(token)) {
      const inner = token.replace(/^<(?:em|i)[^>]*>/i, '').replace(/<\/(?:em|i)>$/i, '');
      parts.push(
        <em key={idx++} className="italic text-foreground/90">
          {inner}
        </em>
      );
    }
    lastIndex = regex.lastIndex;
  }
  if (lastIndex < text.length) {
    parts.push(text.substring(lastIndex));
  }
  return parts.length > 0 ? parts : text;
}

function parseJobDescriptionBlocks(raw: string): ParsedDescBlock[] {
  if (!raw || typeof raw !== 'string') return [];

  // 1. Decode entities & clean boilerplate
  let text = raw
    .replace(/&lt;/gi, '<')
    .replace(/&gt;/gi, '>')
    .replace(/&quot;/gi, '"')
    .replace(/&#39;/gi, "'")
    .replace(/&apos;/gi, "'")
    .replace(/&amp;/gi, '&')
    .replace(/&nbsp;/gi, ' ')
    .replace(/&mdash;/gi, '—')
    .replace(/&ndash;/gi, '–')
    .replace(/&bull;/gi, '•');

  text = text.replace(/<!DOCTYPE[^>]*>/gi, '');
  text = text.replace(/<html[^>]*>[\s\S]*?<body[^>]*>/gi, '');
  text = text.replace(/<\/?(?:html|body|head|title)[^>]*>/gi, '');
  text = text.replace(/^\s*Cleaned Document\s*$/gim, '');

  // 2. Normalize HTML block elements to clean line breaks
  text = text.replace(/<br\s*\/?>/gi, '\n');
  text = text.replace(/<\/?(?:p|div|section|article|blockquote)[^>]*>/gi, '\n\n');
  text = text.replace(/<li[^>]*>/gi, '\n• ');
  text = text.replace(/<\/li>/gi, '\n');
  text = text.replace(/<h([1-6])[^>]*>(.*?)<\/h\1>/gi, '\n\n### $2\n\n');
  text = text.replace(/<(?!(\/?(?:b|strong|i|em|code)\b))[^>]+>/gi, '');
  text = text.replace(/\r\n/g, '\n').replace(/\r/g, '\n');

  const rawLines = text.split('\n').map((l) => l.trim());

  const HEADING_REGEX =
    /^(#{1,6}\s+.*|(?:key job responsibilities|responsibilities|core responsibilities|duties & responsibilities|basic qualifications|preferred qualifications|minimum qualifications|required qualifications|qualifications|requirements|about the team|a day in the life|about us|who we are|what you['’]ll do|what you will do|what you['’]ll be doing|role responsibilities|what we offer|benefits|perks & benefits|compensation|equal opportunity employer|diversity & inclusion):?)$/i;

  const blocks: ParsedDescBlock[] = [];
  let currentBullets: string[] = [];
  let currentPara: string[] = [];

  const flushPara = () => {
    if (currentPara.length > 0) {
      blocks.push({ type: 'PARA', content: currentPara.join(' ') });
      currentPara = [];
    }
  };

  const flushBullets = () => {
    if (currentBullets.length > 0) {
      blocks.push({ type: 'BULLETS', items: currentBullets });
      currentBullets = [];
    }
  };

  for (const line of rawLines) {
    if (!line) {
      flushPara();
      continue;
    }

    // Heading Detection
    let isHeading = false;
    let cleanHeading = '';

    if (line.startsWith('#')) {
      isHeading = true;
      cleanHeading = line.replace(/^#{1,6}\s*/, '').trim();
    } else if (HEADING_REGEX.test(line)) {
      isHeading = true;
      cleanHeading = line.replace(/:$/, '').trim();
    } else if (line.length <= 60 && line.endsWith(':') && !/^[-*•·–—\d]/.test(line)) {
      isHeading = true;
      cleanHeading = line.slice(0, -1).trim();
    } else if (
      line.length >= 4 &&
      line.length <= 50 &&
      line === line.toUpperCase() &&
      /[A-Z]/.test(line) &&
      !/^[-*•·–—\d]/.test(line)
    ) {
      isHeading = true;
      cleanHeading = line.trim();
    }

    if (isHeading) {
      flushPara();
      flushBullets();
      blocks.push({ type: 'HEADING', content: cleanHeading });
      continue;
    }

    // Bullet Point Detection
    const bulletMatch = line.match(/^[-*•·–—\u2022\u25cf\u25aa\u2023\u2219]\s+(.*)/);
    if (bulletMatch) {
      flushPara();
      currentBullets.push(bulletMatch[1]);
      continue;
    }

    const numMatch = line.match(/^\d+[\.)]\s+(.*)/);
    if (numMatch) {
      flushPara();
      currentBullets.push(numMatch[1]);
      continue;
    }

    // Continue bullets if line was an item clause without explicit bullet symbol
    if (
      currentBullets.length > 0 &&
      (line.length < 150 || line.endsWith(';') || line.endsWith('.')) &&
      !line.includes('. ') &&
      line.length < 120
    ) {
      currentBullets.push(line);
      continue;
    }

    flushBullets();
    currentPara.push(line);
  }

  flushPara();
  flushBullets();

  return blocks;
}

function renderFormattedJobDescription(raw: string) {
  if (!raw || !raw.trim()) {
    return (
      <p className="text-base text-muted-foreground italic">No detailed description available for this role.</p>
    );
  }

  const blocks = parseJobDescriptionBlocks(raw);

  if (blocks.length === 0) {
    return (
      <p className="text-base sm:text-lg text-foreground/85 leading-relaxed">{raw}</p>
    );
  }

  return (
    <div className="space-y-4 sm:space-y-5 text-base sm:text-[17px] leading-relaxed text-foreground/85">
      {blocks.map((block, idx) => {
        if (block.type === 'HEADING') {
          return (
            <div key={idx} className="pt-6 pb-2 border-b border-border/50 first:pt-1">
              <h3 className="text-base sm:text-lg font-bold text-foreground tracking-tight flex items-center gap-2.5">
                <span className="w-2 h-2 rounded-full bg-primary shrink-0" />
                <span>{parseInlineMarkdown(block.content || '')}</span>
              </h3>
            </div>
          );
        }

        if (block.type === 'BULLETS') {
          return (
            <ul key={idx} className="space-y-2.5 my-3 pl-1">
              {block.items?.map((item, iIdx) => (
                <li
                  key={iIdx}
                  className="flex items-start gap-3 text-base sm:text-[17px] text-foreground/90 leading-relaxed"
                >
                  <span className="w-1.5 h-1.5 rounded-full bg-navy-500/80 mt-2.5 shrink-0" />
                  <span className="flex-1">{parseInlineMarkdown(item)}</span>
                </li>
              ))}
            </ul>
          );
        }

        return (
          <p
            key={idx}
            className="text-base sm:text-[17px] text-foreground/85 leading-relaxed sm:leading-7 mb-4"
          >
            {parseInlineMarkdown(block.content || '')}
          </p>
        );
      })}
    </div>
  );
}

function relativeTime(dateStr?: string | null): { display: string; relative: string; formatted: string } | null {
  if (!dateStr) return null;
  try {
    const d = new Date(dateStr);
    if (isNaN(d.getTime())) return null;
    const diffHours = (Date.now() - d.getTime()) / 3_600_000;
    let relative = 'just now';
    if (diffHours >= 48) relative = `${Math.floor(diffHours / 24)} days ago`;
    else if (diffHours >= 24) relative = '1 day ago';
    else if (diffHours >= 2) relative = `${Math.floor(diffHours)} hours ago`;
    else if (diffHours >= 1) relative = '1 hour ago';
    else if (diffHours > 0) {
      const mins = Math.floor(diffHours * 60);
      relative = mins <= 1 ? 'just now' : `${mins} minutes ago`;
    }
    const months = ['Jan', 'Feb', 'Mar', 'Apr', 'May', 'Jun', 'Jul', 'Aug', 'Sep', 'Oct', 'Nov', 'Dec'];
    const formatted = `${d.getDate()} ${months[d.getMonth()]} ${d.getFullYear()}`;
    const display = `${formatted} (${relative})`;
    return { display, relative, formatted };
  } catch {
    return null;
  }
}

interface JobDetailPanelProps {
  job: JobPosting | null;
  isLoading: boolean;
  hasResume?: boolean;
  error?: string | null;
  standalone?: boolean;
  onSelectJob?: (id: string) => void;
}

export function JobDetailPanel({ job, isLoading, onSelectJob, error, standalone = false }: JobDetailPanelProps) {
  const { isJobSaved, toggleSaveJob, currency, isJobReported, reportJobDead, profile, currentUser } = usePreferences();
  const { setActiveJob, openChatWithPrompt } = useChat();
  const [isCopied, setIsCopied] = useState(false);
  const [isReportingOpen, setIsReportingOpen] = useState(false);
  const [reportReason, setReportReason] = useState('expired');
  const [isReporting, setIsReporting] = useState(false);
  const [similarJobs, setSimilarJobs] = useState<JobPosting[]>([]);
  const [isAskHireMeOpen, setIsAskHireMeOpen] = useState(false);
  const carouselRef = useRef<HTMLDivElement>(null);
  const Title = standalone ? 'h1' : 'h2';

  useEffect(() => {
    setActiveJob(job ?? null);
    return () => setActiveJob(null);
  }, [job, setActiveJob]);

  useEffect(() => {
    if (!job?.id) {
      setSimilarJobs([]);
      return;
    }
    const controller = new AbortController();
    fetchSimilarJobs(job.id, 8, controller.signal)
      .then((jobs) => {
        if (!controller.signal.aborted) {
          setSimilarJobs(jobs);
        }
      })
      .catch((err: unknown) => {
        if ((err as { name?: string })?.name === 'AbortError' || controller.signal.aborted) {
          return;
        }
      });
    return () => {
      controller.abort();
      setSimilarJobs([]);
    };
  }, [job?.id]);

  const scrollCarousel = (direction: 'left' | 'right') => {
    if (!carouselRef.current) return;
    const scrollAmount = 240;
    carouselRef.current.scrollBy({
      left: direction === 'left' ? -scrollAmount : scrollAmount,
      behavior: window.matchMedia('(prefers-reduced-motion: reduce)').matches ? 'auto' : 'smooth',
    });
  };

  if (isLoading) {
    return (
      <div role="status" className="flex flex-col items-center justify-center min-h-60 h-full gap-3 text-muted-foreground">
        <Loader2 className="w-8 h-8 animate-spin text-primary" />
        <span className="text-sm font-medium">Loading role details…</span>
      </div>
    );
  }

  if (!job) {
    return (
      <div role={error ? "alert" : "status"} className="flex flex-col items-center justify-center min-h-60 h-full gap-4 text-muted-foreground px-8 text-center">
        <div className="w-16 h-16 rounded-2xl bg-secondary/60 border border-border flex items-center justify-center">
          <FileSearch className="w-7 h-7 text-muted-foreground" />
        </div>
        <div>
          <p className="text-sm font-semibold text-foreground">{error ? 'Job details unavailable' : 'Select a job to view details'}</p>
          <p className="text-xs text-muted-foreground mt-1">{error || 'Choose a job from the list.'}</p>
        </div>
      </div>
    );
  }

  const isSampleData = 'isSampleData' in job && Boolean(job.isSampleData);
  const canonicalName = getCanonicalCompanyName(job.company.name, job.company.domain);
  const saved = isJobSaved(job.id);
  const reported = isJobReported ? isJobReported(job.id) : false;
  const salary = formatSalary(job.salary, currency);
  const postedInfo = relativeTime(job.postedAt);

  const userPreferredSkills = profile?.preferences?.primaryTechStack || [];
  const matchedSkillsSet = new Set([
    ...(job.matchedResumeSkills || []).map((s) => s.toLowerCase()),
    ...userPreferredSkills.map((s) => s.toLowerCase()),
  ]);

  const handleToggleSave = () => {
    const isNowSaved = toggleSaveJob(job.id);
    toast[isNowSaved ? 'success' : 'info'](isNowSaved ? `Saved "${job.title}"` : 'Bookmark removed');
  };

  const handleShare = async () => {
    try {
      await navigator.clipboard.writeText(`${window.location.origin}/jobs/${encodeURIComponent(job.id)}`);
      setIsCopied(true);
      toast.success('Job link copied');
      setTimeout(() => setIsCopied(false), 2000);
    } catch {
      toast.error('Could not copy the link. Copy the address from your browser instead.');
    }
  };

  const handleReportDead = async () => {
    if (isReporting) return;
    setIsReporting(true);
    try {
      const submitted = await reportJobDead(job.id, reportReason);
      if (!submitted) throw new Error('Report was not submitted');
      setIsReportingOpen(false);
      toast.success('Listing reported');
    } catch {
      toast.error('Your report could not be sent. Please try again.');
    } finally {
      setIsReporting(false);
    }
  };

  const degrees = formatDegreeRequirements(job.degreeRequirements || job.acceptedDegrees);

  // ATS keywords grouped by category
  const atsCategorized = extractAtsKeywordsByCategory(job);

  // Job summary values
  const snapshotTopSkills = getSnapshotTopSkills(job);
  const snapshotExperience = getSnapshotExperience(job);
  const snapshotCoreFocus = getSnapshotCoreFocus(job);
  const snapshotWorkSetup = getSnapshotWorkSetup(job);

  // Description resolver logic (Requirement 6)
  const rawDescription =
    (job.descriptionHtml?.trim().length || 0) >= (job.descriptionMarkdown?.trim().length || 0)
      ? job.descriptionHtml || job.descriptionMarkdown || ''
      : job.descriptionMarkdown || job.descriptionHtml || '';

  return (
    <div key={job.id} className={standalone ? 'flex flex-col' : 'flex flex-col h-full min-h-0 overflow-hidden'}>
      <div
        data-lenis-prevent
        className={standalone ? '' : 'flex-1 min-h-0 overflow-y-auto panel-scroll-container'}
      >
        {/* ── Header: Company + Title + Actions ── */}
        <div className="px-4 sm:px-6 pt-6 pb-5 border-b border-border bg-background">
          {/* Row 1: Company logo + name + utility icons */}
          <div className="flex items-start justify-between gap-4 mb-4">
            <div className="flex items-center gap-3 min-w-0">
              <CompanyLogo
                name={job.company.name}
                domain={job.company.domain}
                logoUrl={job.company.logoUrl}
                size="md"
              />
              <div className="min-w-0">
                <p className="text-base font-semibold text-foreground truncate">{canonicalName}</p>
                {job.company.domain && (
                  <a
                    href={`https://${job.company.domain}`}
                    target="_blank"
                    rel="noreferrer"
                    className="text-xs sm:text-sm text-primary hover:underline flex items-center gap-1 mt-0.5"
                  >
                    <Globe className="w-3.5 h-3.5" />
                    {job.company.domain}
                  </a>
                )}
              </div>
            </div>
            <div className="flex items-center gap-1 shrink-0">
              <button
                type="button"
                onClick={handleShare}
                className="p-2 rounded-lg text-muted-foreground hover:text-foreground hover:bg-secondary/70 transition-colors"
                title="Share"
                aria-label="Copy job link"
              >
                {isCopied ? <Check className="w-4 h-4 text-emerald-600" /> : <Share2 className="w-4 h-4" />}
              </button>
              <button
                type="button"
                onClick={() => setIsAskHireMeOpen(true)}
                className="inline-flex items-center gap-1.5 px-3 py-1.5 text-xs font-medium rounded-lg border border-border bg-card text-foreground hover:bg-accent hover:text-accent-foreground transition-colors shadow-xs"
                title="Ask HireMe about this job"
                aria-label="Ask HireMe about this job"
              >
                <Sparkles className="w-3.5 h-3.5 text-primary" />
                <span>Ask HireMe</span>
              </button>
              <button
                type="button"
                onClick={handleToggleSave}
                className={`p-2 rounded-lg transition-colors ${
                  saved ? 'text-primary bg-accent' : 'text-muted-foreground hover:text-foreground hover:bg-secondary/70'
                }`}
                title={saved ? 'Remove bookmark' : 'Save job'}
                aria-label={saved ? 'Unsave job' : 'Save job'}
                aria-pressed={saved}
              >
                <Bookmark className={`w-4 h-4 ${saved ? 'fill-current' : ''}`} />
              </button>
            </div>
          </div>

          {isSampleData && <p role="status" className="mb-4 rounded-lg border border-border bg-secondary p-3 text-sm text-muted-foreground">Sample job · This listing demonstrates the interface and is not an active vacancy.</p>}
          {job.isDead && <p role="status" className="mb-4 rounded-lg border border-border bg-secondary p-3 text-sm text-muted-foreground">This listing is no longer available. You can keep it saved for reference or browse other jobs.</p>}
          {/* Row 2: Job Title */}
          <Title className="text-2xl font-semibold text-foreground leading-tight tracking-tight mb-4">{job.title}</Title>
          {!isSampleData && <JobEvidencePanel jobId={job.id} />}

          {/* Decision sequence step: Prepare application */}
          {!isSampleData && !job.isDead && (
            <div className="mb-4 rounded-xl border border-primary/25 bg-primary/5 p-4 flex flex-col sm:flex-row items-start sm:items-center justify-between gap-3 shadow-xs">
              <div className="space-y-1">
                <div className="flex items-center gap-2">
                  <span className="inline-flex items-center justify-center px-2 py-0.5 text-xs font-semibold rounded bg-primary/10 text-primary">
                    Decision Step
                  </span>
                  <h3 className="text-sm font-semibold text-foreground">Prepare Application</h3>
                </div>
                <p className="text-xs text-muted-foreground">
                  Complete the decision sequence (Overview &rarr; Eligibility &rarr; Requirements &rarr; History) and draft a targeted resume.
                </p>
              </div>
              <Link
                href={`/resumes?jobId=${encodeURIComponent(job.id)}`}
                className="inline-flex shrink-0 items-center gap-2 rounded-lg bg-primary px-4 py-2 text-sm font-semibold text-primary-foreground hover:opacity-90 transition-opacity shadow-sm"
              >
                <FileSearch className="w-4 h-4" />
                <span>Prepare Application</span>
              </Link>
            </div>
          )}

          {/* Row 3: Tags */}
          <div className="flex flex-wrap gap-2 mb-4">
            <span className="inline-flex items-center gap-1.5 px-3.5 py-1.5 rounded-md bg-secondary text-foreground text-xs sm:text-sm font-semibold">
              <MapPin className="w-3.5 h-3.5 text-muted-foreground" />
              {job.workSetup === 'remote'
                ? 'Remote'
                : [job.location?.city, job.location?.country].filter(Boolean).join(', ') || 'Location not listed'}
            </span>
            <span className="px-3.5 py-1.5 rounded-md bg-secondary text-foreground text-xs sm:text-sm font-semibold">
              {formatWorkArrangement(job.workSetup)}
            </span>
            <span className="px-3.5 py-1.5 rounded-md bg-secondary text-foreground text-xs sm:text-sm font-semibold">
              {formatEmploymentType(job.jobType)}
            </span>
            <span className="px-3.5 py-1.5 rounded-md bg-secondary text-foreground text-xs sm:text-sm font-semibold">
              {formatExperienceRange(job)}
            </span>
            {(job.studentEligible || job.studentFriendly) && (
              <span className="px-3.5 py-1.5 rounded-full bg-indigo-500/15 text-indigo-700 dark:text-indigo-300 border border-indigo-500/30 text-xs sm:text-sm font-semibold">
                {job.studentEligible ? 'Student Eligible' : 'Early Career'}
              </span>
            )}
          </div>

          {/* Row 4: Match Score */}
          {typeof job.matchScore === 'number' && (
            <div className="mb-4 p-3.5 rounded-xl bg-secondary/40 border border-border">
              <div className="flex items-center gap-2 mb-1">
                <Target aria-hidden="true" className="w-4 h-4 text-primary" />
                <span className="text-xs sm:text-sm font-semibold text-primary">
                  {job.matchScore}% preference match
                </span>
              </div>
              <p className="mb-2 text-xs text-muted-foreground">Based on your saved preferences. This score does not predict hiring outcomes.</p>
              {job.matchReasons && job.matchReasons.length > 0 && (
                <ul className="space-y-0.5">
                  {job.matchReasons.map((reason, i) => (
                    <li key={i} className="flex items-center gap-2 text-xs sm:text-sm text-foreground/80">
                      <span className="w-1.5 h-1.5 rounded-full bg-primary shrink-0" />
                      {reason}
                    </li>
                  ))}
                </ul>
              )}
            </div>
          )}

          {/* Row 5: Apply + Save buttons */}
          <div className="flex flex-wrap items-center gap-2">
            {!isSampleData && !job.isDead && (
              <Link
                href={`/resumes?jobId=${encodeURIComponent(job.id)}`}
                className="inline-flex items-center gap-2 rounded-lg bg-primary px-4 py-2.5 text-sm font-semibold text-primary-foreground hover:opacity-90 transition-opacity shadow-sm"
              >
                <FileSearch className="h-4 w-4" />
                <span>Prepare Application</span>
              </Link>
            )}
            {!isSampleData && !job.isDead && job.applyUrl ? <a
              href={job.applyUrl}
              target="_blank"
              rel="noreferrer"
              onClick={() =>
                setPendingApplication({
                  username: currentUser?.username,
                  jobId: job.id,
                  jobTitle: job.title,
                  companyName: job.company.name,
                  companyLogoUrl: job.company.logoUrl,
                  applyUrl: job.applyUrl,
                })
              }
            >
              <span className="inline-flex items-center gap-2 rounded-lg border border-input bg-background px-4 py-2.5 text-sm font-medium hover:bg-secondary hover:text-foreground">Apply on company site<ExternalLink aria-hidden="true" className="h-3.5 w-3.5" /></span>
            </a> : <span className="rounded-lg border border-border px-4 py-2.5 text-sm text-muted-foreground">{isSampleData ? 'Sample listing' : job.isDead ? 'Listing closed' : 'Application link unavailable'}</span>}
            <Button
              size="sm"
              variant="outline"
              onClick={handleToggleSave}
              className={`font-semibold gap-1.5 h-10 px-4 text-sm ${
                saved ? 'border-primary/40 text-primary bg-accent' : ''
              }`}
            >
              <Bookmark className={`w-3.5 h-3.5 ${saved ? 'fill-current text-primary' : ''}`} />
              <span>{saved ? 'Saved' : 'Save job'}</span>
            </Button>
            <Button
              size="sm"
              variant="outline"
              onClick={() => openChatWithPrompt()}
              className="font-semibold gap-1.5 h-9 px-4"
            >
              <MessageSquareText className="w-3.5 h-3.5" />
              <span>Ask Copilot</span>
            </Button>
            <Link href={`/interviews/new?jobId=${encodeURIComponent(job.id)}`}>
              <Button
                size="sm"
                variant="outline"
                className="font-semibold gap-1.5 h-9 px-4"
              >
                <Sparkles className="w-3.5 h-3.5 text-primary" />
                <span>Mock Interview</span>
              </Button>
            </Link>
          </div>


        </div>

        {/* ── Body ── */}
        <div className="px-4 sm:px-6 py-5 space-y-6">
          {/* Job Details grid */}
          <div>
            <h2 className="text-xs sm:text-sm font-bold uppercase tracking-wider text-muted-foreground mb-3">Job Details</h2>
            <div className="grid grid-cols-1 sm:grid-cols-2 gap-x-6 gap-y-3">
              {salary && (
                <div>
                  <p className="text-xs font-semibold uppercase tracking-wider text-muted-foreground mb-0.5 flex items-center gap-1">
                    <DollarSign className="w-3 h-3" /> Salary
                  </p>
                  <p className="text-sm sm:text-base font-semibold text-emerald-600 dark:text-emerald-400">{salary}</p>
                </div>
              )}
              {postedInfo && (
                <div>
                  <p className="text-xs font-semibold uppercase tracking-wider text-muted-foreground mb-0.5 flex items-center gap-1">
                    <Clock className="w-3 h-3" /> Date Posted
                  </p>
                  <p className="text-sm sm:text-base font-semibold text-foreground">{postedInfo.display}</p>
                </div>
              )}
              <div>
                <p className="text-xs font-semibold uppercase tracking-wider text-muted-foreground mb-0.5 flex items-center gap-1">
                  <MapPin className="w-3 h-3" /> Work Type
                </p>
                <p className="text-sm sm:text-base font-medium text-foreground">{formatWorkArrangement(job.workSetup)}</p>
              </div>
              <div>
                <p className="text-xs font-semibold uppercase tracking-wider text-muted-foreground mb-0.5 flex items-center gap-1">
                  <Briefcase className="w-3 h-3" /> Employment
                </p>
                <p className="text-sm sm:text-base font-medium text-foreground">{formatEmploymentType(job.jobType)}</p>
              </div>
              <div>
                <p className="text-xs font-semibold uppercase tracking-wider text-muted-foreground mb-0.5">Experience</p>
                <p className="text-sm sm:text-base font-medium text-foreground">{formatExperienceRange(job)}</p>
              </div>
              <div>
                <p className="text-xs font-semibold uppercase tracking-wider text-muted-foreground mb-0.5">Source</p>
                <p className="text-sm sm:text-base font-medium text-foreground capitalize">{job.sources[0]?.platform || 'Source not listed'}</p>
              </div>
            </div>
          </div>

          {/* Key Skills */}
          {job.skills.length > 0 && (
            <div>
              <h2 className="text-xs sm:text-sm font-bold uppercase tracking-wider text-muted-foreground mb-2">
                Key Skills
              </h2>
              <div className="flex flex-wrap gap-1.5">
                {job.skills.map((skill) => {
                  const isMatched = matchedSkillsSet.has(skill.toLowerCase());
                  return (
                    <span
                      key={skill}
                      className={`inline-flex items-center gap-1 px-3 py-1 rounded-full text-xs sm:text-sm font-medium border ${
                        isMatched
                          ? 'bg-emerald-500/15 text-emerald-700 dark:text-emerald-300 border-emerald-500/30'
                          : 'bg-secondary text-foreground border-border/80'
                      }`}
                    >
                      {isMatched && <Check className="w-2.5 h-2.5" />}
                      {skill}
                    </span>
                  );
                })}
              </div>
            </div>
          )}

          {/* ── Keywords found in this listing Section (Requirement 7) ── */}
          {atsCategorized.length > 0 && (
            <div className="space-y-3 p-4 rounded-xl bg-secondary/30 border border-border">
              <div className="flex items-center justify-between">
                <div className="flex items-center gap-2">
                  <Target className="w-4 h-4 text-indigo-600 dark:text-cyan-400" />
                  <h2 className="text-xs sm:text-sm font-bold uppercase tracking-wider text-indigo-950 dark:text-cyan-300">
                    Keywords found in this listing
                  </h2>
                </div>
                <span className="text-xs font-medium text-muted-foreground flex items-center gap-1">
                  <Sparkles className="w-3.5 h-3.5 text-cyan-600 dark:text-cyan-400" />
                  Scanner Matches
                </span>
              </div>

              <div className="space-y-2.5">
                {atsCategorized.map((group) => (
                  <div key={group.category} className="space-y-1.5">
                    <p className="text-xs font-semibold uppercase tracking-wider text-muted-foreground">
                      {group.category}
                    </p>
                    <div className="flex flex-wrap gap-1.5">
                      {group.keywords.map((kw) => (
                        <span
                          key={kw}
                          className="inline-flex items-center gap-1.5 px-3 py-1 rounded-lg text-xs sm:text-sm font-medium bg-indigo-500/10 text-indigo-700 dark:text-cyan-300 border border-indigo-500/20 dark:border-cyan-500/30 hover:bg-indigo-500/15 transition-colors"
                        >
                          <Target className="w-3.5 h-3.5 text-indigo-600 dark:text-cyan-400 shrink-0" />
                          <span>{kw}</span>
                        </span>
                      ))}
                    </div>
                  </div>
                ))}
              </div>
            </div>
          )}

          {/* Degree requirements */}
          {degrees.length > 0 && (
            <div className="p-3.5 rounded-xl bg-secondary/40 border border-border">
              <div className="flex items-center gap-2 mb-2">
                <GraduationCap className="w-4 h-4 text-primary" />
                <h2 className="text-xs sm:text-sm font-bold uppercase tracking-wider text-navy-800 dark:text-navy-300">Degree Requirements</h2>
              </div>
              <div className="flex flex-wrap gap-2">
                {degrees.map((deg, i) => (
                  <Badge key={i} variant="outline" className="text-xs sm:text-sm rounded-lg bg-card/80 border-border/70">
                    {deg}
                  </Badge>
                ))}
              </div>
            </div>
          )}

          {/* Benefits */}
          {job.benefits && job.benefits.length > 0 && (
            <div>
              <h2 className="text-xs sm:text-sm font-bold uppercase tracking-wider text-muted-foreground mb-2">Benefits</h2>
              <div className="grid grid-cols-2 gap-1.5">
                {job.benefits.map((b, i) => (
                  <div key={i} className="flex items-center gap-2 p-2 rounded-lg bg-card border border-border/60 text-xs sm:text-sm text-foreground/90">
                    <CheckCircle2 className="w-3.5 h-3.5 text-emerald-600 shrink-0" />
                    <span>{b}</span>
                  </div>
                ))}
              </div>
            </div>
          )}

          {/* ── Full Job Description Section (Requirement 6) ── */}
          <div className="border-t border-border/60 pt-5">
            <h2 className="text-xs sm:text-sm font-bold uppercase tracking-wider text-muted-foreground mb-3">Job Description</h2>

            {/* Job summary / 3-4 Point Summary Card (Requirement 6) */}
            <div className="rounded-lg border border-border bg-secondary/30 p-4 sm:p-5 mb-5">
              <div className="flex items-center justify-between gap-2 mb-3.5 pb-2.5 border-b border-indigo-500/15">
                <div className="flex items-center gap-2">
                  <Sparkles className="w-4 h-4 text-indigo-600 dark:text-cyan-400" />
                  <h3 className="text-xs sm:text-sm font-bold uppercase tracking-wider text-indigo-950 dark:text-cyan-300">
                    Job summary
                  </h3>
                </div>
                <span className="text-xs font-medium text-muted-foreground">Extracted from this listing</span>
              </div>

              <div className="grid grid-cols-1 sm:grid-cols-2 gap-4 text-xs sm:text-sm">
                {/* Point 1: Key Skills Required */}
                <div className="flex items-start gap-2.5">
                  <div className="p-1.5 rounded-lg bg-indigo-500/15 text-indigo-700 dark:text-indigo-300 shrink-0 mt-0.5">
                    <Code2 className="w-3.5 h-3.5" />
                  </div>
                  <div className="min-w-0">
                    <p className="font-semibold text-foreground/90">Key Skills Required</p>
                    <p className="text-muted-foreground mt-0.5 line-clamp-2">
                      {snapshotTopSkills}
                    </p>
                  </div>
                </div>

                {/* Point 2: Years of Experience */}
                <div className="flex items-start gap-2.5">
                  <div className="p-1.5 rounded-lg bg-cyan-500/15 text-cyan-700 dark:text-cyan-300 shrink-0 mt-0.5">
                    <Clock className="w-3.5 h-3.5" />
                  </div>
                  <div className="min-w-0">
                    <p className="font-semibold text-foreground/90">Years of Experience</p>
                    <p className="text-muted-foreground mt-0.5">
                      {snapshotExperience}
                    </p>
                  </div>
                </div>

                {/* Point 3: Core Focus & Keywords */}
                <div className="flex items-start gap-2.5">
                  <div className="p-1.5 rounded-lg bg-purple-500/15 text-purple-700 dark:text-purple-300 shrink-0 mt-0.5">
                    <Layers className="w-3.5 h-3.5" />
                  </div>
                  <div className="min-w-0">
                    <p className="font-semibold text-foreground/90">Core Focus & Keywords</p>
                    <p className="text-muted-foreground mt-0.5 line-clamp-2">
                      {snapshotCoreFocus}
                    </p>
                  </div>
                </div>

                {/* Point 4: Work Setup & Location */}
                <div className="flex items-start gap-2.5">
                  <div className="p-1.5 rounded-lg bg-emerald-500/15 text-emerald-700 dark:text-emerald-300 shrink-0 mt-0.5">
                    <MapPin className="w-3.5 h-3.5" />
                  </div>
                  <div className="min-w-0">
                    <p className="font-semibold text-foreground/90">Work Setup & Location</p>
                    <p className="text-muted-foreground mt-0.5">
                      {snapshotWorkSetup}
                    </p>
                  </div>
                </div>
              </div>
            </div>

            {/* Un-truncated Structured Description */}
            {renderFormattedJobDescription(rawDescription)}
          </div>

          {/* ── Company and sources Section (Requirement 9) ── */}
          <div className="border-t border-border/60 pt-5">
            <h2 className="text-xs sm:text-sm font-bold uppercase tracking-wider text-muted-foreground mb-3">Company and sources</h2>
            <div className="p-4 sm:p-5 rounded-xl bg-card border border-border/70 space-y-3">
              <div className="flex items-center gap-3">
                <CompanyLogo
                  name={job.company.name}
                  domain={job.company.domain}
                  logoUrl={job.company.logoUrl}
                  size="md"
                />
                <div>
                  <p className="text-sm sm:text-base font-semibold text-foreground">{canonicalName}</p>
                  {job.company.domain && (
                    <a
                      href={`https://${job.company.domain}`}
                      target="_blank"
                      rel="noreferrer"
                      className="text-xs sm:text-sm text-primary hover:underline flex items-center gap-1 mt-0.5"
                    >
                      <Globe className="w-3.5 h-3.5" />
                      {job.company.domain}
                    </a>
                  )}
                </div>
              </div>
              {job.sources.length > 0 && (
                <div className="flex flex-wrap gap-2 pt-2 border-t border-border/40">
                  {job.sources.map((s, i) => (
                    <a
                      key={i}
                      href={s.url}
                      target="_blank"
                      rel="noreferrer"
                      className="inline-flex items-center gap-1.5 px-3 py-1.5 rounded-lg text-xs font-mono bg-background border border-border hover:border-navy-500/40 text-muted-foreground hover:text-foreground transition-colors"
                    >
                      <Globe className="w-3 h-3 text-primary" />
                      <span className="uppercase">{s.platform}</span>
                      <ExternalLink className="w-2.5 h-2.5 opacity-60" />
                    </a>
                  ))}
                </div>
              )}
            </div>
          </div>

          {/* ── Similar Roles Carousel (Requirement 8) ── */}
          {similarJobs.length > 0 && (
            <div className="border-t border-border/60 pt-5 space-y-3">
              <div className="flex items-center justify-between">
                <h2 className="text-xs sm:text-sm font-bold uppercase tracking-wider text-muted-foreground">Similar Roles</h2>
                <div className="flex items-center gap-1">
                  <button
                    type="button"
                    onClick={() => scrollCarousel('left')}
                    className="p-1.5 rounded-lg border border-border text-muted-foreground hover:text-foreground hover:bg-secondary transition-colors"
                    title="Scroll left"
                    aria-label="Scroll left"
                  >
                    <ChevronLeft className="w-3.5 h-3.5" />
                  </button>
                  <button
                    type="button"
                    onClick={() => scrollCarousel('right')}
                    className="p-1.5 rounded-lg border border-border text-muted-foreground hover:text-foreground hover:bg-secondary transition-colors"
                    title="Scroll right"
                    aria-label="Scroll right"
                  >
                    <ChevronRight className="w-3.5 h-3.5" />
                  </button>
                </div>
              </div>

              <div
                ref={carouselRef}
                className="flex gap-3 overflow-x-auto pb-3 pt-1 scrollbar-thin snap-x scroll-smooth"
              >
                {similarJobs.map((sj) => {
                  const sjLocation =
                    sj.workSetup === 'remote'
                      ? 'Remote'
                      : [sj.location?.city, sj.location?.country].filter(Boolean).join(', ') || 'Location not listed';
                  const sjWorkSetup =
                    formatWorkArrangement(sj.workSetup) || (sj.workSetup === 'remote' ? 'Remote' : 'Onsite');
                  const sjJobType = formatEmploymentType(sj.jobType) || 'Full-time';
                  const sjExp = formatExperienceRange(sj);

                  return (
                    <Link
                      key={sj.id}
                      href={`/jobs/${encodeURIComponent(sj.id)}`}
                      onClick={event => {
                        if (onSelectJob && !event.metaKey && !event.ctrlKey && !event.shiftKey && !event.altKey) {
                          event.preventDefault();
                          onSelectJob(sj.id);
                        }
                      }}
                      className="w-64 min-h-52 shrink-0 snap-start flex flex-col justify-between p-3.5 sm:p-4 rounded-lg border border-border bg-card hover:border-primary/50 transition-colors text-left group cursor-pointer"
                    >
                      {/* Top: Company logo (sm) + Company name */}
                      <div className="flex items-center justify-between gap-2">
                        <div className="flex items-center gap-2 min-w-0">
                          <CompanyLogo
                            name={sj.company.name}
                            domain={sj.company.domain}
                            logoUrl={sj.company.logoUrl}
                            size="sm"
                          />
                          <span className="text-xs sm:text-sm font-semibold text-foreground truncate max-w-[130px]">
                            {sj.company.name}
                          </span>
                        </div>
                        <span className="text-primary opacity-0 group-hover:opacity-100 transition-opacity text-xs font-bold">
                          &rarr;
                        </span>
                      </div>

                      {/* Middle: Job Title (line-clamp-2) */}
                      <div className="my-1.5">
                        <p className="text-sm sm:text-base font-bold line-clamp-2 group-hover:text-primary transition-colors leading-snug">
                          {sj.title}
                        </p>
                      </div>

                      {/* Overview Tags: Location, Work Setup, Job Type, Experience (Requirement 2) */}
                      <div className="flex flex-wrap gap-1.5 my-auto">
                        {/* Location Tag */}
                        <span className="inline-flex items-center gap-1 px-2.5 py-1 rounded-md bg-secondary text-xs font-medium text-foreground/80 max-w-full">
                          <MapPin className="w-3 h-3 shrink-0 text-navy-500" />
                          <span className="truncate max-w-[150px]">{sjLocation}</span>
                        </span>

                        {/* Work Setup Tag */}
                        <span className="inline-flex items-center px-2.5 py-1 rounded-md bg-secondary text-xs font-medium text-foreground/80">
                          {sjWorkSetup}
                        </span>

                        {/* Job Type Tag */}
                        <span className="inline-flex items-center px-2.5 py-1 rounded-md bg-secondary text-xs font-medium text-foreground/80">
                          {sjJobType}
                        </span>

                        {/* Experience Tag */}
                        {sjExp && sjExp !== 'Exp: Not specified' && (
                          <span className="inline-flex items-center px-2.5 py-1 rounded-md bg-secondary text-xs font-medium text-foreground/80">
                            {sjExp}
                          </span>
                        )}
                      </div>

                      {/* Bottom Footer: View Role -> */}
                      <div className="pt-2 border-t border-border/50 flex items-center justify-between text-xs text-muted-foreground">
                        <span className="text-[11px] text-muted-foreground/80 font-medium">Similar Opening</span>
                        <span className="text-primary font-semibold group-hover:translate-x-0.5 transition-transform flex items-center text-[11px]">
                          View Role &rarr;
                        </span>
                      </div>
                    </Link>
                  );
                })}
              </div>
            </div>
          )}

          {/* ── Report a Problem ── */}
          {!isSampleData && <div className="border-t border-border/60 pt-4 pb-6">
            {reported ? (
              <div className="p-3 rounded-lg bg-amber-500/10 border border-amber-500/25 text-amber-800 dark:text-amber-300 text-xs flex items-center gap-2 font-medium">
                <AlertTriangle className="w-4 h-4 text-amber-600 shrink-0" />
                <span>You reported a problem with this listing.</span>
              </div>
            ) : isReportingOpen ? (
              <div className="p-3.5 rounded-xl bg-card border border-destructive/30 space-y-3">
                <div className="flex items-center justify-between">
                  <span className="text-xs font-bold text-destructive flex items-center gap-1.5">
                    <Flag className="w-3.5 h-3.5" /> Report a listing problem
                  </span>
                  <button
                    type="button"
                    onClick={() => setIsReportingOpen(false)}
                    className="text-xs text-muted-foreground hover:text-foreground"
                  >
                    Cancel
                  </button>
                </div>
                <div className="space-y-1.5 text-xs">
                  {[
                    { value: 'expired', label: 'Role is closed or portal unavailable' },
                    { value: '404', label: 'ATS link returns 404 / broken page' },
                    { value: 'spam', label: 'Misleading, spam, or recruiter repost' },
                  ].map((opt) => (
                    <label key={opt.value} className="flex items-center gap-2 cursor-pointer">
                      <input
                        type="radio"
                        name="reportReason"
                        value={opt.value}
                        checked={reportReason === opt.value}
                        onChange={() => setReportReason(opt.value)}
                        className="accent-navy-500"
                      />
                      <span>{opt.label}</span>
                    </label>
                  ))}
                </div>
                <Button variant="destructive" size="sm" disabled={isReporting} onClick={handleReportDead} className="w-full text-xs font-semibold">
                  {isReporting ? 'Sending report…' : 'Send report'}
                </Button>
              </div>
            ) : (
              <Button
                variant="outline"
                size="sm"
                onClick={() => setIsReportingOpen(true)}
                className="w-full text-xs text-muted-foreground hover:text-destructive hover:border-destructive/40 gap-1.5"
              >
                <Flag className="w-3.5 h-3.5" />
                Report a problem
              </Button>
            )}
          </div>}
          {!isSampleData && (
            <AskHireMeDrawer
              jobId={job.id}
              jobTitle={job.title}
              companyName={job.company?.name}
              isOpen={isAskHireMeOpen}
              onClose={() => setIsAskHireMeOpen(false)}
            />
          )}
        </div>
      </div>
    </div>
  );
}
