'use client';

import React, { useState, useEffect, useRef } from 'react';
import { motion } from 'framer-motion';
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
  Upload,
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

// ── Company Profiles (Requirement 9) ──────────────────────────
export const COMPANY_PROFILES: Record<string, string> = {
  amazon:
    'Amazon is a global technology enterprise guided by customer obsession. World leader in cloud infrastructure (AWS), global e-commerce, digital streaming, and frontier artificial intelligence innovation.',
  microsoft:
    'Microsoft develops platforms and enterprise tools powered by artificial intelligence. Global leader in cloud infrastructure (Azure), productivity software, personal computing, and gaming.',
  uber:
    'Uber reimagines how the world moves for the better. Operating across 70+ countries, revolutionizing urban transit, delivery platforms, freight, and autonomous logistics.',
  google:
    "Google organizes the world's information and makes it universally accessible and useful. Industry pioneer in search technology, cloud computing (GCP), Android, and artificial intelligence.",
  meta:
    'Meta builds technologies that help people connect, find communities, and grow businesses. Creator of Facebook, Instagram, WhatsApp, and the open-source Llama AI ecosystem.',
  netflix:
    "Netflix is the world's leading streaming entertainment service with over 260 million subscribers worldwide, operating massive-scale distributed media streaming architectures.",
  rubrik:
    "Rubrik is on a mission to secure the world's data. Leading enterprise zero-trust cybersecurity and data management platform protecting against ransomware and cyber risk.",
  stripe:
    'Stripe is a financial infrastructure platform for businesses, powering billions of dollars in global transactions annually from startups to Fortune 500 enterprises.',
  figma:
    'Figma is the leading collaborative design and prototyping platform connecting design, engineering, and product teams to build software together.',
};

export function getCompanyProfile(canonicalName: string, companyName: string, domain?: string): string {
  const cNorm = canonicalName.toLowerCase();
  const nameNorm = companyName.toLowerCase();
  const dNorm = (domain || '').toLowerCase();

  for (const [key, bio] of Object.entries(COMPANY_PROFILES)) {
    if (cNorm.includes(key) || nameNorm.includes(key) || dNorm.includes(key)) {
      return bio;
    }
  }
  return `${canonicalName} is an industry-leading technology organization actively hiring engineering and product talent.`;
}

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

// ── Role Snapshot Extractors (Requirement 6) ──────────────────
function getSnapshotTopSkills(job: JobPosting): string {
  if (job.skills && job.skills.length > 0) {
    return job.skills.slice(0, 5).join(', ');
  }
  const ats = extractAtsKeywordsByCategory(job);
  const flat = ats.flatMap((g) => g.keywords);
  if (flat.length > 0) {
    return flat.slice(0, 5).join(', ');
  }
  return 'Full-Stack, Software Engineering';
}

function getSnapshotExperience(job: JobPosting): string {
  const exp = formatExperienceRange(job);
  if (exp && exp !== 'Experience not specified') {
    return exp;
  }
  switch (job.experienceLevel) {
    case 'entry':
      return '0–2 years (Early Career / Entry)';
    case 'mid':
      return '2–5 years (Mid-Level)';
    case 'senior':
      return '5+ years (Senior)';
    case 'lead':
      return '7+ years (Staff / Principal)';
    case 'executive':
      return '10+ years (Leadership / Exec)';
    default:
      return 'Not specified (All levels welcome)';
  }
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
    return 'Distributed Systems, High-Scale APIs, Cloud Infrastructure';
  }
  return focusMatches.join(', ');
}

function getSnapshotWorkSetup(job: JobPosting): string {
  const emp = formatEmploymentType(job.jobType);
  const arr = formatWorkArrangement(job.workSetup);
  const loc =
    job.workSetup === 'remote'
      ? 'Remote'
      : [job.location?.city, job.location?.country].filter(Boolean).join(', ') || 'Remote Eligible';
  return `${emp} · ${arr} · ${loc}`;
}

// ── Markdown Parser & Formatter (Requirement 6) ───────────────
function parseInlineMarkdown(text: string): React.ReactNode {
  const parts: React.ReactNode[] = [];
  const regex = /(\*\*.*?\*\*|\*.*?\*|`.*?`)/g;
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
        <strong key={idx++} className="font-semibold text-foreground">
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
    }
    lastIndex = regex.lastIndex;
  }
  if (lastIndex < text.length) {
    parts.push(text.substring(lastIndex));
  }
  return parts.length > 0 ? parts : text;
}

function renderFormattedMarkdown(rawText: string) {
  if (!rawText) return null;
  const cleanText = rawText.replace(/<br\s*\/?>/gi, '\n').replace(/\r\n/g, '\n');
  const blocks = cleanText.split(/\n\s*\n+/);

  return (
    <div className="space-y-4 text-sm leading-relaxed text-foreground/85">
      {blocks.map((block, bIdx) => {
        const trimmed = block.trim();
        if (!trimmed) return null;

        if (trimmed.startsWith('#### ')) {
          return (
            <h5 key={bIdx} className="text-sm font-bold text-foreground mt-4 mb-1">
              {parseInlineMarkdown(trimmed.slice(5))}
            </h5>
          );
        }
        if (trimmed.startsWith('### ')) {
          return (
            <h4 key={bIdx} className="text-base font-bold text-foreground mt-5 mb-1.5">
              {parseInlineMarkdown(trimmed.slice(4))}
            </h4>
          );
        }
        if (trimmed.startsWith('## ')) {
          return (
            <h3 key={bIdx} className="text-lg font-bold text-foreground mt-6 mb-2">
              {parseInlineMarkdown(trimmed.slice(3))}
            </h3>
          );
        }
        if (trimmed.startsWith('# ')) {
          return (
            <h2 key={bIdx} className="text-xl font-bold text-foreground mt-6 mb-2">
              {parseInlineMarkdown(trimmed.slice(2))}
            </h2>
          );
        }

        const lines = trimmed.split('\n').map((l) => l.trim()).filter(Boolean);
        const isBulletList = lines.length > 0 && lines.every((l) => /^[-*•]\s+/.test(l));
        const isNumberedList = lines.length > 0 && lines.every((l) => /^\d+\.\s+/.test(l));

        if (isBulletList) {
          return (
            <ul key={bIdx} className="space-y-1.5 my-2.5 pl-2">
              {lines.map((line, lIdx) => (
                <li key={lIdx} className="flex items-start gap-2.5 text-foreground/85">
                  <span className="w-1.5 h-1.5 rounded-full bg-navy-500 mt-2 shrink-0" />
                  <span className="flex-1">{parseInlineMarkdown(line.replace(/^[-*•]\s+/, ''))}</span>
                </li>
              ))}
            </ul>
          );
        }

        if (isNumberedList) {
          return (
            <ol key={bIdx} className="space-y-1.5 my-2.5 pl-2 list-decimal list-inside text-foreground/85">
              {lines.map((line, lIdx) => (
                <li key={lIdx} className="pl-1">
                  {parseInlineMarkdown(line.replace(/^\d+\.\s+/, ''))}
                </li>
              ))}
            </ol>
          );
        }

        return (
          <p key={bIdx} className="leading-relaxed">
            {lines.map((line, lIdx) => (
              <React.Fragment key={lIdx}>
                {lIdx > 0 && <br />}
                {parseInlineMarkdown(line)}
              </React.Fragment>
            ))}
          </p>
        );
      })}
    </div>
  );
}

function relativeTime(dateStr?: string | null): { relative: string; formatted: string } | null {
  if (!dateStr) return null;
  try {
    const d = new Date(dateStr);
    if (isNaN(d.getTime())) return null;
    const diffHours = (Date.now() - d.getTime()) / 3_600_000;
    let relative = 'Just now';
    if (diffHours >= 48) relative = `${Math.floor(diffHours / 24)} days ago`;
    else if (diffHours >= 24) relative = '1 day ago';
    else if (diffHours >= 2) relative = `${Math.floor(diffHours)} hours ago`;
    else if (diffHours >= 1) relative = '1 hour ago';
    const formatted = d.toLocaleDateString('en-US', { month: 'short', day: 'numeric', year: 'numeric' });
    return { relative, formatted };
  } catch {
    return null;
  }
}

interface JobDetailPanelProps {
  job: JobPosting | null;
  isLoading: boolean;
  hasResume?: boolean;
  onSelectJob?: (id: string) => void;
}

export function JobDetailPanel({ job, isLoading, hasResume = false, onSelectJob }: JobDetailPanelProps) {
  const { isJobSaved, toggleSaveJob, currency, isJobReported, reportJobDead, profile } = usePreferences();
  const { setActiveJob, openChatWithPrompt } = useChat();
  const [isCopied, setIsCopied] = useState(false);
  const [isReportingOpen, setIsReportingOpen] = useState(false);
  const [reportReason, setReportReason] = useState('expired');
  const [similarJobs, setSimilarJobs] = useState<JobPosting[]>([]);
  const carouselRef = useRef<HTMLDivElement>(null);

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
      behavior: 'smooth',
    });
  };

  if (isLoading) {
    return (
      <div className="flex flex-col items-center justify-center h-full gap-3 text-muted-foreground">
        <Loader2 className="w-8 h-8 animate-spin text-navy-600" />
        <span className="text-sm font-medium">Loading role details…</span>
      </div>
    );
  }

  if (!job) {
    return (
      <div className="flex flex-col items-center justify-center h-full gap-4 text-muted-foreground px-8 text-center">
        <div className="w-16 h-16 rounded-2xl bg-secondary/60 border border-border flex items-center justify-center">
          <FileSearch className="w-7 h-7 text-muted-foreground" />
        </div>
        <div>
          <p className="text-sm font-semibold text-foreground">Select a role to view details</p>
          <p className="text-xs text-muted-foreground mt-1">Choose any position from the list on the left</p>
        </div>
      </div>
    );
  }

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

  const handleShare = () => {
    if (typeof window !== 'undefined') {
      navigator.clipboard.writeText(window.location.href);
      setIsCopied(true);
      toast.success('Link copied to clipboard');
      setTimeout(() => setIsCopied(false), 2000);
    }
  };

  const handleReportDead = async () => {
    if (reportJobDead) await reportJobDead(job.id, 'broken_link');
    setIsReportingOpen(false);
    toast.error('Dead link reported');
  };

  const degrees = formatDegreeRequirements(job.degreeRequirements || job.acceptedDegrees);

  // ATS keywords grouped by category
  const atsCategorized = extractAtsKeywordsByCategory(job);

  // Role Snapshot values
  const snapshotTopSkills = getSnapshotTopSkills(job);
  const snapshotExperience = getSnapshotExperience(job);
  const snapshotCoreFocus = getSnapshotCoreFocus(job);
  const snapshotWorkSetup = getSnapshotWorkSetup(job);

  // Description resolver logic (Requirement 6)
  const isHtmlShort = !job.descriptionHtml || job.descriptionHtml.trim().length < 300;
  const hasLongerMarkdown = (job.descriptionMarkdown?.trim().length || 0) > (job.descriptionHtml?.trim().length || 0);
  const shouldUseMarkdown = isHtmlShort && hasLongerMarkdown;

  return (
    <motion.div
      key={job.id}
      initial={{ opacity: 0 }}
      animate={{ opacity: 1 }}
      transition={{ duration: 0.15 }}
      className="flex flex-col h-full min-h-0 overflow-hidden"
    >
      <div
        data-lenis-prevent
        className="flex-1 min-h-0 overflow-y-auto panel-scroll-container"
      >
        {/* ── Header: Company + Title + Actions ── */}
        <div className="px-6 pt-6 pb-5 border-b border-border bg-background">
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
                <p className="text-sm font-semibold text-foreground truncate">{canonicalName}</p>
                {job.company.domain && (
                  <a
                    href={`https://${job.company.domain}`}
                    target="_blank"
                    rel="noreferrer"
                    className="text-xs text-navy-600 dark:text-navy-400 hover:underline flex items-center gap-1 mt-0.5"
                  >
                    <Globe className="w-3 h-3" />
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
              >
                {isCopied ? <Check className="w-4 h-4 text-emerald-600" /> : <Share2 className="w-4 h-4" />}
              </button>
              <button
                type="button"
                onClick={handleToggleSave}
                className={`p-2 rounded-lg transition-colors ${
                  saved ? 'text-navy-600 bg-navy-500/10' : 'text-muted-foreground hover:text-foreground hover:bg-secondary/70'
                }`}
                title={saved ? 'Remove bookmark' : 'Save role'}
              >
                <Bookmark className={`w-4 h-4 ${saved ? 'fill-navy-600' : ''}`} />
              </button>
            </div>
          </div>

          {/* Row 2: Job Title */}
          <h1 className="text-2xl font-bold text-foreground leading-tight mb-4">{job.title}</h1>

          {/* Row 3: Tags */}
          <div className="flex flex-wrap gap-2 mb-4">
            <span className="inline-flex items-center gap-1.5 px-3 py-1 rounded-full bg-secondary text-foreground text-xs font-semibold">
              <MapPin className="w-3 h-3 text-muted-foreground" />
              {job.workSetup === 'remote'
                ? '100% Remote'
                : [job.location?.city, job.location?.country].filter(Boolean).join(', ') || 'Location N/A'}
            </span>
            <span className="px-3 py-1 rounded-full bg-secondary text-foreground text-xs font-semibold">
              {formatWorkArrangement(job.workSetup)}
            </span>
            <span className="px-3 py-1 rounded-full bg-secondary text-foreground text-xs font-semibold">
              {formatEmploymentType(job.jobType)}
            </span>
            <span className="px-3 py-1 rounded-full bg-secondary text-foreground text-xs font-semibold">
              {formatExperienceRange(job)}
            </span>
            {(job.studentEligible || job.studentFriendly) && (
              <span className="px-3 py-1 rounded-full bg-indigo-500/15 text-indigo-700 dark:text-indigo-300 border border-indigo-500/30 text-xs font-semibold">
                {job.studentEligible ? 'Student Eligible' : 'Early Career'}
              </span>
            )}
          </div>

          {/* Row 4: Match Score */}
          {job.matchScore && (
            <div className="mb-4 p-3 rounded-xl bg-navy-500/10 border border-navy-500/25">
              <div className="flex items-center gap-2 mb-1">
                <Sparkles className="w-4 h-4 text-navy-600 dark:text-navy-400" />
                <span className="text-xs font-semibold text-navy-700 dark:text-navy-300">
                  {job.matchScore}% Profile Match
                </span>
              </div>
              {job.matchReasons && job.matchReasons.length > 0 && (
                <ul className="space-y-0.5">
                  {job.matchReasons.map((reason, i) => (
                    <li key={i} className="flex items-center gap-2 text-xs text-foreground/80">
                      <span className="w-1.5 h-1.5 rounded-full bg-navy-600 shrink-0" />
                      {reason}
                    </li>
                  ))}
                </ul>
              )}
            </div>
          )}

          {/* Row 5: Apply + Save buttons */}
          <div className="flex flex-wrap items-center gap-2">
            <a
              href={job.applyUrl}
              target="_blank"
              rel="noreferrer"
              onClick={() =>
                setPendingApplication({
                  jobId: job.id,
                  jobTitle: job.title,
                  companyName: job.company.name,
                  companyLogoUrl: job.company.logoUrl,
                  applyUrl: job.applyUrl,
                })
              }
            >
              <Button size="sm" className="bg-navy-600 hover:bg-navy-700 text-white font-semibold gap-1.5 h-9 px-4">
                <span>Apply Now</span>
                <ExternalLink className="w-3.5 h-3.5" />
              </Button>
            </a>
            <Button
              size="sm"
              variant="outline"
              onClick={handleToggleSave}
              className={`font-semibold gap-1.5 h-9 px-4 ${
                saved ? 'border-navy-500/40 text-navy-600 bg-navy-500/10' : ''
              }`}
            >
              <Bookmark className={`w-3.5 h-3.5 ${saved ? 'fill-current text-navy-600' : ''}`} />
              <span>{saved ? 'Saved' : 'Save Role'}</span>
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
          </div>

          {/* Resume prompt — only shown if user has not uploaded a resume */}
          {!hasResume && (
            <div className="flex items-center justify-between gap-3 mt-3 px-4 py-2.5 rounded-xl bg-secondary/50 border border-border/60">
              <span className="text-xs text-muted-foreground">Boost your application — upload your resume to match your skills</span>
              <a
                href="/profile"
                className="shrink-0 inline-flex items-center gap-1.5 px-2.5 py-1.5 rounded-lg bg-sky-500/10 hover:bg-sky-500/20 border border-sky-500/30 text-sky-700 dark:text-sky-300 text-xs font-semibold transition-colors"
              >
                <Upload className="w-3 h-3" />
                <span>Resume</span>
              </a>
            </div>
          )}
        </div>

        {/* ── Body ── */}
        <div className="px-6 py-5 space-y-6">
          {/* Job Details grid */}
          <div>
            <h4 className="text-xs font-semibold uppercase tracking-wider text-muted-foreground mb-3">Job Details</h4>
            <div className="grid grid-cols-2 gap-x-6 gap-y-3">
              {salary && (
                <div>
                  <p className="text-[11px] font-semibold uppercase tracking-wider text-muted-foreground mb-0.5 flex items-center gap-1">
                    <DollarSign className="w-3 h-3" /> Salary
                  </p>
                  <p className="text-sm font-semibold text-emerald-600 dark:text-emerald-400">{salary}</p>
                </div>
              )}
              {postedInfo && (
                <div>
                  <p className="text-[11px] font-semibold uppercase tracking-wider text-muted-foreground mb-0.5 flex items-center gap-1">
                    <Clock className="w-3 h-3" /> Date Posted
                  </p>
                  <p className="text-sm font-medium text-foreground">{postedInfo.relative}</p>
                  <p className="text-xs text-muted-foreground font-mono">{postedInfo.formatted}</p>
                </div>
              )}
              <div>
                <p className="text-[11px] font-semibold uppercase tracking-wider text-muted-foreground mb-0.5 flex items-center gap-1">
                  <MapPin className="w-3 h-3" /> Work Type
                </p>
                <p className="text-sm font-medium text-foreground">{formatWorkArrangement(job.workSetup)}</p>
              </div>
              <div>
                <p className="text-[11px] font-semibold uppercase tracking-wider text-muted-foreground mb-0.5 flex items-center gap-1">
                  <Briefcase className="w-3 h-3" /> Employment
                </p>
                <p className="text-sm font-medium text-foreground">{formatEmploymentType(job.jobType)}</p>
              </div>
              <div>
                <p className="text-[11px] font-semibold uppercase tracking-wider text-muted-foreground mb-0.5">Experience</p>
                <p className="text-sm font-medium text-foreground">{formatExperienceRange(job)}</p>
              </div>
              <div>
                <p className="text-[11px] font-semibold uppercase tracking-wider text-muted-foreground mb-0.5">Source</p>
                <p className="text-sm font-medium text-foreground capitalize">{job.sources[0]?.platform || 'Direct ATS'}</p>
              </div>
            </div>
          </div>

          {/* Key Skills */}
          {job.skills.length > 0 && (
            <div>
              <h4 className="text-xs font-semibold uppercase tracking-wider text-muted-foreground mb-2">
                Key Skills
              </h4>
              <div className="flex flex-wrap gap-1.5">
                {job.skills.map((skill) => {
                  const isMatched = matchedSkillsSet.has(skill.toLowerCase());
                  return (
                    <span
                      key={skill}
                      className={`inline-flex items-center gap-1 px-2.5 py-1 rounded-full text-xs font-medium border ${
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

          {/* ── ATS-Friendly Keywords Section (Requirement 7) ── */}
          {atsCategorized.length > 0 && (
            <div className="space-y-3 p-4 rounded-xl bg-gradient-to-br from-indigo-500/5 via-sky-500/5 to-cyan-500/5 border border-indigo-500/20">
              <div className="flex items-center justify-between">
                <div className="flex items-center gap-2">
                  <Target className="w-4 h-4 text-indigo-600 dark:text-cyan-400" />
                  <h4 className="text-xs font-bold uppercase tracking-wider text-indigo-950 dark:text-cyan-300">
                    ATS-Friendly Keywords
                  </h4>
                </div>
                <span className="text-[11px] font-medium text-muted-foreground flex items-center gap-1">
                  <Sparkles className="w-3 h-3 text-cyan-600 dark:text-cyan-400" />
                  Scanner Matches
                </span>
              </div>

              <div className="space-y-2.5">
                {atsCategorized.map((group) => (
                  <div key={group.category} className="space-y-1">
                    <p className="text-[10px] font-semibold uppercase tracking-wider text-muted-foreground">
                      {group.category}
                    </p>
                    <div className="flex flex-wrap gap-1.5">
                      {group.keywords.map((kw) => (
                        <span
                          key={kw}
                          className="inline-flex items-center gap-1.5 px-2.5 py-1 rounded-lg text-xs font-medium bg-indigo-500/10 text-indigo-700 dark:text-cyan-300 border border-indigo-500/20 dark:border-cyan-500/30 hover:bg-indigo-500/15 transition-colors"
                        >
                          <Target className="w-3 h-3 text-indigo-600 dark:text-cyan-400 shrink-0" />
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
            <div className="p-3.5 rounded-xl bg-navy-500/10 border border-navy-500/25">
              <div className="flex items-center gap-2 mb-2">
                <GraduationCap className="w-4 h-4 text-navy-600" />
                <h4 className="text-xs font-bold uppercase tracking-wider text-navy-800 dark:text-navy-300">Degree Requirements</h4>
              </div>
              <div className="flex flex-wrap gap-2">
                {degrees.map((deg, i) => (
                  <Badge key={i} variant="outline" className="text-xs rounded-lg bg-card/80 border-border/70">
                    {deg}
                  </Badge>
                ))}
              </div>
            </div>
          )}

          {/* Benefits */}
          {job.benefits && job.benefits.length > 0 && (
            <div>
              <h4 className="text-xs font-semibold uppercase tracking-wider text-muted-foreground mb-2">Benefits</h4>
              <div className="grid grid-cols-2 gap-1.5">
                {job.benefits.map((b, i) => (
                  <div key={i} className="flex items-center gap-2 p-2 rounded-lg bg-card border border-border/60 text-xs text-foreground/90">
                    <CheckCircle2 className="w-3.5 h-3.5 text-emerald-600 shrink-0" />
                    <span>{b}</span>
                  </div>
                ))}
              </div>
            </div>
          )}

          {/* ── Full Job Description Section (Requirement 6) ── */}
          <div className="border-t border-border/60 pt-5">
            <h4 className="text-xs font-semibold uppercase tracking-wider text-muted-foreground mb-3">Job Description</h4>

            {/* Role Snapshot / 3-4 Point Summary Card (Requirement 6) */}
            <div className="rounded-2xl border border-indigo-500/25 bg-gradient-to-br from-indigo-500/10 via-background to-cyan-500/10 p-4 sm:p-5 mb-5 shadow-xs">
              <div className="flex items-center justify-between gap-2 mb-3.5 pb-2.5 border-b border-indigo-500/15">
                <div className="flex items-center gap-2">
                  <Sparkles className="w-4 h-4 text-indigo-600 dark:text-cyan-400" />
                  <h3 className="text-xs font-bold uppercase tracking-wider text-indigo-950 dark:text-cyan-300">
                    Role Snapshot
                  </h3>
                </div>
                <span className="text-[11px] font-medium text-muted-foreground">High-Signal Summary</span>
              </div>

              <div className="grid grid-cols-1 sm:grid-cols-2 gap-3.5 text-xs">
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

            {/* Un-truncated Description Resolver */}
            {shouldUseMarkdown ? (
              renderFormattedMarkdown(job.descriptionMarkdown)
            ) : job.descriptionHtml ? (
              <div
                className="prose dark:prose-invert max-w-none text-sm text-foreground/90 leading-relaxed"
                dangerouslySetInnerHTML={{ __html: job.descriptionHtml }}
              />
            ) : (
              renderFormattedMarkdown(job.descriptionMarkdown || '')
            )}
          </div>

          {/* ── About Company Section (Requirement 9) ── */}
          <div className="border-t border-border/60 pt-5">
            <h4 className="text-xs font-semibold uppercase tracking-wider text-muted-foreground mb-3">About Company</h4>
            <div className="p-4 rounded-xl bg-card border border-border/70 space-y-3">
              <div className="flex items-center gap-3">
                <CompanyLogo
                  name={job.company.name}
                  domain={job.company.domain}
                  logoUrl={job.company.logoUrl}
                  size="md"
                />
                <div>
                  <p className="text-sm font-semibold text-foreground">{canonicalName}</p>
                  {job.company.domain && (
                    <a
                      href={`https://${job.company.domain}`}
                      target="_blank"
                      rel="noreferrer"
                      className="text-xs text-navy-600 dark:text-navy-400 hover:underline flex items-center gap-1 mt-0.5"
                    >
                      <Globe className="w-3 h-3" />
                      {job.company.domain}
                    </a>
                  )}
                </div>
              </div>
              <p className="text-xs sm:text-sm text-foreground/85 leading-relaxed">
                {getCompanyProfile(canonicalName, job.company.name, job.company.domain)}
              </p>
              {job.sources.length > 0 && (
                <div className="flex flex-wrap gap-2 pt-2 border-t border-border/40">
                  {job.sources.map((s, i) => (
                    <a
                      key={i}
                      href={s.url}
                      target="_blank"
                      rel="noreferrer"
                      className="inline-flex items-center gap-1.5 px-3 py-1.5 rounded-lg text-xs font-mono bg-background border border-border hover:border-navy-500/40 text-muted-foreground hover:text-foreground transition-all"
                    >
                      <Globe className="w-3 h-3 text-navy-600 dark:text-navy-400" />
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
                <h4 className="text-xs font-semibold uppercase tracking-wider text-muted-foreground">Similar Roles</h4>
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
                      : [sj.location?.city, sj.location?.country].filter(Boolean).join(', ') || 'Remote Eligible';

                  return (
                    <button
                      key={sj.id}
                      type="button"
                      onClick={() => (onSelectJob ? onSelectJob(sj.id) : undefined)}
                      className="w-56 h-56 shrink-0 snap-start flex flex-col justify-between p-4 rounded-2xl border border-border bg-card/70 hover:border-navy-500/50 hover:shadow-md transition-all text-left group cursor-pointer"
                    >
                      {/* Top: Company logo (sm) + Company name + Work setup tag */}
                      <div>
                        <div className="flex items-center justify-between gap-2 mb-2">
                          <div className="flex items-center gap-2 min-w-0">
                            <CompanyLogo
                              name={sj.company.name}
                              domain={sj.company.domain}
                              logoUrl={sj.company.logoUrl}
                              size="sm"
                            />
                            <span className="text-xs font-medium text-foreground truncate max-w-[95px]">
                              {sj.company.name}
                            </span>
                          </div>
                          <span className="px-2 py-0.5 rounded-full bg-secondary text-[10px] font-medium text-muted-foreground capitalize shrink-0">
                            {sj.workSetup}
                          </span>
                        </div>
                      </div>

                      {/* Middle: Job Title (line-clamp-3) */}
                      <div className="my-auto py-1">
                        <p className="text-sm font-semibold line-clamp-3 group-hover:text-navy-600 dark:group-hover:text-navy-400 transition-colors leading-snug">
                          {sj.title}
                        </p>
                      </div>

                      {/* Bottom: Location + View Role -> */}
                      <div className="pt-2 border-t border-border/50 flex items-center justify-between gap-1 text-xs text-muted-foreground">
                        <span className="truncate flex items-center gap-1 max-w-[130px]">
                          <MapPin className="w-3 h-3 shrink-0" />
                          <span className="truncate">{sjLocation}</span>
                        </span>
                        <span className="shrink-0 text-navy-600 dark:text-navy-400 font-medium group-hover:translate-x-0.5 transition-transform flex items-center text-[11px]">
                          View Role &rarr;
                        </span>
                      </div>
                    </button>
                  );
                })}
              </div>
            </div>
          )}

          {/* ── Report a Problem ── */}
          <div className="border-t border-border/60 pt-4 pb-6">
            {reported ? (
              <div className="p-3 rounded-lg bg-amber-500/10 border border-amber-500/25 text-amber-800 dark:text-amber-300 text-xs flex items-center gap-2 font-medium">
                <AlertTriangle className="w-4 h-4 text-amber-600 shrink-0" />
                <span>You reported this listing for de-indexing.</span>
              </div>
            ) : isReportingOpen ? (
              <div className="p-3.5 rounded-xl bg-card border border-destructive/30 space-y-3">
                <div className="flex items-center justify-between">
                  <span className="text-xs font-bold text-destructive flex items-center gap-1.5">
                    <Flag className="w-3.5 h-3.5" /> Report Inactive / Dead Listing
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
                <Button variant="destructive" size="sm" onClick={handleReportDead} className="w-full text-xs font-semibold">
                  Confirm Report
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
                Report Dead Link or Expired Job
              </Button>
            )}
          </div>
        </div>
      </div>
    </motion.div>
  );
}
