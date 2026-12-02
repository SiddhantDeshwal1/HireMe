'use client';

import React, { Suspense, useState, useRef, useCallback, useEffect } from 'react';
import { useRouter, useSearchParams } from 'next/navigation';
import { motion, AnimatePresence, useReducedMotion } from 'framer-motion';
import Link from 'next/link';
import {
  Briefcase,
  Layers,
  MapPin,
  Code2,
  CheckCircle2,
  ArrowRight,
  ArrowLeft,
  Plus,
  X,
  UploadCloud,
  Loader2,
  Check,
} from 'lucide-react';
import { usePreferences } from '@/context/PreferencesContext';
import { ExperienceLevel, ResumeAnalysisResult, UserPreferences, WorkSetup } from '@/types/job';
import { Button } from '@/components/ui/button';
import { Progress } from '@/components/ui/progress';
import { toast } from 'sonner';
import { uploadResumeFile, parseResumeText } from '@/lib/api';

const POPULAR_ROLES = [
  'Frontend Engineer',
  'Full Stack Developer',
  'Senior Software Engineer',
  'Design Engineer',
  'Backend Engineer',
  'AI / ML Engineer',
  'Product Engineer',
  'DevOps / SRE',
];

const EXPERIENCE_OPTIONS: { id: ExperienceLevel; title: string; desc: string }[] = [
  { id: 'entry', title: 'Entry Level (0-2 yrs)', desc: 'Associate, junior roles, new grads' },
  { id: 'mid', title: 'Mid-Level (2-5 yrs)', desc: 'Autonomous execution & feature delivery' },
  { id: 'senior', title: 'Senior (5-8 yrs)', desc: 'System architecture, mentor & guild lead' },
  { id: 'lead', title: 'Lead / Staff (8+ yrs)', desc: 'Strategic direction, cross-team influence' },
];

const WORK_SETUP_OPTIONS: { id: WorkSetup; label: string; desc: string }[] = [
  { id: 'remote', label: 'Remote', desc: 'Check each listing for location restrictions' },
  { id: 'hybrid', label: 'Hybrid', desc: 'A mix of office and remote work' },
  { id: 'on-site', label: 'On-Site', desc: 'Work from an employer’s location' },
];

const POPULAR_SKILLS = [
  'TypeScript',
  'React',
  'Next.js',
  'Tailwind CSS',
  'Node.js',
  'Python',
  'GraphQL',
  'PostgreSQL',
  'Go',
  'Rust',
  'Docker',
  'AWS',
];

const TOTAL_STEPS = 6;
const DRAFT_STORAGE_PREFIX = 'hireme_onboarding_draft_v1';

interface ExtractedResumeSummary {
  skills: string[];
  seniority: string;
  roles: string[];
  years: number | null;
  contact?: {
    name?: string;
    email?: string;
    phone?: string;
    location?: string;
    currentTitle?: string;
  };
  linksCount?: number;
  projectsCount?: number;
}

interface OnboardingSessionDraft {
  draft?: Partial<UserPreferences>;
  uploadedResumeName?: string | null;
  extractedResumeSummary?: ExtractedResumeSummary | null;
  resumeMode?: 'upload' | 'paste';
  pastedResumeText?: string;
}

function readOnboardingSessionDraft(key: string): OnboardingSessionDraft | null {
  if (typeof window === 'undefined') return null;
  try {
    const raw = sessionStorage.getItem(key);
    if (!raw) return null;
    const parsed = JSON.parse(raw);
    return parsed && typeof parsed === 'object' ? (parsed as OnboardingSessionDraft) : null;
  } catch {
    return null;
  }
}

export default function OnboardingPage() {
  const { isHydrated, currentUser } = usePreferences();
  if (!isHydrated) return <div role="status" className="max-w-3xl mx-auto w-full p-8 text-muted-foreground">Loading preferences…</div>;
  return (
    <Suspense fallback={<div role="status" className="max-w-3xl mx-auto w-full p-8 text-muted-foreground">Loading preferences…</div>}>
      <PreferencesEditor key={currentUser?.username || 'guest'} />
    </Suspense>
  );
}

function PreferencesEditor() {
  const router = useRouter();
  const searchParams = useSearchParams();
  const { profile, currentUser, completeOnboarding, openAuthModal } = usePreferences();
  const reduceMotion = useReducedMotion();
  const [validationErrorState, setValidationErrorState] = useState<{ step: number; message: string } | null>(null);
  const [resumeError, setResumeError] = useState('');
  const [isCompleting, setIsCompleting] = useState(false);
  const skipDraftPersistRef = useRef(false);
  const focusStepHeading = useCallback((heading: HTMLHeadingElement | null) => { heading?.focus(); }, []);

  const draftStorageKey = `${DRAFT_STORAGE_PREFIX}:${currentUser?.username || 'guest'}`;
  const [initialSessionDraft] = useState<OnboardingSessionDraft | null>(() => readOnboardingSessionDraft(draftStorageKey));

  // Initialize draft from sessionStorage if present, otherwise existing user preferences
  const [draft, setDraft] = useState<UserPreferences>(() => ({
    ...profile.preferences,
    ...(initialSessionDraft?.draft ?? {}),
  }));

  const rawStepParam = Number(searchParams.get('step') || '1');
  const step = Number.isFinite(rawStepParam)
    ? Math.min(TOTAL_STEPS, Math.max(1, Math.trunc(rawStepParam)))
    : 1;
  const validationError = validationErrorState?.step === step ? validationErrorState.message : '';

  const [customRoleInput, setCustomRoleInput] = useState('');
  const [customSkillInput, setCustomSkillInput] = useState('');

  // Resume Fast-Track state
  const fileInputRef = useRef<HTMLInputElement>(null);
  const [isAnalyzingResume, setIsAnalyzingResume] = useState(false);
  const [uploadedResumeName, setUploadedResumeName] = useState<string | null>(
    initialSessionDraft?.uploadedResumeName ?? null,
  );
  const [extractedResumeSummary, setExtractedResumeSummary] = useState<ExtractedResumeSummary | null>(
    initialSessionDraft?.extractedResumeSummary ?? null,
  );

  const progressPercent = (step / TOTAL_STEPS) * 100;

  const [isDraggingOver, setIsDraggingOver] = useState(false);
  const [resumeMode, setResumeMode] = useState<'upload' | 'paste'>(
    initialSessionDraft?.resumeMode === 'paste' ? 'paste' : 'upload',
  );
  const [pastedResumeText, setPastedResumeText] = useState(
    initialSessionDraft?.pastedResumeText ?? '',
  );
  const [isParsingText, setIsParsingText] = useState(false);

  const isMandatoryOnboarding = Boolean(
    currentUser && !currentUser.onboardingCompleted && !profile.onboardingCompleted,
  );

  useEffect(() => {
    if (skipDraftPersistRef.current || typeof window === 'undefined') return;
    try {
      const payload: OnboardingSessionDraft = {
        draft,
        uploadedResumeName,
        extractedResumeSummary,
        resumeMode,
        pastedResumeText,
      };
      sessionStorage.setItem(draftStorageKey, JSON.stringify(payload));
    } catch {
      // Ignore storage quota errors
    }
  }, [draftStorageKey, draft, uploadedResumeName, extractedResumeSummary, resumeMode, pastedResumeText]);

  const applyResumeAnalysis = (res: ResumeAnalysisResult, displayName: string) => {
    if (!res.success) throw new Error('Resume extraction failed');
    const syncedProfile = res.profile;
    const contactName = [syncedProfile?.firstName, syncedProfile?.lastName].filter(Boolean).join(' ').trim();
    const linksCount = [
      syncedProfile?.linkedinUrl,
      syncedProfile?.githubUrl,
      syncedProfile?.portfolioUrl,
      syncedProfile?.leetcodeUrl,
      syncedProfile?.codeforcesUrl,
    ].filter(Boolean).length;
    const projectsCount = syncedProfile?.bestProjects?.length ?? 0;

    setUploadedResumeName(displayName);
    setResumeError('');
    setExtractedResumeSummary({
      skills: res.extractedSkills,
      seniority: res.inferredSeniority,
      roles: res.suggestedRoles,
      years: res.experienceYears,
      contact: {
        name: contactName || undefined,
        email: syncedProfile?.email || undefined,
        phone: syncedProfile?.phone || undefined,
        location: syncedProfile?.location || undefined,
        currentTitle: syncedProfile?.currentTitle || undefined,
      },
      linksCount,
      projectsCount,
    });

    setDraft((prev) => ({
      ...prev,
      primaryTechStack: Array.from(new Set([...prev.primaryTechStack, ...res.extractedSkills])),
      experienceLevels: ['entry', 'mid', 'senior', 'lead'].includes(res.inferredSeniority)
        ? [res.inferredSeniority as ExperienceLevel]
        : prev.experienceLevels,
      targetRoles: res.suggestedRoles && res.suggestedRoles.length > 0
        ? res.suggestedRoles
        : prev.targetRoles,
    }));

    toast.success(`Found ${res.extractedSkills.length} skills. Contact info, links, and projects synced to Settings & Resumes.`);
  };

  const processResumeFile = async (file: File) => {
    if (!currentUser) { openAuthModal(); return; }
    if (isAnalyzingResume || isParsingText) return;
    if (!/\.(pdf|txt)$/i.test(file.name) || file.size > 10 * 1024 * 1024) {
      setResumeError('Choose a PDF or TXT file no larger than 10 MB.');
      return;
    }
    setResumeError('');
    setIsAnalyzingResume(true);

    try {
      const res = await uploadResumeFile(file, currentUser.username);
      applyResumeAnalysis(res, file.name);
    } catch (err) {
      console.error(err);
      setResumeError('Your resume could not be read. Try again or continue without a resume.');
      toast.error('Your resume could not be read.');
    } finally {
      setIsAnalyzingResume(false);
      if (fileInputRef.current) fileInputRef.current.value = '';
    }
  };

  const handleResumeFileSelect = (e: React.ChangeEvent<HTMLInputElement>) => {
    const file = e.target.files?.[0];
    if (file) {
      processResumeFile(file);
    }
  };

  const handleDragOver = (e: React.DragEvent) => {
    e.preventDefault();
    e.stopPropagation();
    setIsDraggingOver(true);
  };

  const handleDragLeave = (e: React.DragEvent) => {
    e.preventDefault();
    e.stopPropagation();
    setIsDraggingOver(false);
  };

  const handleDrop = (e: React.DragEvent) => {
    e.preventDefault();
    e.stopPropagation();
    setIsDraggingOver(false);
    const file = e.dataTransfer.files?.[0];
    if (file) {
      processResumeFile(file);
    }
  };

  const handleParsePastedText = async () => {
    if (!currentUser) { openAuthModal(); return; }
    if (isAnalyzingResume || isParsingText) return;
    if (!pastedResumeText.trim()) {
      toast.error('Please paste your resume text first.');
      return;
    }
    setResumeError('');
    setIsParsingText(true);
    try {
      const res = await parseResumeText(pastedResumeText.trim(), 'pasted_resume.txt', currentUser.username);
      applyResumeAnalysis(res, 'pasted_resume.txt');
    } catch (err) {
      setResumeError('Your resume text could not be read. Try again or continue without a resume.');
      console.error(err);
    } finally {
      setIsParsingText(false);
    }
  };

  // Step 2: Roles toggle
  const toggleRole = (role: string) => {
    setDraft((prev) => {
      const exists = prev.targetRoles.includes(role);
      const updated = exists
        ? prev.targetRoles.filter((r) => r !== role)
        : [...prev.targetRoles, role];
      return { ...prev, targetRoles: updated };
    });
  };

  const addCustomRole = () => {
    if (!customRoleInput.trim()) return;
    const role = customRoleInput.trim();
    if (!draft.targetRoles.includes(role)) {
      setDraft((prev) => ({ ...prev, targetRoles: [...prev.targetRoles, role] }));
    }
    setCustomRoleInput('');
  };

  // Step 3: Experience toggle
  const toggleExp = (level: ExperienceLevel) => {
    setDraft((prev) => {
      const exists = prev.experienceLevels.includes(level);
      const updated = exists
        ? prev.experienceLevels.filter((e) => e !== level)
        : [...prev.experienceLevels, level];
      return { ...prev, experienceLevels: updated.length ? updated : [level] };
    });
  };

  // Step 4: Work setup toggle
  const toggleWorkSetup = (setup: WorkSetup) => {
    setDraft((prev) => {
      const exists = prev.workSetups.includes(setup);
      const updated = exists
        ? prev.workSetups.filter((s) => s !== setup)
        : [...prev.workSetups, setup];
      return {
        ...prev,
        workSetups: updated.length ? updated : [setup],
        remoteOnly: (updated.length ? updated : [setup]).length === 1 && (updated.length ? updated[0] : setup) === 'remote',
      };
    });
  };

  // Step 6: Skill toggle
  const toggleSkill = (skill: string) => {
    setDraft((prev) => {
      const exists = prev.primaryTechStack.includes(skill);
      const updated = exists
        ? prev.primaryTechStack.filter((s) => s !== skill)
        : [...prev.primaryTechStack, skill];
      return { ...prev, primaryTechStack: updated };
    });
  };

  const addCustomSkill = () => {
    if (!customSkillInput.trim()) return;
    const skill = customSkillInput.trim();
    if (!draft.primaryTechStack.includes(skill)) {
      setDraft((prev) => ({
        ...prev,
        primaryTechStack: [...prev.primaryTechStack, skill],
      }));
    }
    setCustomSkillInput('');
  };

  const handleNext = async () => {
    if (isAnalyzingResume || isParsingText || isCompleting) return;
    if (step === 2 && draft.targetRoles.length === 0) {
      setValidationErrorState({ step, message: 'Choose at least one role, or add a job title.' });
      return;
    }
    setValidationErrorState(null);
    if (step < TOTAL_STEPS) {
      router.push(`/onboarding?step=${step + 1}`);
    } else {
      // Finish onboarding
      setIsCompleting(true);
      try {
        skipDraftPersistRef.current = true;
        await completeOnboarding(draft);
        try {
          sessionStorage.removeItem(draftStorageKey);
        } catch {
          // Ignore storage removal errors
        }
        toast.success('Job preferences saved');
        router.push('/explore');
      } finally {
        setIsCompleting(false);
      }
    }
  };

  const handleBack = () => {
    if (step > 1 && !isCompleting) {
      setValidationErrorState(null);
      router.push(`/onboarding?step=${step - 1}`);
    }
  };

  return (
    <div className="flex-1 flex flex-col items-center justify-center p-4 sm:p-8 max-w-3xl mx-auto w-full relative">
      <div className="w-full mb-6 flex flex-wrap items-center justify-between gap-3">
        <h1 className="text-xl font-semibold focus:outline-none">Job preferences</h1>
        {!isMandatoryOnboarding && (
          <Link href="/explore" className="text-sm text-muted-foreground hover:text-foreground underline underline-offset-4">Browse jobs instead</Link>
        )}
      </div>
      {/* Progress & Header */}
      <div className="w-full mb-8">
        <div className="flex items-center justify-between text-xs text-muted-foreground mb-3 font-mono">
          <span className="flex items-center gap-1.5 text-navy-600 dark:text-navy-400 font-semibold">
            Step {step} of {TOTAL_STEPS}
          </span>
          <span className="font-medium">{Math.round(progressPercent)}% complete</span>
        </div>
        <Progress value={progressPercent} className="h-1.5 bg-secondary" />
      </div>

      {/* Paginated Question Container (One Question Per Screen) */}
      <div className="w-full relative min-h-[460px] flex flex-col justify-between">
        {validationError && <p role="alert" className="mb-4 text-sm text-destructive">{validationError}</p>}
        <AnimatePresence mode="wait">
          {/* STEP 1: RESUME FAST-TRACK (Requirement 3 & 2) */}
          {step === 1 && (
            <motion.div
              key="step-1"
              initial={reduceMotion ? false : { opacity: 0 }}
              animate={{ opacity: 1 }}
              exit={{ opacity: 0 }}
              transition={{ duration: reduceMotion ? 0 : 0.12 }}
              className="flex-1 flex flex-col"
            >
              <div className="flex items-center gap-2.5 mb-2 text-navy-600 dark:text-navy-400">
                <UploadCloud className="w-5 h-5" />
                <span className="text-xs uppercase tracking-wider font-semibold font-mono">
                  Resume (optional)
                </span>
              </div>
              <h2 ref={focusStepHeading} tabIndex={-1} className="text-2xl sm:text-3xl font-semibold tracking-tight text-foreground mb-2">
                Start with your resume, or skip this step
              </h2>
              <p className="text-sm text-muted-foreground mb-6">
                Use a resume to suggest skills, experience, and roles. Review the suggestions before saving your preferences.
              </p>

              {resumeError && <p role="alert" className="mb-4 text-sm text-destructive">{resumeError}</p>}
              {!currentUser && <div className="mb-6 rounded-lg border border-border p-4 text-sm text-muted-foreground">Sign in to upload a resume, or continue to set preferences manually. <button type="button" onClick={openAuthModal} className="text-primary underline underline-offset-4">Sign in</button></div>}
              {currentUser && !uploadedResumeName && !isAnalyzingResume && (
                <div className="space-y-4">
                  {/* Mode switcher */}
                  <div className="flex items-center gap-2 p-1 bg-secondary/60 rounded-lg border border-border/80 max-w-sm mx-auto">
                    <button
                      type="button"
                      onClick={() => setResumeMode('upload')}
                      className={`flex-1 py-1.5 px-3 rounded-xl text-xs font-medium transition-colors ${
                        resumeMode === 'upload'
                          ? 'bg-card text-foreground shadow-xs'
                          : 'text-muted-foreground hover:text-foreground'
                      }`}
                    >
                      Upload file
                    </button>
                    <button
                      type="button"
                      onClick={() => setResumeMode('paste')}
                      className={`flex-1 py-1.5 px-3 rounded-xl text-xs font-medium transition-colors ${
                        resumeMode === 'paste'
                          ? 'bg-card text-foreground shadow-xs'
                          : 'text-muted-foreground hover:text-foreground'
                      }`}
                    >
                      Paste text
                    </button>
                  </div>

                  {resumeMode === 'upload' ? (
                    <div>
                      <input
                        id="onboarding-resume-upload-input"
                        ref={fileInputRef}
                        type="file"
                        accept=".pdf,.txt"
                        onChange={handleResumeFileSelect}
                        onClick={(e) => e.stopPropagation()}
                        className="sr-only"
                      />

                      <label
                        htmlFor="onboarding-resume-upload-input"
                        onDragOver={handleDragOver}
                        onDragEnter={handleDragOver}
                        onDragLeave={handleDragLeave}
                        onDrop={handleDrop}
                        className={`p-8 sm:p-10 rounded-xl border-2 border-dashed ${
                          isDraggingOver
                            ? 'border-navy-500 bg-navy-500/15'
                            : 'border-navy-500/40 hover:border-navy-500 bg-navy-500/5 hover:bg-navy-500/10'
                        } transition-colors cursor-pointer text-center group flex flex-col items-center justify-center space-y-4 block`}
                      >
                        <div className="w-16 h-16 rounded-lg bg-navy-600/15 flex items-center justify-center text-navy-600 dark:text-navy-400  shadow-xs">
                          <UploadCloud className="w-8 h-8" />
                        </div>
                        <div>
                          <h4 className="text-base sm:text-lg font-medium text-foreground">
                            {isDraggingOver ? 'Drop your resume here' : 'Choose a file or drag it here'}
                          </h4>
                          <p className="text-xs sm:text-sm text-muted-foreground mt-1">
                            PDF or TXT, up to 10 MB
                          </p>
                        </div>

                      </label>
                    </div>
                  ) : (
                    <div className="space-y-3 p-4 rounded-xl bg-card border border-border">
                      <textarea
                        aria-label="Resume text"
                        value={pastedResumeText}
                        onChange={(e) => setPastedResumeText(e.target.value)}
                        placeholder="Paste your resume content, plain text, or markdown here..."
                        rows={7}
                        className="w-full p-4 text-xs sm:text-sm font-mono rounded-lg bg-secondary/30 border border-border focus:outline-none focus:ring-2 focus:ring-navy-500 text-foreground resize-y"
                      />
                      <Button
                        type="button"
                        onClick={handleParsePastedText}
                        disabled={isParsingText || !pastedResumeText.trim()}
                        className="w-full rounded-xl bg-navy-600 hover:bg-navy-700 text-white font-medium text-sm h-11 gap-2 shadow-sm"
                      >
                        <span>{isParsingText ? 'Reading resume…' : 'Suggest preferences'}</span>
                      </Button>
                    </div>
                  )}
                </div>
              )}

              {isAnalyzingResume && (
                <div className="p-10 rounded-xl border border-border bg-card flex flex-col items-center justify-center space-y-4 text-center">
                  <Loader2 className="w-10 h-10 text-navy-600 animate-spin" />
                  <div>
                    <h4 className="text-lg font-medium text-foreground">
                      Reading resume…
                    </h4>
                    <p className="text-xs sm:text-sm text-muted-foreground mt-1 font-mono">
                      Extracting languages, frameworks, cloud tools, and timeline
                    </p>
                  </div>
                </div>
              )}

              {extractedResumeSummary && !isAnalyzingResume && (
                <div className="p-6 rounded-xl border border-emerald-500/40 bg-emerald-500/5 space-y-4">
                  <div className="flex items-center justify-between">
                    <div className="flex items-center gap-2.5">
                      <div className="w-9 h-9 rounded-xl bg-emerald-500/20 text-emerald-600 dark:text-emerald-400 flex items-center justify-center">
                        <Check className="w-5 h-5 font-semibold" />
                      </div>
                      <div>
                        <span className="text-sm font-medium text-foreground block">
                          {uploadedResumeName}
                        </span>
                        <span className="text-xs text-emerald-600 dark:text-emerald-400 font-medium">
                          Suggestions ready to review
                        </span>
                      </div>
                    </div>
                    <button
                      type="button"
                      onClick={() => {
                        setUploadedResumeName(null);
                        setExtractedResumeSummary(null);
                      }}
                      className="px-3 py-1.5 rounded-xl border border-border bg-card hover:bg-secondary text-xs font-semibold text-foreground cursor-pointer transition-colors"
                    >
                      Choose another file
                    </button>
                  </div>

                  <div className="grid grid-cols-1 sm:grid-cols-2 gap-3 pt-2">
                    <div className="p-3 rounded-lg bg-card border border-border/70">
                      <span className="text-xs text-muted-foreground uppercase font-mono font-medium block mb-1">
                        Inferred Seniority Level
                      </span>
                      <span className="text-sm font-semibold capitalize text-navy-600 dark:text-navy-400 flex items-center gap-1.5">
                        {extractedResumeSummary.seniority || 'Not identified'}{extractedResumeSummary.years !== null ? ` (${extractedResumeSummary.years} years of experience)` : ''}
                      </span>
                    </div>

                    <div className="p-3 rounded-lg bg-card border border-border/70">
                      <span className="text-xs text-muted-foreground uppercase font-mono font-medium block mb-1">
                        Skills found
                      </span>
                      <span className="text-sm font-semibold text-foreground">
                        {extractedResumeSummary.skills.length} skills
                      </span>
                    </div>
                  </div>

                  <div className="pt-2">
                    <span className="text-xs text-muted-foreground font-semibold block mb-2">
                      Extracted Stack:
                    </span>
                    <div className="flex flex-wrap gap-1.5">
                      {extractedResumeSummary.skills.slice(0, 10).map((s) => (
                        <span
                          key={s}
                          className="px-2.5 py-1 rounded-lg text-xs font-medium bg-navy-500/15 text-navy-600 dark:text-navy-300 border border-navy-500/30"
                        >
                          {s}
                        </span>
                      ))}
                      {extractedResumeSummary.skills.length > 10 && (
                        <span className="px-2.5 py-1 rounded-lg text-xs font-medium bg-secondary text-muted-foreground">
                          +{extractedResumeSummary.skills.length - 10} more
                        </span>
                      )}
                    </div>
                  </div>

                  <div className="pt-2 border-t border-emerald-500/20 space-y-1.5 text-xs text-muted-foreground">
                    <p className="font-medium text-emerald-700 dark:text-emerald-300">
                      Contact info, links, projects, and skills were extracted and synced to Settings &amp; Resumes.
                    </p>
                    {(extractedResumeSummary.contact?.name ||
                      extractedResumeSummary.contact?.currentTitle ||
                      extractedResumeSummary.contact?.email ||
                      extractedResumeSummary.contact?.phone ||
                      extractedResumeSummary.contact?.location ||
                      (extractedResumeSummary.linksCount ?? 0) > 0 ||
                      (extractedResumeSummary.projectsCount ?? 0) > 0) && (
                      <div className="flex flex-wrap gap-x-3 gap-y-1">
                        {extractedResumeSummary.contact?.name && <span>Name: {extractedResumeSummary.contact.name}</span>}
                        {extractedResumeSummary.contact?.currentTitle && <span>Title: {extractedResumeSummary.contact.currentTitle}</span>}
                        {extractedResumeSummary.contact?.email && <span>Email: {extractedResumeSummary.contact.email}</span>}
                        {extractedResumeSummary.contact?.phone && <span>Phone: {extractedResumeSummary.contact.phone}</span>}
                        {extractedResumeSummary.contact?.location && <span>Location: {extractedResumeSummary.contact.location}</span>}
                        {(extractedResumeSummary.linksCount ?? 0) > 0 && <span>{extractedResumeSummary.linksCount} profile link(s)</span>}
                        {(extractedResumeSummary.projectsCount ?? 0) > 0 && <span>{extractedResumeSummary.projectsCount} project(s)</span>}
                      </div>
                    )}
                  </div>
                </div>
              )}

              <div className="mt-auto pt-6 text-center text-xs text-muted-foreground">
                {!uploadedResumeName ? (
                  <span>You can also skip this step and manually configure your preferences.</span>
                ) : (
                  <span className="text-emerald-600 dark:text-emerald-400 font-medium inline-flex items-center justify-center gap-1.5">
                    <span>Review the suggested preferences in the next steps.</span>
                  </span>
                )}
              </div>
            </motion.div>
          )}

          {/* STEP 2: ROLES */}
          {step === 2 && (
            <motion.div
              key="step-2"
              initial={reduceMotion ? false : { opacity: 0 }}
              animate={{ opacity: 1 }}
              exit={{ opacity: 0 }}
              transition={{ duration: reduceMotion ? 0 : 0.12 }}
              className="flex-1 flex flex-col"
            >
              <div className="flex items-center gap-2.5 mb-2 text-navy-600 dark:text-navy-400">
                <Briefcase className="w-5 h-5" />
                <span className="text-xs uppercase tracking-wider font-semibold font-mono">
                  Job titles
                </span>
              </div>
              <h2 ref={focusStepHeading} tabIndex={-1} className="text-2xl sm:text-3xl font-semibold tracking-tight text-foreground mb-2">
                Which roles are you looking for?
              </h2>
              <p className="text-sm text-muted-foreground mb-6">
                Choose one or more titles. You can add a title that is not listed.
              </p>

              {/* Pre-defined Chips */}
              <div className="flex flex-wrap gap-2.5 mb-4">
                {POPULAR_ROLES.map((role) => {
                  const isSelected = draft.targetRoles.includes(role);
                  return (
                    <motion.button
                      key={role}
                      type="button"
                      onClick={() => toggleRole(role)}
                      aria-pressed={isSelected}
                      className={`px-4 py-2.5 rounded-xl text-xs sm:text-sm font-semibold transition-colors border ${
                        isSelected
                          ? 'bg-navy-600 text-white border-navy-500 '
                          : 'bg-secondary/60 text-muted-foreground border-border/80 hover:text-foreground hover:bg-secondary'
                      }`}
                    >
                      {role}
                    </motion.button>
                  );
                })}
              </div>

              {/* Custom Role Input */}
              <div className="flex items-center gap-2 max-w-md mt-2">
                <input
                  type="text"
                  placeholder="Add custom title (e.g. Staff UI Architect)..."
                  aria-label="Add a job title"
                  value={customRoleInput}
                  onChange={(e) => setCustomRoleInput(e.target.value)}
                  onKeyDown={(e) => e.key === 'Enter' && (e.preventDefault(), addCustomRole())}
                  className="flex-1 h-10 px-3.5 text-xs sm:text-sm rounded-xl bg-secondary/80 border border-border/80 focus:outline-none focus:ring-2 focus:ring-navy-500 text-foreground"
                />
                <Button
                  type="button"
                  variant="outline"
                  size="sm"
                  onClick={addCustomRole}
                  className="h-10 px-4 text-xs font-medium gap-1"
                >
                  <Plus className="w-3.5 h-3.5" /> Add
                </Button>
              </div>

              {/* Selected summary */}
              <div className="mt-4 pt-3 border-t border-border/40 text-xs sm:text-sm text-muted-foreground">
                <span className="font-medium text-foreground">Selected ({draft.targetRoles.length}): </span>
                {draft.targetRoles.join(', ') || 'None selected yet'}
              </div>
            </motion.div>
          )}

          {/* STEP 3: EXPERIENCE */}
          {step === 3 && (
            <motion.div
              key="step-3"
              initial={reduceMotion ? false : { opacity: 0 }}
              animate={{ opacity: 1 }}
              exit={{ opacity: 0 }}
              transition={{ duration: reduceMotion ? 0 : 0.12 }}
              className="flex-1 flex flex-col"
            >
              <div className="flex items-center gap-2.5 mb-2 text-navy-600 dark:text-navy-400">
                <Layers className="w-5 h-5" />
                <span className="text-xs uppercase tracking-wider font-semibold font-mono">
                  Seniority Level
                </span>
              </div>
              <h2 ref={focusStepHeading} tabIndex={-1} className="text-2xl sm:text-3xl font-semibold tracking-tight text-foreground mb-2">
                What experience level suits you best?
              </h2>
              <p className="text-sm text-muted-foreground mb-6">
                Choose the levels you want to include in your job search.
              </p>

              <div className="grid grid-cols-1 sm:grid-cols-2 gap-3">
                {EXPERIENCE_OPTIONS.map((exp) => {
                  const isSelected = draft.experienceLevels.includes(exp.id);
                  return (
                    <motion.button
                      type="button"
                      aria-pressed={isSelected}
                      key={exp.id}
                      onClick={() => toggleExp(exp.id)}
                      className={`p-4 rounded-lg border cursor-pointer text-left transition-colors ${
                        isSelected
                          ? 'bg-navy-500/10 dark:bg-navy-950/30 border-navy-500 text-foreground '
                          : 'bg-card/40 border-border/70 hover:border-border hover:bg-card/70 text-muted-foreground'
                      }`}
                    >
                      <div className="flex items-center justify-between mb-1">
                        <span className={`text-sm sm:text-base font-medium ${isSelected ? 'text-navy-600 dark:text-navy-300' : 'text-foreground'}`}>
                          {exp.title}
                        </span>
                        <div
                          className={`w-5 h-5 rounded-full border flex items-center justify-center ${
                            isSelected
                              ? 'border-navy-500 bg-navy-600 text-white'
                              : 'border-border'
                          }`}
                        >
                          {isSelected && <CheckCircle2 className="w-4 h-4" />}
                        </div>
                      </div>
                      <span className="block text-xs sm:text-sm text-muted-foreground">{exp.desc}</span>
                    </motion.button>
                  );
                })}
              </div>
            </motion.div>
          )}

          {/* STEP 4: WORKPLACE SETUP */}
          {step === 4 && (
            <motion.div
              key="step-4"
              initial={reduceMotion ? false : { opacity: 0 }}
              animate={{ opacity: 1 }}
              exit={{ opacity: 0 }}
              transition={{ duration: reduceMotion ? 0 : 0.12 }}
              className="flex-1 flex flex-col"
            >
              <div className="flex items-center gap-2.5 mb-2 text-navy-600 dark:text-navy-400">
                <MapPin className="w-5 h-5" />
                <span className="text-xs uppercase tracking-wider font-semibold font-mono">
                  Workplace Setup
                </span>
              </div>
              <h2 ref={focusStepHeading} tabIndex={-1} className="text-2xl sm:text-3xl font-semibold tracking-tight text-foreground mb-2">
                Where would you like to work?
              </h2>
              <p className="text-sm text-muted-foreground mb-6">
                Choose the work arrangements you would consider.
              </p>

              <div className="grid grid-cols-1 sm:grid-cols-3 gap-3">
                {WORK_SETUP_OPTIONS.map((setup) => {
                  const isSelected = draft.workSetups.includes(setup.id);
                  return (
                    <motion.button
                      type="button"
                      aria-pressed={isSelected}
                      key={setup.id}
                      onClick={() => toggleWorkSetup(setup.id)}
                      className={`p-4 rounded-lg border cursor-pointer text-left transition-colors ${
                        isSelected
                          ? 'bg-navy-500/10 dark:bg-navy-950/30 border-navy-500 '
                          : 'bg-card/40 border-border/70 hover:border-border hover:bg-card/70'
                      }`}
                    >
                      <div className="flex items-center justify-between mb-2">
                        <span className={`text-sm sm:text-base font-medium ${isSelected ? 'text-navy-600 dark:text-navy-300' : 'text-foreground'}`}>
                          {setup.label}
                        </span>
                        <div
                          className={`w-5 h-5 rounded-full border flex items-center justify-center ${
                            isSelected
                              ? 'border-navy-500 bg-navy-600 text-white'
                              : 'border-border'
                          }`}
                        >
                          {isSelected && <CheckCircle2 className="w-4 h-4" />}
                        </div>
                      </div>
                      <span className="block text-xs sm:text-sm text-muted-foreground">{setup.desc}</span>
                    </motion.button>
                  );
                })}
              </div>
            </motion.div>
          )}

          {/* STEP 5: TECH STACK & TOOLS */}
          {step === 5 && (
            <motion.div
              key="step-5"
              initial={reduceMotion ? false : { opacity: 0 }}
              animate={{ opacity: 1 }}
              exit={{ opacity: 0 }}
              transition={{ duration: reduceMotion ? 0 : 0.12 }}
              className="flex-1 flex flex-col"
            >
              <div className="flex items-center gap-2.5 mb-2 text-navy-600 dark:text-navy-400">
                <Code2 className="w-5 h-5" />
                <span className="text-xs uppercase tracking-wider font-semibold font-mono">
                  Skills
                </span>
              </div>
              <h2 ref={focusStepHeading} tabIndex={-1} className="text-2xl sm:text-3xl font-semibold tracking-tight text-foreground mb-2">
                Which technologies do you work with?
              </h2>
              <p className="text-sm text-muted-foreground mb-6">
                Choose the skills you want to use when matching jobs.
              </p>

              {/* Pre-defined Chips */}
              <div className="flex flex-wrap gap-2 mb-4">
                {POPULAR_SKILLS.map((skill) => {
                  const isSelected = draft.primaryTechStack.includes(skill);
                  return (
                    <motion.button
                      key={skill}
                      type="button"
                      onClick={() => toggleSkill(skill)}
                      aria-pressed={isSelected}
                      className={`px-3.5 py-2 rounded-xl text-xs sm:text-sm font-semibold transition-colors border ${
                        isSelected
                          ? 'bg-navy-600 text-white border-navy-500 '
                          : 'bg-secondary/60 text-muted-foreground border-border/80 hover:text-foreground hover:bg-secondary'
                      }`}
                    >
                      {skill}
                    </motion.button>
                  );
                })}
              </div>

              {/* Custom Skill Input */}
              <div className="flex items-center gap-2 max-w-md mt-2 mb-4">
                <input
                  type="text"
                  placeholder="Add custom skill (e.g. PyTorch, Rust, GCP)..."
                  aria-label="Add a skill"
                  value={customSkillInput}
                  onChange={(e) => setCustomSkillInput(e.target.value)}
                  onKeyDown={(e) => e.key === 'Enter' && (e.preventDefault(), addCustomSkill())}
                  className="flex-1 h-10 px-3.5 text-xs sm:text-sm rounded-xl bg-secondary/80 border border-border/80 focus:outline-none focus:ring-2 focus:ring-navy-500 text-foreground"
                />
                <Button
                  type="button"
                  variant="outline"
                  size="sm"
                  onClick={addCustomSkill}
                  className="h-10 px-4 text-xs font-medium gap-1"
                >
                  <Plus className="w-3.5 h-3.5" /> Add
                </Button>
              </div>

              {/* Active Selected Badges */}
              <div className="p-4 rounded-lg bg-card/60 border border-border/60">
                <span className="text-xs font-medium text-muted-foreground uppercase font-mono block mb-2">
                  Active Stack ({draft.primaryTechStack.length} skills):
                </span>
                <div className="flex flex-wrap gap-2">
                  {draft.primaryTechStack.map((skill) => (
                    <span
                      key={skill}
                      className="inline-flex items-center gap-1.5 px-3 py-1 rounded-xl text-xs sm:text-sm font-medium bg-navy-500/15 text-navy-600 dark:text-navy-300 border border-navy-500/30"
                    >
                      {skill}
                      <button
                        type="button"
                        onClick={() => toggleSkill(skill)}
                        aria-label={`Remove ${skill}`}
                        className="hover:text-foreground transition-colors"
                      >
                        <X className="w-3.5 h-3.5" />
                      </button>
                    </span>
                  ))}
                </div>
              </div>
            </motion.div>
          )}
          {step === 6 && (
            <div className="space-y-6 pb-8">
              <h2 ref={focusStepHeading} tabIndex={-1} className="text-2xl font-semibold">Review your preferences</h2>
              <p className="text-sm text-muted-foreground">Go back to change any selection. Your preferences are saved to your account and this device.</p>
              <dl className="divide-y divide-border rounded-lg border border-border px-4 text-sm">
                {[
                  ['Roles', draft.targetRoles.join(', ') || 'Any role'],
                  ['Experience', draft.experienceLevels.join(', ')],
                  ['Work arrangement', draft.workSetups.join(', ')],
                  ['Skills', draft.primaryTechStack.join(', ') || 'No skills selected'],
                ].map(([label, value]) => <div key={label} className="py-3 space-y-1"><dt className="font-medium">{label}</dt><dd className="text-muted-foreground break-words">{value}</dd></div>)}
              </dl>
            </div>
          )}
        </AnimatePresence>

        {/* Navigation Action Buttons */}
        <div className="pt-8 border-t border-border/60 flex items-center justify-between gap-4 mt-auto">
          {step > 1 ? (
            <Button
              type="button"
              variant="outline"
              size="sm"
              onClick={handleBack}
              disabled={isAnalyzingResume || isParsingText || isCompleting}
              className="text-xs sm:text-sm font-semibold gap-1.5 border-border/80 rounded-xl h-10 px-4"
            >
              <ArrowLeft className="w-4 h-4" /> Back
            </Button>
          ) : (
            <div />
          )}

          <motion.div>
            <Button
              type="button"
              size="sm"
              onClick={handleNext}
              disabled={isAnalyzingResume || isParsingText || isCompleting}
              className="h-11 px-7 bg-navy-600 hover:bg-navy-700 text-white font-medium text-xs sm:text-sm  gap-2 rounded-xl"
            >
              <span>
                {step === 1 && !uploadedResumeName
                  ? 'Continue without a resume'
                  : step === TOTAL_STEPS
                  ? (isCompleting ? 'Saving…' : 'Save preferences')
                  : 'Continue'}
              </span>
              <ArrowRight className="w-4 h-4" />
            </Button>
          </motion.div>
        </div>
      </div>
    </div>
  );
}
