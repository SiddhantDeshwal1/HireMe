'use client';

import { Suspense, useState, useEffect, useMemo } from 'react';
import Link from 'next/link';
import { useRouter, useSearchParams } from 'next/navigation';
import {
  BrainCircuit,
  ArrowLeft,
  Briefcase,
  FileText,
  Clock,
  ShieldCheck,
  Code2,
  Check,
  ChevronDown,
  ChevronUp,
  Search,
  Mic,
  MessageSquare,
  Bot,
  Zap,
  Sliders,
  Scale,
  Globe,
  Volume2,
  Lock,
  AlertCircle,
  ExternalLink,
} from 'lucide-react';
import { toast } from 'sonner';
import { Button, buttonVariants } from '@/components/ui/button';
import { Input } from '@/components/ui/input';
import { Checkbox } from '@/components/ui/checkbox';
import { cn } from '@/lib/utils';
import {
  fetchInterviewSources,
  fetchInterviewStatusRaw,
  isRecord,
  normalizeInterviewSession,
} from '@/lib/interviewApi';
import {
  createInterview,
  extractValidatedLeetCodeStudyLinks,
  listInterviews,
  INTERVIEW_TYPES,
  INTERVIEW_DIFFICULTIES,
  INTERVIEWER_TONES,
  PROGRAMMING_LANGUAGES,
  type ConsentSettings,
  type DiscoveredLeetCodeStudyLink,
  type InterviewSession,
  type InterviewType,
  type InterviewDuration,
  type InterviewDifficulty,
  type InterviewInputMode,
  type ProgrammingLanguage,
  type InterviewerTone,
  type SpeechPlaybackSpeed,
} from '@/lib/interviews';
import type {
  AudioRetentionPolicy,
  TranscriptRetentionPolicy,
} from '@/types/interview';
import { fetchResumeLibrary, listResumeVersions } from '@/lib/resumes';
import { fetchJobs, fetchJobById, fetchJobApplications } from '@/lib/api';
import { usePreferences } from '@/context/PreferencesContext';
import type { JobApplication, JobFilters, JobPosting } from '@/types/job';

const DEFAULT_JOB_FILTERS: JobFilters = {
  searchQuery: '',
  datePosted: 'all',
  workSetups: [],
  jobTypes: [],
  experienceLevels: [],
  minSalary: 0,
  sortBy: 'relevant',
  page: 1,
  limit: 12,
};

function formatJobLocation(location?: JobPosting['location']): string {
  if (!location) return '';
  return (
    [location.city, location.state, location.country].filter(Boolean).join(', ') ||
    (location.isRemoteEligible ? 'Remote' : 'Location unspecified')
  );
}

interface InterviewResumeOption {
  id: string;
  label: string;
  subtitle: string;
  reviewedText: string;
}

function InterviewSetupContent() {
  const router = useRouter();
  const searchParams = useSearchParams();
  const urlJobId = searchParams.get('jobId');
  const urlApplicationId = searchParams.get('applicationId');
  const { profile, currentUser } = usePreferences();
  const preferences = profile.preferences;

  // Wizard state
  const [selectedJob, setSelectedJob] = useState<{ id: string; title: string; company: string } | null>(null);
  const [jobSearchQuery, setJobSearchQuery] = useState('');
  const [availableJobs, setAvailableJobs] = useState<JobPosting[]>([]);
  const [loadingJobs, setLoadingJobs] = useState(true);
  const [customJobMode, setCustomJobMode] = useState(false);
  const [customRoleTitle, setCustomRoleTitle] = useState('');
  const [customCompanyName, setCustomCompanyName] = useState('');

  // Resume options state (tailored versions + uploaded library resumes)
  const [resumeOptions, setResumeOptions] = useState<InterviewResumeOption[]>([]);
  const [selectedResumeId, setSelectedResumeId] = useState<string>('none');
  const [preferredResumeId, setPreferredResumeId] = useState<string | null>(null);
  const [loadingResumes, setLoadingResumes] = useState(true);
  const [showResumePreview, setShowResumePreview] = useState(false);

  // Configuration options
  const [interviewType, setInterviewType] = useState<InterviewType>('full_mock');
  const [duration, setDuration] = useState<InterviewDuration>(45);
  const [difficulty, setDifficulty] = useState<InterviewDifficulty>('realistic');
  const [inputMode, setInputMode] = useState<InterviewInputMode>('text');
  const [programmingLanguage, setProgrammingLanguage] = useState<ProgrammingLanguage>('python');
  const [interviewerTone, setInterviewerTone] = useState<InterviewerTone>('neutral');

  // Language & Accessibility controls
  const [language, setLanguage] = useState<string>('en');
  const [captionsEnabled, setCaptionsEnabled] = useState<boolean>(true);
  const [playbackSpeed, setPlaybackSpeed] = useState<SpeechPlaybackSpeed>(1.0);
  const [extendedWaitTime, setExtendedWaitTime] = useState<boolean>(false);
  const [reducedMotion, setReducedMotion] = useState<boolean>(false);

  // Privacy & consent (audio recording opt-in defaults OFF)
  const [micConsent, setMicConsent] = useState<boolean>(false);
  const [recordingConsent, setRecordingConsent] = useState<boolean>(false);
  const [audioRetentionPolicy, setAudioRetentionPolicy] = useState<AudioRetentionPolicy>('none');
  const [transcriptRetentionPolicy, setTranscriptRetentionPolicy] =
    useState<TranscriptRetentionPolicy>('session');
  const [agreedTerms, setAgreedTerms] = useState(false);
  const [acknowledgedSimulation, setAcknowledgedSimulation] = useState(false);
  const [submitting, setSubmitting] = useState(false);
  const [pastSessions, setPastSessions] = useState<InterviewSession[]>([]);
  const [discoveredLeetCodeLinks, setDiscoveredLeetCodeLinks] = useState<
    DiscoveredLeetCodeStudyLink[]
  >([]);

  const handleSelectInputMode = (nextMode: InterviewInputMode) => {
    setInputMode(nextMode);
    setMicConsent(nextMode === 'voice' || nextMode === 'mixed');
  };

  // Load initial jobs
  useEffect(() => {
    let alive = true;
    fetchJobs(DEFAULT_JOB_FILTERS, preferences)
      .then((res) => {
        if (alive) {
          setAvailableJobs(res.data);
          setLoadingJobs(false);
        }
      })
      .catch(() => {
        if (alive) setLoadingJobs(false);
      });
    return () => {
      alive = false;
    };
  }, [preferences]);

  // Load past sessions once so matching company/role LeetCode discoveries can be surfaced
  useEffect(() => {
    let alive = true;
    void listInterviews().then((items) => {
      if (alive) {
        setPastSessions(items);
      }
    });
    return () => {
      alive = false;
    };
  }, []);

  // Handle URL jobId and/or applicationId if provided
  useEffect(() => {
    if (!urlJobId && !urlApplicationId) return;
    let alive = true;

    async function loadTargetContext() {
      if (urlApplicationId && currentUser?.username) {
        try {
          const apps = await fetchJobApplications(currentUser.username);
          const matchedApp = apps.find((a) => a.id === urlApplicationId) as
            | (JobApplication & { resume_version_id?: string })
            | undefined;
          if (alive && matchedApp) {
            setSelectedJob({
              id: matchedApp.job_id,
              title: matchedApp.job_title,
              company: matchedApp.company_name,
            });
            if (matchedApp.resume_version_id && matchedApp.resume_version_id !== 'default') {
              setPreferredResumeId(matchedApp.resume_version_id);
            }
            return;
          }
        } catch {
          // Fall back to jobId lookup below
        }
      }

      if (!urlJobId) return;
      try {
        const job = await fetchJobById(urlJobId, preferences);
        if (alive && job) {
          setSelectedJob({
            id: job.id,
            title: job.title,
            company: job.company.name,
          });
        }
      } catch {
        if (alive) {
          setSelectedJob({
            id: urlJobId,
            title: 'Target Engineering Role',
            company: 'Target Company',
          });
        }
      }
    }

    void loadTargetContext();
    return () => {
      alive = false;
    };
  }, [urlJobId, urlApplicationId, currentUser?.username, preferences]);

  // Load tailored resume versions and uploaded library resumes whenever selected job changes
  useEffect(() => {
    let alive = true;
    Promise.all([
      listResumeVersions(selectedJob?.id).catch(() => []),
      selectedJob?.id ? listResumeVersions().catch(() => []) : Promise.resolve([]),
      fetchResumeLibrary().catch(() => []),
    ])
      .then(([jobVersions, allVersions, libraryResumes]) => {
        if (!alive) return;
        const versions = jobVersions.length > 0 ? jobVersions : allVersions;
        const combined: InterviewResumeOption[] = [
          ...versions.map((v) => ({
            id: v.id,
            label: v.jobTitle || 'Tailored Resume Version',
            subtitle: `Tailored (${v.template}) · Saved ${new Date(v.createdAt).toLocaleDateString()}`,
            reviewedText: v.reviewedText,
          })),
          ...libraryResumes.map((r) => ({
            id: r.id,
            label: r.fileName || 'Saved Resume',
            subtitle: `${r.isPrimary ? 'Primary resume' : 'Saved resume'} · ${r.extractedSkills.length} skills`,
            reviewedText: r.resumeText,
          })),
        ];
        setResumeOptions(combined);

        if (preferredResumeId && combined.some((item) => item.id === preferredResumeId)) {
          setSelectedResumeId(preferredResumeId);
        } else if (versions.length > 0) {
          setSelectedResumeId(versions[0].id);
        } else if (libraryResumes.length > 0) {
          const primary = libraryResumes.find((r) => r.isPrimary) ?? libraryResumes[0];
          setSelectedResumeId(primary.id);
        } else {
          setSelectedResumeId('none');
        }
        setLoadingResumes(false);
      })
      .catch(() => {
        if (alive) setLoadingResumes(false);
      });
    return () => {
      alive = false;
    };
  }, [selectedJob?.id, preferredResumeId]);

  const selectedResume = useMemo(() => {
    return resumeOptions.find((v) => v.id === selectedResumeId);
  }, [resumeOptions, selectedResumeId]);

  const filteredJobs = useMemo(() => {
    if (!jobSearchQuery.trim()) return availableJobs.slice(0, 6);
    const q = jobSearchQuery.toLowerCase();
    return availableJobs.filter(
      (j) => j.title.toLowerCase().includes(q) || j.company.name.toLowerCase().includes(q)
    );
  }, [availableJobs, jobSearchQuery]);

  const effectiveJob = useMemo(() => {
    if (customJobMode) {
      return {
        id: 'custom-role',
        title: customRoleTitle.trim() || 'Software Engineer',
        company: customCompanyName.trim() || 'Tech Company',
      };
    }
    return selectedJob;
  }, [customJobMode, customRoleTitle, customCompanyName, selectedJob]);

  const effectiveJobKey =
    effectiveJob && effectiveJob.company.trim()
      ? `${effectiveJob.id}:${effectiveJob.company.trim().toLowerCase()}`
      : '';

  // Discover company/role LeetCode self-study links from job metadata or prior matching session prep
  useEffect(() => {
    if (!effectiveJob || !effectiveJob.company.trim()) {
      return;
    }

    let alive = true;
    const jobObj = availableJobs.find((j) => j.id === effectiveJob.id);
    const jobMetadata = isRecord(jobObj) ? jobObj : undefined;
    const companyLower = effectiveJob.company.trim().toLowerCase();
    const matchedSession = pastSessions.find(
      (s) =>
        (effectiveJob.id !== 'custom-role' && s.jobId === effectiveJob.id) ||
        (companyLower !== 'tech company' &&
          s.companyName.trim().toLowerCase() === companyLower)
    );

    const timer = setTimeout(() => {
      if (!matchedSession) {
        if (alive) {
          setDiscoveredLeetCodeLinks(
            extractValidatedLeetCodeStudyLinks({
              metadataRecords: [jobMetadata],
            })
          );
        }
        return;
      }

      void Promise.allSettled([
        fetchInterviewStatusRaw(matchedSession.id),
        fetchInterviewSources(matchedSession.id),
      ]).then(([statusRes, sourcesRes]) => {
        if (!alive) return;
        const live =
          statusRes.status === 'fulfilled'
            ? normalizeInterviewSession(statusRes.value)
            : null;
        const sources = sourcesRes.status === 'fulfilled' ? sourcesRes.value : [];
        const links = extractValidatedLeetCodeStudyLinks({
          sources,
          companyQuestions: [
            ...(matchedSession.companyLeetCodeQuestions ?? []),
            ...(live?.companyLeetCodeQuestions ?? []),
            ...(live?.company_leetcode_questions ?? []),
          ],
          metadataRecords: [jobMetadata, live?.metadata, live?.plan?.metadata],
        });
        setDiscoveredLeetCodeLinks(links);
      });
    }, 250);

    return () => {
      alive = false;
      clearTimeout(timer);
    };
  }, [effectiveJob, availableJobs, pastSessions]);

  const visibleDiscoveredLeetCodeLinks = effectiveJobKey
    ? discoveredLeetCodeLinks
    : [];

  const missingRequirements = useMemo(() => {
    const missing: string[] = [];
    if (!effectiveJob || !effectiveJob.title.trim() || !effectiveJob.company.trim()) {
      missing.push('select or enter a target role in Step 1');
    }
    if (inputMode !== 'text' && !micConsent) {
      missing.push('enable microphone consent in Step 5');
    }
    if (!agreedTerms) {
      missing.push('accept Interview Practice Terms in Step 5');
    }
    if (!acknowledgedSimulation) {
      missing.push('acknowledge Simulation Disclaimer in Step 5');
    }
    return missing;
  }, [effectiveJob, inputMode, micConsent, agreedTerms, acknowledgedSimulation]);

  const canSubmit = missingRequirements.length === 0 && !submitting;

  async function handleStartInterview(e: React.FormEvent) {
    e.preventDefault();
    if (!effectiveJob) {
      toast.error('Please select or specify a target role.');
      return;
    }
    if (inputMode !== 'text' && !micConsent) {
      toast.error('Microphone consent is required for Voice and Mixed modes, or switch to Text Only.');
      return;
    }
    if (!agreedTerms || !acknowledgedSimulation) {
      toast.error('Please review and agree to the simulation terms and disclaimer.');
      return;
    }

    setSubmitting(true);
    const resolvedJobId =
      effectiveJob.id === 'custom-role' ? '' : effectiveJob.id;
    const resolvedConsent: ConsentSettings = {
      mic_consent: micConsent,
      recording_consent: recordingConsent,
      audio_retention_policy: recordingConsent ? audioRetentionPolicy : 'none',
      transcript_retention_policy: transcriptRetentionPolicy,
    };

    try {
      const session = await createInterview({
        jobId: resolvedJobId,
        jobTitle: effectiveJob.title,
        companyName: effectiveJob.company,
        resumeVersionId: selectedResumeId !== 'none' ? selectedResumeId : undefined,
        resumeText: selectedResume?.reviewedText,
        interviewType,
        duration,
        difficulty,
        inputMode,
        programmingLanguage,
        interviewerTone,
        agreedToTerms: agreedTerms,
        acknowledgedSimulation,
        consent: resolvedConsent,
        accessibility: {
          language,
          captions_enabled: captionsEnabled,
          playback_speed: playbackSpeed,
          extended_timers: extendedWaitTime,
          timer_multiplier: extendedWaitTime ? 1.5 : 1.0,
          reduce_motion: reducedMotion,
        },
      });

      toast.success('Interview session created! Launching workspace...');
      router.push(`/interviews/${session.id}`);
    } catch {
      toast.error('Could not start the interview. Please try again.');
      setSubmitting(false);
    }
  }

  return (
    <div className="min-h-screen bg-background text-foreground pb-24">
      {/* Top Header */}
      <div className="border-b border-border bg-card px-4 py-6 sm:px-6 lg:px-8">
        <div className="mx-auto max-w-4xl">
          <div className="flex items-center gap-3">
            <Link
              href="/interviews"
              className={cn(
                buttonVariants({ variant: 'ghost', size: 'sm' }),
                'gap-1.5 -ml-2 text-muted-foreground hover:text-foreground'
              )}
            >
              <ArrowLeft className="size-4" aria-hidden="true" />
              Back to Hub
            </Link>
          </div>
          <div className="mt-3">
            <div className="inline-flex items-center gap-2 rounded-full border border-primary/20 bg-primary/5 px-3 py-1 text-xs font-medium text-primary">
              <BrainCircuit className="size-3.5" aria-hidden="true" />
              <span>Practice Interview Setup</span>
            </div>
            <h1 className="mt-2 text-2xl font-bold tracking-tight text-foreground sm:text-3xl">
              Configure Your Mock Interview
            </h1>
            <p className="mt-1 text-sm text-muted-foreground">
              Customize role alignment, interview round type, evaluation rubrics, and interviewer persona.
            </p>
          </div>
        </div>
      </div>

      {/* Main Setup Form */}
      <div className="mx-auto max-w-4xl px-4 pt-8 sm:px-6 lg:px-8">
        <form onSubmit={handleStartInterview} className="space-y-8">
          {/* Step 1: Target Job Selection */}
          <section className="rounded-xl border border-border bg-card p-6 shadow-xs space-y-5">
            <div className="flex items-center justify-between border-b border-border pb-4">
              <div>
                <h2 className="text-base font-semibold text-foreground flex items-center gap-2">
                  <Briefcase className="size-4 text-primary" aria-hidden="true" />
                  1. Target Job & Company
                </h2>
                <p className="text-xs text-muted-foreground mt-0.5">
                  Select a live job from your search history or specify a target role manually.
                </p>
              </div>
              <Button
                type="button"
                variant="outline"
                size="sm"
                onClick={() => setCustomJobMode(!customJobMode)}
                className="text-xs"
              >
                {customJobMode ? 'Select from Saved Jobs' : 'Enter Custom Role'}
              </Button>
            </div>

            {customJobMode ? (
              <div className="grid grid-cols-1 gap-4 sm:grid-cols-2">
                <div>
                  <label htmlFor="custom-role" className="block text-xs font-medium text-foreground mb-1.5">
                    Role Title *
                  </label>
                  <Input
                    id="custom-role"
                    placeholder="e.g. Senior Backend Engineer"
                    value={customRoleTitle}
                    onChange={(e) => setCustomRoleTitle(e.target.value)}
                    required
                  />
                </div>
                <div>
                  <label htmlFor="custom-company" className="block text-xs font-medium text-foreground mb-1.5">
                    Target Company *
                  </label>
                  <Input
                    id="custom-company"
                    placeholder="e.g. Stripe, Datadog, or Seed Startup"
                    value={customCompanyName}
                    onChange={(e) => setCustomCompanyName(e.target.value)}
                    required
                  />
                </div>
              </div>
            ) : (
              <div className="space-y-3">
                {/* Search Bar */}
                <div className="relative">
                  <Search className="absolute left-3 top-1/2 size-4 -translate-y-1/2 text-muted-foreground" aria-hidden="true" />
                  <Input
                    aria-label="Search target jobs by role or company"
                    placeholder="Search by role or company..."
                    value={jobSearchQuery}
                    onChange={(e) => setJobSearchQuery(e.target.value)}
                    className="pl-9 text-xs"
                  />
                </div>

                {/* Job Cards Carousel/Grid */}
                <div className="grid grid-cols-1 gap-2.5 sm:grid-cols-2 max-h-64 overflow-y-auto pr-1">
                  {loadingJobs ? (
                    <div className="col-span-2 py-8 text-center text-xs text-muted-foreground">
                      Loading available jobs...
                    </div>
                  ) : filteredJobs.length === 0 ? (
                    <div className="col-span-2 py-6 text-center text-xs text-muted-foreground">
                      No jobs found. Try entering a custom role above.
                    </div>
                  ) : (
                    filteredJobs.map((job) => {
                      const isSelected = selectedJob?.id === job.id;
                      const formattedLocation = formatJobLocation(job.location);
                      return (
                        <button
                          key={job.id}
                          type="button"
                          onClick={() =>
                            setSelectedJob({
                              id: job.id,
                              title: job.title,
                              company: job.company.name,
                            })
                          }
                          className={`flex items-start justify-between rounded-lg border p-3 text-left transition-colors ${
                            isSelected
                              ? 'border-primary bg-primary/5 ring-1 ring-primary'
                              : 'border-border bg-card hover:border-primary/40'
                          }`}
                        >
                          <div className="space-y-1 pr-2">
                            <p className="text-xs font-semibold text-foreground line-clamp-1">
                              {job.title}
                            </p>
                            <p className="text-xs text-muted-foreground">{job.company.name}</p>
                            {formattedLocation && (
                              <span className="inline-block text-xs text-muted-foreground/80">
                                {formattedLocation}
                              </span>
                            )}
                          </div>
                          {isSelected && (
                            <span className="flex size-5 shrink-0 items-center justify-center rounded-full bg-primary text-primary-foreground">
                              <Check className="size-3" />
                            </span>
                          )}
                        </button>
                      );
                    })
                  )}
                </div>

                {selectedJob && (
                  <div className="rounded-md border border-primary/20 bg-primary/5 p-2.5 text-xs text-primary flex items-center justify-between">
                    <span>
                      Selected Target:{' '}
                      <strong>
                        {selectedJob.title} at {selectedJob.company}
                      </strong>
                    </span>
                    <button
                      type="button"
                      className="min-h-10 sm:min-h-0 px-2 text-xs underline underline-offset-2 cursor-pointer rounded-sm focus-visible:outline-hidden focus-visible:ring-2 focus-visible:ring-ring"
                      onClick={() => setSelectedJob(null)}
                    >
                      Change
                    </button>
                  </div>
                )}
              </div>
            )}
            {visibleDiscoveredLeetCodeLinks.length > 0 && (
              <div className="rounded-xl border border-primary/20 bg-primary/5 p-4 space-y-3">
                <div className="flex flex-wrap items-start justify-between gap-2">
                  <div>
                    <h3 className="flex items-center gap-1.5 text-xs font-bold text-foreground">
                      <Code2 className="size-4 text-primary" aria-hidden="true" />
                      Company-Asked LeetCode Self-Study Links
                    </h3>
                    <p className="text-xs text-muted-foreground mt-0.5">
                      DSA problems are provided as LeetCode-only self-study links to solve independently—not asked as live DSA quiz prompts during the round.
                    </p>
                  </div>
                  <span className="rounded-full bg-primary/10 px-2 py-0.5 text-xs font-semibold text-primary">
                    {visibleDiscoveredLeetCodeLinks.length} Verified
                  </span>
                </div>

                <div className="grid grid-cols-1 gap-2 sm:grid-cols-2">
                  {visibleDiscoveredLeetCodeLinks.map((item) => (
                    <a
                      key={item.slug}
                      href={item.url}
                      target="_blank"
                      rel="noopener noreferrer"
                      className="group flex items-center justify-between gap-2 rounded-lg border border-border bg-card px-3 py-2 text-xs transition-colors hover:border-primary/40"
                    >
                      <div className="min-w-0 space-y-1">
                        <div className="flex flex-wrap items-center gap-1.5">
                          {item.problemNumber !== undefined && (
                            <span className="rounded bg-primary/10 px-1.5 py-0.5 font-mono text-xs font-bold text-primary">
                              #{item.problemNumber}
                            </span>
                          )}
                          {item.difficulty && (
                            <span className="rounded bg-secondary px-1.5 py-0.5 text-xs font-semibold text-secondary-foreground">
                              {item.difficulty}
                            </span>
                          )}
                          <span className="rounded border border-border px-1.5 py-0.5 text-xs text-muted-foreground">
                            {item.sourceBasis}
                          </span>
                        </div>
                        <div className="truncate font-semibold text-foreground group-hover:text-primary transition-colors">
                          {item.title}
                        </div>
                      </div>
                      <ExternalLink
                        className="size-3.5 shrink-0 text-primary"
                        aria-hidden="true"
                      />
                    </a>
                  ))}
                </div>
              </div>
            )}
          </section>

          {/* Step 2: Resume Version Selector & Reviewed Text Preview */}
          <section className="rounded-xl border border-border bg-card p-6 shadow-xs space-y-4">
            <div className="flex items-center justify-between border-b border-border pb-4">
              <div>
                <h2 className="text-base font-semibold text-foreground flex items-center gap-2">
                  <FileText className="size-4 text-primary" aria-hidden="true" />
                  2. Resume &amp; Candidate Context
                </h2>
                <p className="text-xs text-muted-foreground mt-0.5">
                  The AI interviewer references your uploaded or tailored resume facts to challenge claims and personalize behavioral prompts.
                </p>
              </div>
              <span className="text-xs text-muted-foreground">
                Saved resumes &amp; tailored versions
              </span>
            </div>

            {loadingResumes ? (
              <p className="text-xs text-muted-foreground">Loading your resumes...</p>
            ) : resumeOptions.length === 0 ? (
              <div className="rounded-lg border border-dashed border-border p-4 text-xs text-muted-foreground flex items-center justify-between gap-3">
                <span>
                  No saved resumes found yet. Upload one in Resume Studio or proceed using your general profile.
                </span>
                <Link
                  href="/resumes"
                  className={cn(buttonVariants({ variant: 'outline', size: 'sm' }), 'text-xs shrink-0')}
                >
                  Upload Resume
                </Link>
              </div>
            ) : (
              <div className="space-y-3">
                <div className="flex flex-wrap gap-2">
                  {resumeOptions.map((option) => {
                    const isSelected = selectedResumeId === option.id;
                    return (
                      <button
                        key={option.id}
                        type="button"
                        onClick={() => setSelectedResumeId(option.id)}
                        className={`min-h-10 rounded-lg border px-3 py-2 text-xs font-medium transition-colors text-left ${
                          isSelected
                            ? 'border-primary bg-primary/10 text-primary ring-1 ring-primary'
                            : 'border-border bg-card text-foreground hover:border-primary/40'
                        }`}
                      >
                        <div className="font-semibold">{option.label}</div>
                        <div className="text-xs text-muted-foreground mt-0.5">
                          {option.subtitle}
                        </div>
                      </button>
                    );
                  })}
                  <button
                    type="button"
                    onClick={() => setSelectedResumeId('none')}
                    className={`min-h-10 rounded-lg border px-3 py-2 text-xs font-medium transition-colors ${
                      selectedResumeId === 'none'
                        ? 'border-primary bg-primary/10 text-primary ring-1 ring-primary'
                        : 'border-border bg-card text-foreground hover:border-primary/40'
                    }`}
                  >
                    Generic / No Resume
                  </button>
                </div>

                {/* Reviewed Text Preview Accordion */}
                {selectedResume && (
                  <div className="mt-3 rounded-lg border border-border bg-muted/30 p-3">
                    <button
                      type="button"
                      onClick={() => setShowResumePreview(!showResumePreview)}
                      className="flex w-full items-center justify-between text-xs font-medium text-foreground hover:text-primary"
                    >
                      <span className="flex items-center gap-1.5">
                        <FileText className="size-3.5" aria-hidden="true" />
                        Reviewed Resume Text Preview ({selectedResume.reviewedText.length} chars)
                      </span>
                      {showResumePreview ? (
                        <ChevronUp className="size-4" />
                      ) : (
                        <ChevronDown className="size-4" />
                      )}
                    </button>
                    {showResumePreview && (
                      <div className="mt-2.5 max-h-48 overflow-y-auto rounded-md border border-border bg-card p-3 font-mono text-xs text-muted-foreground whitespace-pre-wrap leading-relaxed">
                        {selectedResume.reviewedText}
                      </div>
                    )}
                  </div>
                )}
              </div>
            )}
          </section>

          {/* Step 3: Interview Type Selector */}
          <section className="rounded-xl border border-border bg-card p-6 shadow-xs space-y-4">
            <div className="border-b border-border pb-4">
              <h2 className="text-base font-semibold text-foreground flex items-center gap-2">
                <BrainCircuit className="size-4 text-primary" aria-hidden="true" />
                3. Interview Round Type
              </h2>
              <p className="text-xs text-muted-foreground mt-0.5">
                Choose the round archetype you want to simulate.
              </p>
            </div>

            <div className="rounded-lg border border-border/80 bg-muted/30 px-3 py-2 text-xs text-muted-foreground flex items-start gap-2">
              <Code2 className="size-3.5 text-primary shrink-0 mt-0.5" aria-hidden="true" />
              <span>
                <strong className="text-foreground">Independent DSA Self-Study:</strong> Discovered company-asked DSA problems are surfaced as canonical LeetCode problem links during prep and in your coaching report so you can solve them independently on your own schedule.
              </span>
            </div>

            <div className="grid grid-cols-1 gap-3 sm:grid-cols-2">
              {Object.entries(INTERVIEW_TYPES).map(([key, val]) => {
                const isSelected = interviewType === key;
                return (
                  <button
                    key={key}
                    type="button"
                    onClick={() => setInterviewType(key as InterviewType)}
                    className={`flex flex-col justify-between rounded-xl border p-4 text-left transition-colors ${
                      isSelected
                        ? 'border-primary bg-primary/5 ring-1 ring-primary shadow-xs'
                        : 'border-border bg-card hover:border-primary/40'
                    }`}
                  >
                    <div>
                      <div className="flex items-center justify-between">
                        <span className="text-xs font-bold text-foreground">{val.label}</span>
                        <span className="rounded-full bg-secondary px-2 py-0.5 text-xs font-medium text-secondary-foreground">
                          {val.badge}
                        </span>
                      </div>
                      <p className="mt-1.5 text-xs text-muted-foreground leading-relaxed">
                        {val.description}
                      </p>
                    </div>
                  </button>
                );
              })}
            </div>
          </section>

          {/* Step 4: Duration, Difficulty & Mode */}
          <section className="rounded-xl border border-border bg-card p-6 shadow-xs space-y-6">
            <div className="border-b border-border pb-4">
              <h2 className="text-base font-semibold text-foreground flex items-center gap-2">
                <Sliders className="size-4 text-primary" aria-hidden="true" />
                4. Session Calibrations
              </h2>
              <p className="text-xs text-muted-foreground mt-0.5">
                Duration, difficulty target, and input modalities.
              </p>
            </div>

            {/* Duration */}
            <div>
              <label className="block text-xs font-medium text-foreground mb-2 flex items-center gap-1.5">
                <Clock className="size-3.5 text-muted-foreground" aria-hidden="true" />
                Interview Duration
              </label>
              <div className="grid grid-cols-4 gap-2 sm:gap-3">
                {([15, 30, 45, 60] as InterviewDuration[]).map((dur) => (
                  <button
                    key={dur}
                    type="button"
                    onClick={() => setDuration(dur)}
                    className={`rounded-lg border py-2.5 text-xs font-semibold transition-colors ${
                      duration === dur
                        ? 'border-primary bg-primary text-primary-foreground shadow-xs'
                        : 'border-border bg-card text-foreground hover:bg-secondary'
                    }`}
                  >
                    {dur} Minutes
                  </button>
                ))}
              </div>
            </div>

            {/* Difficulty */}
            <div>
              <label className="block text-xs font-medium text-foreground mb-2 flex items-center gap-1.5">
                <Zap className="size-3.5 text-muted-foreground" aria-hidden="true" />
                Evaluation Difficulty
              </label>
              <div className="grid grid-cols-1 gap-2.5 sm:grid-cols-3">
                {Object.entries(INTERVIEW_DIFFICULTIES).map(([key, val]) => {
                  const isSelected = difficulty === key;
                  return (
                    <button
                      key={key}
                      type="button"
                      onClick={() => setDifficulty(key as InterviewDifficulty)}
                      className={`rounded-lg border p-3 text-left transition-colors ${
                        isSelected
                          ? 'border-primary bg-primary/10 text-primary ring-1 ring-primary'
                          : 'border-border bg-card text-foreground hover:border-primary/40'
                      }`}
                    >
                      <div className="font-semibold text-xs">{val.label}</div>
                      <div className="text-xs text-muted-foreground mt-1">
                        {val.description}
                      </div>
                    </button>
                  );
                })}
              </div>
            </div>

            {/* Input Mode */}
            <div className="space-y-3">
              <label className="block text-xs font-medium text-foreground flex items-center gap-1.5">
                <MessageSquare className="size-3.5 text-muted-foreground" aria-hidden="true" />
                Input Mode
              </label>
              <div className="grid grid-cols-1 gap-3 sm:grid-cols-3">
                <button
                  type="button"
                  onClick={() => handleSelectInputMode('text')}
                  className={`flex items-start justify-between rounded-lg border p-3.5 text-left transition-colors ${
                    inputMode === 'text'
                      ? 'border-primary bg-primary/10 ring-1 ring-primary'
                      : 'border-border bg-card hover:border-primary/40'
                  }`}
                >
                  <div className="flex items-start gap-2.5">
                    <MessageSquare className="size-4 text-primary shrink-0 mt-0.5" aria-hidden="true" />
                    <div>
                      <div className="text-xs font-semibold text-foreground">Text Only</div>
                      <div className="text-xs text-muted-foreground mt-0.5">
                        Type responses &amp; code in the interactive workspace.
                      </div>
                    </div>
                  </div>
                  {inputMode === 'text' && <Check className="size-4 text-primary shrink-0" />}
                </button>

                <button
                  type="button"
                  onClick={() => handleSelectInputMode('voice')}
                  className={`flex items-start justify-between rounded-lg border p-3.5 text-left transition-colors ${
                    inputMode === 'voice'
                      ? 'border-primary bg-primary/10 ring-1 ring-primary'
                      : 'border-border bg-card hover:border-primary/40'
                  }`}
                >
                  <div className="flex items-start gap-2.5">
                    <Mic className="size-4 text-primary shrink-0 mt-0.5" aria-hidden="true" />
                    <div>
                      <div className="text-xs font-semibold text-foreground">Voice Streaming</div>
                      <div className="text-xs text-muted-foreground mt-0.5">
                        Live mic ASR captions, barge-in &amp; interviewer TTS audio.
                      </div>
                    </div>
                  </div>
                  {inputMode === 'voice' && <Check className="size-4 text-primary shrink-0" />}
                </button>

                <button
                  type="button"
                  onClick={() => handleSelectInputMode('mixed')}
                  className={`flex items-start justify-between rounded-lg border p-3.5 text-left transition-colors ${
                    inputMode === 'mixed'
                      ? 'border-primary bg-primary/10 ring-1 ring-primary'
                      : 'border-border bg-card hover:border-primary/40'
                  }`}
                >
                  <div className="flex items-start gap-2.5">
                    <Sliders strokeWidth={1.5} className="size-4 text-primary shrink-0 mt-0.5" aria-hidden="true" />
                    <div>
                      <div className="text-xs font-semibold text-foreground">Mixed (Voice + Text)</div>
                      <div className="text-xs text-muted-foreground mt-0.5">
                        Speak or type seamlessly on any turn with IDE support.
                      </div>
                    </div>
                  </div>
                  {inputMode === 'mixed' && <Check className="size-4 text-primary shrink-0" />}
                </button>
              </div>

              <div className="rounded-lg border border-border/80 bg-muted/30 px-3 py-2 text-xs text-muted-foreground flex items-start gap-2">
                <AlertCircle className="size-3.5 text-primary shrink-0 mt-0.5" aria-hidden="true" />
                <span>
                  <strong className="text-foreground">Text-Only Fallback Always Available:</strong> Even in Voice or Mixed mode, the text composer remains accessible and the simulator automatically falls back to text mode if your microphone or speech stream is unavailable.
                </span>
              </div>
            </div>

            {/* Language & Accessibility Controls */}
            <div className="space-y-4 rounded-lg border border-border/80 bg-muted/20 p-4">
              <div className="flex items-center justify-between">
                <h3 className="text-xs font-semibold text-foreground flex items-center gap-1.5">
                  <Globe className="size-3.5 text-primary" aria-hidden="true" />
                  Language &amp; Accessibility Controls
                </h3>
                <span className="text-xs text-muted-foreground">Live captions ON by default</span>
              </div>

              <div className="grid grid-cols-1 gap-4 sm:grid-cols-2">
                {/* Language Selector */}
                <div>
                  <label htmlFor="interview-language" className="block text-xs font-medium text-foreground mb-1.5">
                    Interview Language
                  </label>
                  <select
                    id="interview-language"
                    value={language}
                    onChange={(e) => setLanguage(e.target.value)}
                    className="w-full rounded-lg border border-border bg-background px-3 py-2 text-xs text-foreground focus:border-primary focus:outline-hidden focus:ring-2 focus:ring-ring/40"
                  >
                    <option value="en">English (en)</option>
                    <option value="es">Spanish (es)</option>
                    <option value="fr">French (fr)</option>
                    <option value="de">German (de)</option>
                    <option value="pt">Portuguese (pt)</option>
                    <option value="hi">Hindi (hi)</option>
                    <option value="ja">Japanese (ja)</option>
                    <option value="zh">Mandarin (zh)</option>
                  </select>
                </div>

                {/* Playback Speed */}
                <div>
                  <label className="block text-xs font-medium text-foreground mb-1.5 flex items-center gap-1.5">
                    <Volume2 className="size-3.5 text-muted-foreground" aria-hidden="true" />
                    Interviewer TTS Playback Speed
                  </label>
                  <div className="grid grid-cols-4 gap-1.5">
                    {([0.75, 1.0, 1.25, 1.5] as SpeechPlaybackSpeed[]).map((speed) => (
                      <button
                        key={speed}
                        type="button"
                        onClick={() => setPlaybackSpeed(speed)}
                        className={`min-h-10 sm:min-h-0 rounded-lg border py-1.5 text-xs font-semibold transition-colors ${
                          playbackSpeed === speed
                            ? 'border-primary bg-primary text-primary-foreground shadow-xs'
                            : 'border-border bg-card text-foreground hover:bg-secondary'
                        }`}
                      >
                        {speed}x
                      </button>
                    ))}
                  </div>
                </div>
              </div>

              <div className="grid grid-cols-1 gap-2.5 sm:grid-cols-3 pt-1">
                <label className="flex items-start gap-2.5 rounded-lg border border-border/70 bg-card p-2.5 cursor-pointer">
                  <Checkbox
                    checked={captionsEnabled}
                    onCheckedChange={(checked) => setCaptionsEnabled(Boolean(checked))}
                    className="mt-0.5"
                  />
                  <div>
                    <div className="text-xs font-medium text-foreground">Live Captions</div>
                    <div className="text-xs text-muted-foreground">Persistent interim &amp; final subtitles</div>
                  </div>
                </label>

                <label className="flex items-start gap-2.5 rounded-lg border border-border/70 bg-card p-2.5 cursor-pointer">
                  <Checkbox
                    checked={extendedWaitTime}
                    onCheckedChange={(checked) => setExtendedWaitTime(Boolean(checked))}
                    className="mt-0.5"
                  />
                  <div>
                    <div className="text-xs font-medium text-foreground">Extended Wait Time</div>
                    <div className="text-xs text-muted-foreground">1.5x speaking &amp; thinking buffer</div>
                  </div>
                </label>

                <label className="flex items-start gap-2.5 rounded-lg border border-border/70 bg-card p-2.5 cursor-pointer">
                  <Checkbox
                    checked={reducedMotion}
                    onCheckedChange={(checked) => setReducedMotion(Boolean(checked))}
                    className="mt-0.5"
                  />
                  <div>
                    <div className="text-xs font-medium text-foreground">Reduced Motion</div>
                    <div className="text-xs text-muted-foreground">Disable pulsing waveforms</div>
                  </div>
                </label>
              </div>
            </div>

            {/* Programming Language */}
            <div>
              <label className="block text-xs font-medium text-foreground mb-2 flex items-center gap-1.5">
                <Code2 className="size-3.5 text-muted-foreground" aria-hidden="true" />
                Primary Coding Language
              </label>
              <div className="grid grid-cols-2 gap-2 sm:grid-cols-6">
                {Object.entries(PROGRAMMING_LANGUAGES).map(([key, val]) => {
                  const isSelected = programmingLanguage === key;
                  return (
                    <button
                      key={key}
                      type="button"
                      onClick={() => setProgrammingLanguage(key as ProgrammingLanguage)}
                      className={`rounded-lg border py-2 text-xs font-semibold transition-colors ${
                        isSelected
                          ? 'border-primary bg-primary text-primary-foreground shadow-xs'
                          : 'border-border bg-card text-foreground hover:bg-secondary'
                      }`}
                    >
                      {val.label}
                    </button>
                  );
                })}
              </div>
            </div>
          </section>

          {/* Step 5: Interviewer Tone & Scoring Invariant */}
          <section className="rounded-xl border border-border bg-card p-6 shadow-xs space-y-4">
            <div className="border-b border-border pb-4">
              <h2 className="text-base font-semibold text-foreground flex items-center gap-2">
                <Bot className="size-4 text-primary" aria-hidden="true" />
                5. Interviewer Tone & Calibration
              </h2>
              <p className="text-xs text-muted-foreground mt-0.5">
                Simulate different interviewer personas to build resilience.
              </p>
            </div>

            {/* Crucial Note Banner */}
            <div className="rounded-lg border border-blue-500/20 bg-blue-500/5 p-3 flex items-start gap-2.5">
              <Scale className="size-4 text-blue-500 shrink-0 mt-0.5" aria-hidden="true" />
              <div className="text-xs text-blue-700 dark:text-blue-300">
                <strong className="font-semibold">Scoring Invariant:</strong> Scoring rubric remains identical across interviewer tones. Tone only modulates conversational delivery and probing pressure, never candidate evaluation standards.
              </div>
            </div>

            <div className="grid grid-cols-1 gap-3 sm:grid-cols-2">
              {Object.entries(INTERVIEWER_TONES).map(([key, val]) => {
                const isSelected = interviewerTone === key;
                return (
                  <button
                    key={key}
                    type="button"
                    onClick={() => setInterviewerTone(key as InterviewerTone)}
                    className={`rounded-lg border p-3.5 text-left transition-colors ${
                      isSelected
                        ? 'border-primary bg-primary/10 text-primary ring-1 ring-primary'
                        : 'border-border bg-card text-foreground hover:border-primary/40'
                    }`}
                  >
                    <div className="font-semibold text-xs text-foreground">{val.label}</div>
                    <div className="text-xs text-muted-foreground mt-1 leading-relaxed">
                      {val.description}
                    </div>
                  </button>
                );
              })}
            </div>
          </section>

          {/* Step 6: Privacy, Audio Retention & Simulation Consent */}
          <section className="rounded-xl border border-border bg-card p-6 shadow-xs space-y-5">
            <div className="border-b border-border pb-4">
              <h2 className="text-base font-semibold text-foreground flex items-center gap-2">
                <ShieldCheck className="size-4 text-primary" aria-hidden="true" />
                6. Privacy, Audio Retention &amp; Simulation Consent
              </h2>
              <p className="text-xs text-muted-foreground mt-0.5">
                Configure microphone permissions, optional encrypted audio storage, and transcript retention before starting.
              </p>
            </div>

            {/* Granular ConsentSettings Controls */}
            <div className="space-y-4 rounded-lg border border-border/80 bg-muted/20 p-4">
              {/* Microphone access consent */}
              <div className="space-y-1.5">
                <label className="flex items-start gap-3 cursor-pointer">
                  <Checkbox
                    checked={micConsent}
                    onCheckedChange={(checked) => setMicConsent(Boolean(checked))}
                    className="mt-0.5"
                  />
                  <div className="space-y-0.5">
                    <div className="text-xs font-semibold text-foreground flex items-center gap-2">
                      <span>Microphone Access Consent</span>
                      <span className="rounded-full bg-secondary px-2 py-0.5 text-xs font-medium text-secondary-foreground">
                        {inputMode === 'text' ? 'Optional (Off for Text)' : 'Required for Voice / Mixed'}
                      </span>
                    </div>
                    <p className="text-xs text-muted-foreground leading-normal">
                      {inputMode === 'text'
                        ? 'Not needed in Text Only mode. Leave unchecked unless you plan to test your microphone.'
                        : 'Allows streaming 16kHz microphone audio over an encrypted session token for live speech recognition.'}
                    </p>
                  </div>
                </label>

                {inputMode !== 'text' && !micConsent && (
                  <p className="pl-7 text-xs font-medium text-amber-600 dark:text-amber-400">
                    Microphone consent is required for {inputMode === 'voice' ? 'Voice' : 'Mixed'} mode, or switch Input Mode to Text Only above.
                  </p>
                )}
              </div>

              {/* Audio recording storage opt-in (default OFF) */}
              <div className="border-t border-border/60 pt-3 space-y-2.5">
                <label className="flex items-start gap-3 cursor-pointer">
                  <Checkbox
                    checked={recordingConsent}
                    onCheckedChange={(checked) => {
                      const enabled = Boolean(checked);
                      setRecordingConsent(enabled);
                      if (!enabled) {
                        setAudioRetentionPolicy('none');
                      } else if (audioRetentionPolicy === 'none') {
                        setAudioRetentionPolicy('7d');
                      }
                    }}
                    className="mt-0.5"
                  />
                  <div className="space-y-0.5">
                    <div className="text-xs font-semibold text-foreground flex items-center gap-2">
                      <Lock className="size-3.5 text-primary" aria-hidden="true" />
                      <span>Opt-in: Store Encrypted Turn Audio Recordings</span>
                      <span className="rounded-full bg-emerald-500/10 px-2 py-0.5 text-xs font-medium text-emerald-700 dark:text-emerald-300">
                        Default: OFF
                      </span>
                    </div>
                    <p className="text-xs text-muted-foreground leading-normal">
                      Raw audio is NOT stored unless you explicitly opt in and choose a retention window below.
                    </p>
                  </div>
                </label>

                <div className="grid grid-cols-1 gap-3 sm:grid-cols-2 pl-7">
                  <div>
                    <label htmlFor="audio-retention-policy" className="block text-xs font-medium text-foreground mb-1">
                      Audio Recording Retention
                    </label>
                    <select
                      id="audio-retention-policy"
                      value={recordingConsent ? audioRetentionPolicy : 'none'}
                      onChange={(e) => {
                        const val = e.target.value as AudioRetentionPolicy;
                        setAudioRetentionPolicy(val);
                        setRecordingConsent(val !== 'none');
                      }}
                      className="w-full rounded-lg border border-border bg-background px-2.5 py-1.5 text-xs text-foreground focus:border-primary focus:outline-hidden focus:ring-2 focus:ring-ring/40"
                    >
                      <option value="none">None — Do not store raw audio (Default)</option>
                      <option value="7d">7 days (Encrypted, auto-expiring)</option>
                      <option value="30d">30 days (Encrypted, auto-expiring)</option>
                    </select>
                  </div>

                  <div>
                    <label htmlFor="transcript-retention-policy" className="block text-xs font-medium text-foreground mb-1">
                      Transcript Retention
                    </label>
                    <select
                      id="transcript-retention-policy"
                      value={transcriptRetentionPolicy}
                      onChange={(e) =>
                        setTranscriptRetentionPolicy(e.target.value as TranscriptRetentionPolicy)
                      }
                      className="w-full rounded-lg border border-border bg-background px-2.5 py-1.5 text-xs text-foreground focus:border-primary focus:outline-hidden focus:ring-2 focus:ring-ring/40"
                    >
                      <option value="session">Session only (Ephemeral)</option>
                      <option value="30d">30 days</option>
                      <option value="90d">90 days</option>
                      <option value="forever">Forever (Until manually deleted)</option>
                    </select>
                  </div>
                </div>
              </div>
            </div>

            <div className="space-y-3 pt-1">
              <label className="flex items-start gap-3 cursor-pointer">
                <Checkbox
                  checked={agreedTerms}
                  onCheckedChange={(checked) => setAgreedTerms(Boolean(checked))}
                  className="mt-0.5"
                />
                <span className="text-xs text-muted-foreground leading-normal">
                  I agree to the <span className="text-foreground font-medium underline">Interview Practice Terms of Use</span>, including automated transcription, rubric scoring, and coaching report generation.
                </span>
              </label>

              <label className="flex items-start gap-3 cursor-pointer">
                <Checkbox
                  checked={acknowledgedSimulation}
                  onCheckedChange={(checked) => setAcknowledgedSimulation(Boolean(checked))}
                  className="mt-0.5"
                />
                <span className="text-xs text-muted-foreground leading-normal">
                  <strong className="text-foreground font-semibold">Practice Simulation Disclaimer:</strong> I acknowledge that this is an AI coaching and mock practice tool for personal preparation. It does not represent an actual employer hiring decision, screening record, or guarantee of employment.
                </span>
              </label>
            </div>
          </section>

          {/* Action Bar */}
          <div className="flex flex-col sm:flex-row items-center justify-between gap-4 rounded-xl border border-border bg-card p-4 shadow-sm">
            <div className="text-xs text-muted-foreground">
              {missingRequirements.length === 0 && effectiveJob ? (
                <span className="text-foreground">
                  Ready to launch: <strong>{effectiveJob.title}</strong> at{' '}
                  <strong>{effectiveJob.company}</strong> ({duration} min {INTERVIEW_TYPES[interviewType].label})
                </span>
              ) : (
                <span>
                  To start interview: <strong className="text-foreground font-medium">{missingRequirements.join('; ')}</strong>
                </span>
              )}
            </div>
            <div className="flex items-center gap-3 w-full sm:w-auto">
              <Link
                href="/interviews"
                className={cn(buttonVariants({ variant: 'outline' }), 'w-full sm:w-auto')}
              >
                Cancel
              </Link>
              <Button
                type="submit"
                disabled={!canSubmit}
                title={missingRequirements.length > 0 ? `Complete required steps: ${missingRequirements.join(', ')}` : undefined}
                className="w-full sm:w-auto gap-2 font-semibold shadow-sm"
              >
                {submitting ? (
                  <span>Preparing Workspace...</span>
                ) : (
                  <>
                    <BrainCircuit className="size-4" aria-hidden="true" />
                    <span>Start Interview</span>
                  </>
                )}
              </Button>
            </div>
          </div>
        </form>
      </div>
    </div>
  );
}

export default function NewInterviewPage() {
  return (
    <Suspense
      fallback={
        <div className="min-h-screen flex items-center justify-center p-8 text-sm text-muted-foreground">
          Loading interview setup wizard...
        </div>
      }
    >
      <InterviewSetupContent />
    </Suspense>
  );
}
