'use client';

import React, { useState, useEffect, useRef } from 'react';
import { useRouter } from 'next/navigation';
import {
  User,
  Mail,
  Phone,
  MapPin,
  Shield,
  Globe,
  Code2,
  Link2,
  UploadCloud,
  FileText,
  Save,
  Plus,
  X,
  ArrowRight,
  ExternalLink,
  Trash2,
  FolderGit2,
  Award,
} from 'lucide-react';
import { usePreferences } from '@/context/PreferencesContext';
import { BestProject, UserProfileDashboard } from '@/types/job';
import { fetchUserProfile, updateUserProfile, uploadResumeFile, parseResumeText } from '@/lib/api';
import { Button } from '@/components/ui/button';
import { Card } from '@/components/ui/card';
import { Badge } from '@/components/ui/badge';
import Link from 'next/link';
import { toast } from 'sonner';

const EMPTY_PROFILE: UserProfileDashboard = {
  id: '', username: '', firstName: '', lastName: '', email: '', phone: '',
  location: '', citizenship: '', workAuthorization: '', currentTitle: '',
  yearsOfExperience: 0, linkedinUrl: '', githubUrl: '', portfolioUrl: '',
  leetcodeUrl: '', codeforcesUrl: '', bestProjects: [], resumeFileName: '',
  resumeText: '', resumeSkills: [],
};

export default function ProfileDashboardPage() {
  const { currentUser, isHydrated, openAuthModal } = usePreferences();
  if (!isHydrated) {
    return <div role="status" className="max-w-6xl mx-auto w-full p-8 text-muted-foreground">Loading profile…</div>;
  }
  if (!currentUser) {
    return (
      <div className="max-w-xl mx-auto w-full px-4 py-16 space-y-4">
        <h1 className="text-2xl font-semibold">Your profile</h1>
        <p className="text-muted-foreground">Sign in to manage your details, resume, and skills.</p>
        <Button onClick={openAuthModal}>Sign in</Button>
        <Link href="/explore" className="block text-sm text-primary underline underline-offset-4">Browse jobs</Link>
      </div>
    );
  }
  return <ProfileEditor key={currentUser.username} username={currentUser.username} />;
}

function ProfileEditor({ username }: { username: string }) {
  const router = useRouter();
  const fileInputRef = useRef<HTMLInputElement>(null);
  const [isSaving, setIsSaving] = useState(false);
  const [isUploading, setIsUploading] = useState(false);
  const [isLoading, setIsLoading] = useState(true);
  const [loadError, setLoadError] = useState('');
  const [saveError, setSaveError] = useState('');
  const [reloadKey, setReloadKey] = useState(0);
  const [savedSnapshot, setSavedSnapshot] = useState('');
  const [newSkillInput, setNewSkillInput] = useState('');
  const [showAddProject, setShowAddProject] = useState(false);
  const [projTitle, setProjTitle] = useState('');
  const [projSkills, setProjSkills] = useState('');
  const [projLink, setProjLink] = useState('');
  const [projDesc, setProjDesc] = useState('');
  const [profile, setProfile] = useState<UserProfileDashboard>({ ...EMPTY_PROFILE, username });
  const isDirty = savedSnapshot !== '' && JSON.stringify(profile) !== savedSnapshot;

  const [hasAutoExtracted, setHasAutoExtracted] = useState(false);

  const countProfileLinks = (p: Partial<UserProfileDashboard>) =>
    [p.linkedinUrl, p.githubUrl, p.portfolioUrl, p.leetcodeUrl, p.codeforcesUrl]
      .filter((v) => Boolean(String(v || '').trim()))
      .length;

  const mergeProfileFromResume = (
    current: UserProfileDashboard,
    parsed: UserProfileDashboard,
  ): UserProfileDashboard => ({
    ...current,
    resumeFileName: parsed.resumeFileName,
    resumeText: parsed.resumeText,
    resumeSkills: parsed.resumeSkills,
    firstName: current.firstName || parsed.firstName || '',
    lastName: current.lastName || parsed.lastName || '',
    email: current.email || parsed.email || '',
    phone: current.phone || parsed.phone || '',
    location: current.location || parsed.location || '',
    currentTitle: current.currentTitle || parsed.currentTitle || '',
    yearsOfExperience: current.yearsOfExperience || parsed.yearsOfExperience || 0,
    linkedinUrl: current.linkedinUrl || parsed.linkedinUrl || '',
    githubUrl: current.githubUrl || parsed.githubUrl || '',
    portfolioUrl: current.portfolioUrl || parsed.portfolioUrl || '',
    leetcodeUrl: current.leetcodeUrl || parsed.leetcodeUrl || '',
    codeforcesUrl: current.codeforcesUrl || parsed.codeforcesUrl || '',
    bestProjects:
      current.bestProjects && current.bestProjects.length > 0
        ? current.bestProjects
        : (parsed.bestProjects || []),
  });

  useEffect(() => {
    let isMounted = true;
    fetchUserProfile(username).then(async (data) => {
      if (!isMounted) return;
      let loaded: UserProfileDashboard = { ...EMPTY_PROFILE, ...data, username };
      const hasAnyLink = countProfileLinks(loaded) > 0;
      const resumeHasUrlHint = Boolean(
        loaded.resumeText &&
          /(?:https?:\/\/|(?:github|linkedin|leetcode|codeforces)\.com\/)/i.test(loaded.resumeText),
      );
      if (!hasAnyLink && resumeHasUrlHint) {
        try {
          const parsed = await parseResumeText(
            loaded.resumeText,
            loaded.resumeFileName || 'resume.txt',
            username,
          );
          if (isMounted && parsed.success && parsed.profile) {
            loaded = mergeProfileFromResume(loaded, parsed.profile);
          }
        } catch {
          // Best-effort autofill on load; manual upload/extract remains available
        }
      }
      if (!isMounted) return;
      setProfile(loaded);
      setSavedSnapshot(JSON.stringify(loaded));
      setLoadError('');
    }).catch(() => {
      if (isMounted) setLoadError('Your profile could not be loaded. Try again before editing.');
    }).finally(() => {
      if (isMounted) setIsLoading(false);
    });
    return () => { isMounted = false; };
  }, [username, reloadKey]);

  useEffect(() => {
    if (!isDirty) return;
    const warn = (event: BeforeUnloadEvent) => { event.preventDefault(); event.returnValue = ''; };
    const confirmNavigation = (event: MouseEvent) => {
      if (event.defaultPrevented || event.button !== 0 || event.metaKey || event.ctrlKey || event.shiftKey || event.altKey) return;
      const target = event.target instanceof Element ? event.target.closest('a[href]') : null;
      if (!(target instanceof HTMLAnchorElement) || target.target === '_blank' || target.hasAttribute('download')) return;
      const destination = new URL(target.href, window.location.href);
      if (destination.pathname === window.location.pathname && destination.search === window.location.search) return;
      if (!window.confirm('Leave without saving your profile changes?')) {
        event.preventDefault();
        event.stopPropagation();
      }
    };
    window.addEventListener('beforeunload', warn);
    document.addEventListener('click', confirmNavigation, true);
    return () => {
      window.removeEventListener('beforeunload', warn);
      document.removeEventListener('click', confirmNavigation, true);
    };
  }, [isDirty]);

  const handleFieldChange = <K extends keyof UserProfileDashboard>(field: K, val: UserProfileDashboard[K]) => {
    setProfile((prev) => ({ ...prev, [field]: val }));
  };

  const handleSaveProfile = async () => {
    if (isLoading || loadError || isSaving) return;
    setSaveError('');
    setIsSaving(true);
    try {
      const updated = await updateUserProfile(profile, profile.username);
      const normalized = { ...EMPTY_PROFILE, ...updated, username: profile.username };
      setProfile(normalized);
      setSavedSnapshot(JSON.stringify(normalized));
      toast.success('Profile saved');
    } catch (err) {
      setSaveError('Your changes were not saved. Please try again.');
      toast.error('Your changes were not saved. Please try again.');
      console.error(err);
    } finally {
      setIsSaving(false);
    }
  };

  const [isDraggingOver, setIsDraggingOver] = useState(false);
  const [resumeMode, setResumeMode] = useState<'upload' | 'paste'>('upload');
  const [pastedResumeText, setPastedResumeText] = useState('');
  const [isParsingText, setIsParsingText] = useState(false);

  const applyResumeProfile = (parsed: UserProfileDashboard) => {
    const merged = mergeProfileFromResume(profile, parsed);
    setProfile(merged);
    setSavedSnapshot(JSON.stringify(merged));
    setHasAutoExtracted(true);
  };

  const handleExtractFromExistingResume = async () => {
    if (!profile.resumeText?.trim() || isUploading || isParsingText || isSaving) return;
    setIsParsingText(true);
    const toastId = toast.loading('Extracting links and details from your saved resume…');
    try {
      const res = await parseResumeText(
        profile.resumeText.trim(),
        profile.resumeFileName || 'resume.txt',
        profile.username,
      );
      if (!res.success || !res.profile) throw new Error('Extraction failed');
      applyResumeProfile(res.profile);
      const linkCount = countProfileLinks(res.profile);
      toast.success(
        linkCount > 0
          ? `Extracted ${linkCount} profile link${linkCount === 1 ? '' : 's'} and ${res.extractedSkills.length} skills.`
          : `Checked resume (${res.extractedSkills.length} skills). Re-upload PDF if links are embedded as clickable hyperlinks.`,
        { id: toastId },
      );
    } catch {
      toast.error('Could not extract details from resume text.', { id: toastId });
    } finally {
      setIsParsingText(false);
    }
  };

  const processResumeFile = async (file: File) => {
    if (isUploading || isParsingText || isSaving) return;
    if (!/\.(pdf|txt)$/i.test(file.name) || file.size > 10 * 1024 * 1024) {
      toast.error('Choose a PDF or TXT file no larger than 10 MB.');
      return;
    }
    setIsUploading(true);
    const toastId = toast.loading(`Reading ${file.name}…`);
    try {
      const res = await uploadResumeFile(file, profile.username);
      if (!res.success || !res.profile) throw new Error('Resume extraction failed');
      applyResumeProfile(res.profile);
      const linkCount = countProfileLinks(res.profile);
      toast.success(
        linkCount > 0
          ? `Found ${res.extractedSkills.length} skills and ${linkCount} profile link${linkCount === 1 ? '' : 's'}. Review below.`
          : `Found ${res.extractedSkills.length} skills. Review them below.`,
        { id: toastId }
      );
    } catch (err) {
      toast.error('Resume upload failed.', { id: toastId });
      console.error(err);
    } finally {
      setIsUploading(false);
      if (fileInputRef.current) fileInputRef.current.value = '';
    }
  };

  const handleFileUpload = (event: React.ChangeEvent<HTMLInputElement>) => {
    const file = event.target.files?.[0];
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
    if (isUploading || isParsingText || isSaving) return;
    if (!pastedResumeText.trim()) {
      toast.error('Please paste your resume text first.');
      return;
    }
    setIsParsingText(true);
    const toastId = toast.loading('Reading resume text…');
    try {
      const res = await parseResumeText(pastedResumeText.trim(), 'pasted_resume.txt', profile.username);
      if (!res.success || !res.profile) throw new Error('Resume extraction failed');
      applyResumeProfile(res.profile);
      const linkCount = countProfileLinks(res.profile);
      toast.success(
        linkCount > 0
          ? `Found ${res.extractedSkills.length} skills and ${linkCount} profile link${linkCount === 1 ? '' : 's'}.`
          : `Found ${res.extractedSkills.length} skills. Review them below.`,
        { id: toastId }
      );
    } catch (err) {
      toast.error('Failed to parse resume text.', { id: toastId });
      console.error(err);
    } finally {
      setIsParsingText(false);
    }
  };

  const handleAddSkill = () => {
    const trimmed = newSkillInput.trim();
    if (!trimmed) return;
    if (!profile.resumeSkills.includes(trimmed)) {
      setProfile((prev) => ({
        ...prev,
        resumeSkills: [...prev.resumeSkills, trimmed],
      }));
    }
    setNewSkillInput('');
  };

  const handleRemoveSkill = (skillToRemove: string) => {
    setProfile((prev) => ({
      ...prev,
      resumeSkills: prev.resumeSkills.filter((s) => s !== skillToRemove),
    }));
  };

  const handleCreateProject = () => {
    if (!projTitle.trim()) {
      toast.error('Please specify a project title.');
      return;
    }
    if (projLink.trim() && !/^https?:\/\//i.test(projLink.trim())) {
      toast.error('Use a project link that begins with https:// or http://.');
      return;
    }
    const newProj: BestProject = {
      title: projTitle.trim(),
      skills: projSkills.split(',').map((s) => s.trim()).filter(Boolean),
      link: projLink.trim(),
      description: projDesc.trim(),
    };
    const updated = [...(profile.bestProjects || []), newProj];
    handleFieldChange('bestProjects', updated);
    setProjTitle('');
    setProjSkills('');
    setProjLink('');
    setProjDesc('');
    setShowAddProject(false);
    toast.info('Project added. Save your profile to keep this change.');
  };

  const handleDeleteProject = (idx: number) => {
    const updated = (profile.bestProjects || []).filter((_, i) => i !== idx);
    handleFieldChange('bestProjects', updated);
    toast.info('Project removed. Save your profile to keep this change.');
  };

  if (isLoading || loadError) {
    return (
      <div className="max-w-6xl mx-auto w-full px-4 py-10 space-y-4">
        <h1 className="text-2xl font-semibold">Your profile</h1>
        <p role={loadError ? 'alert' : 'status'} className="text-muted-foreground">{loadError || 'Loading profile…'}</p>
        {loadError && <Button onClick={() => { setIsLoading(true); setLoadError(''); setReloadKey(key => key + 1); }}>Try again</Button>}
      </div>
    );
  }

  return (
    <form onSubmit={event => { event.preventDefault(); void handleSaveProfile(); }} className="max-w-6xl mx-auto px-4 sm:px-6 lg:px-8 py-8 w-full flex-1 space-y-8">
      {/* Header Banner */}
      <div className="flex flex-col sm:flex-row sm:items-center justify-between pb-6 border-b border-border/70 gap-4">
        <div className="flex items-center gap-4">
          <div className="w-12 h-12 rounded-lg bg-secondary shrink-0">
            <div className="w-full h-full rounded-lg flex items-center justify-center font-semibold text-foreground text-xl">
              {(profile.firstName || 'U').charAt(0)}
            </div>
          </div>
          <div>
            <div className="flex flex-wrap items-center gap-2.5">
              <h1 className="text-2xl sm:text-3xl font-semibold tracking-tight text-foreground">
                Your profile
              </h1>

            </div>
            <p className="text-sm font-semibold text-muted-foreground mt-1">
              {[profile.firstName, profile.lastName].filter(Boolean).join(' ') || username}{profile.location ? ` · ${profile.location}` : ''}
            </p>
          </div>
        </div>

        <div className="flex flex-wrap items-center gap-3">
          <Button
            size="sm"
            type="submit"
            disabled={isSaving || isUploading || isParsingText || !isDirty}
            className="rounded-lg bg-primary hover:bg-primary/90 text-primary-foreground font-medium text-xs sm:text-sm h-11 px-5 gap-2 "
          >
            <Save className="w-4 h-4" />
            <span>{isSaving ? 'Saving…' : 'Save profile'}</span>
          </Button>
        </div>
      </div>

      <div role="status" aria-live="polite" className="text-sm text-muted-foreground">{isDirty ? 'You have unsaved changes.' : 'All changes saved.'}</div>
      {saveError && <p role="alert" className="text-sm text-destructive">{saveError}</p>}
      <fieldset aria-busy={isSaving || isUploading || isParsingText} disabled={isSaving || isUploading || isParsingText} className="grid grid-cols-1 lg:grid-cols-12 gap-6 items-start min-w-0">
        {/* Left Column: Personal, Application & Contact Details */}
        <div className="lg:col-span-7 space-y-6">
          {/* Card 1: Personal & Contact Information */}
          <Card className="p-6 sm:p-7 rounded-xl bg-card border-border  space-y-5">
            <div className="flex items-center gap-2.5 pb-2 border-b border-border/50">
              <User className="w-5 h-5 text-primary" />
              <h2 className="text-lg font-medium text-foreground">Personal details</h2>
            </div>

            <div className="grid grid-cols-1 sm:grid-cols-2 gap-4">
              <div className="space-y-1.5">
                <label htmlFor="profile-firstName" className="text-xs sm:text-sm font-medium text-foreground">First Name</label>
                <input
                  id="profile-firstName" name="firstName" autoComplete="given-name"
                  type="text"
                  value={profile.firstName}
                  onChange={(e) => handleFieldChange('firstName', e.target.value)}
                  className="w-full h-11 px-4 text-sm font-medium rounded-lg bg-secondary/40 border border-border focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-ring text-foreground"
                />
              </div>

              <div className="space-y-1.5">
                <label htmlFor="profile-lastName" className="text-xs sm:text-sm font-medium text-foreground">Last Name</label>
                <input
                  id="profile-lastName" name="lastName" autoComplete="family-name"
                  type="text"
                  value={profile.lastName}
                  onChange={(e) => handleFieldChange('lastName', e.target.value)}
                  className="w-full h-11 px-4 text-sm font-medium rounded-lg bg-secondary/40 border border-border focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-ring text-foreground"
                />
              </div>

              <div className="space-y-1.5">
                <label htmlFor="profile-email" className="text-xs sm:text-sm font-medium text-foreground flex items-center gap-1.5">
                  <Mail className="w-4 h-4 text-muted-foreground" />
                  Email Address
                </label>
                <input
                  id="profile-email" name="email" autoComplete="email"
                  type="email"
                  value={profile.email}
                  onChange={(e) => handleFieldChange('email', e.target.value)}
                  className="w-full h-11 px-4 text-sm font-medium rounded-lg bg-secondary/40 border border-border focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-ring text-foreground"
                />
              </div>

              <div className="space-y-1.5">
                <label htmlFor="profile-phone" className="text-xs sm:text-sm font-medium text-foreground flex items-center gap-1.5">
                  <Phone className="w-4 h-4 text-muted-foreground" />
                  Phone Number
                </label>
                <input
                  id="profile-phone" name="phone" autoComplete="tel"
                  type="tel"
                  value={profile.phone}
                  onChange={(e) => handleFieldChange('phone', e.target.value)}
                  className="w-full h-11 px-4 text-sm font-medium rounded-lg bg-secondary/40 border border-border focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-ring text-foreground"
                />
              </div>

              <div className="space-y-1.5">
                <label htmlFor="profile-location" className="text-xs sm:text-sm font-medium text-foreground flex items-center gap-1.5">
                  <MapPin className="w-4 h-4 text-muted-foreground" />
                  Location (City, State / Country)
                </label>
                <input
                  id="profile-location" name="location" autoComplete="address-level2"
                  type="text"
                  value={profile.location}
                  onChange={(e) => handleFieldChange('location', e.target.value)}
                  className="w-full h-11 px-4 text-sm font-medium rounded-lg bg-secondary/40 border border-border focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-ring text-foreground"
                />
              </div>
            </div>
          </Card>

          {/* Card 2: Online Portfolios & Competitive Programming (Requirement 5) */}
          <Card className="p-6 sm:p-7 rounded-xl bg-card border-border  space-y-5">
            <div className="flex items-center gap-2.5 pb-2 border-b border-border/50">
              <Globe className="w-5 h-5 text-primary" />
              <h2 className="text-lg font-medium text-foreground">Links and coding profiles</h2>
            </div>

            <div className="grid grid-cols-1 sm:grid-cols-2 gap-4">
              <div className="space-y-1.5">
                <label htmlFor="profile-linkedinUrl" className="text-xs sm:text-sm font-medium text-foreground flex items-center gap-2">
                  <Link2 className="w-4 h-4 text-blue-500" />
                  LinkedIn Profile
                </label>
                <input
                  id="profile-linkedinUrl" name="linkedinUrl"
                  type="url"
                  value={profile.linkedinUrl || ''}
                  onChange={(e) => handleFieldChange('linkedinUrl', e.target.value)}
                  autoComplete="url" placeholder="https://linkedin.com/in/username"
                  className="w-full h-11 px-4 text-sm font-medium rounded-lg bg-secondary/40 border border-border focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-ring text-foreground"
                />
              </div>

              <div className="space-y-1.5">
                <label htmlFor="profile-githubUrl" className="text-xs sm:text-sm font-medium text-foreground flex items-center gap-2">
                  <Code2 className="w-4 h-4 text-primary" />
                  GitHub Profile
                </label>
                <input
                  id="profile-githubUrl" name="githubUrl"
                  type="url"
                  value={profile.githubUrl || ''}
                  onChange={(e) => handleFieldChange('githubUrl', e.target.value)}
                  placeholder="https://github.com/username"
                  className="w-full h-11 px-4 text-sm font-medium rounded-lg bg-secondary/40 border border-border focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-ring text-foreground"
                />
              </div>

              <div className="space-y-1.5">
                <label htmlFor="profile-portfolioUrl" className="text-xs sm:text-sm font-medium text-foreground flex items-center gap-2">
                  <Globe className="w-4 h-4 text-emerald-500" />
                  Portfolio Website
                </label>
                <input
                  id="profile-portfolioUrl" name="portfolioUrl"
                  type="url"
                  value={profile.portfolioUrl || ''}
                  onChange={(e) => handleFieldChange('portfolioUrl', e.target.value)}
                  placeholder="https://yourportfolio.dev"
                  className="w-full h-11 px-4 text-sm font-medium rounded-lg bg-secondary/40 border border-border focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-ring text-foreground"
                />
              </div>

              <div className="space-y-1.5">
                <label htmlFor="profile-leetcodeUrl" className="text-xs sm:text-sm font-medium text-foreground flex items-center gap-2">
                  <Award className="w-4 h-4 text-amber-500" />
                  LeetCode Profile
                </label>
                <input
                  id="profile-leetcodeUrl" name="leetcodeUrl"
                  type="url"
                  value={profile.leetcodeUrl || ''}
                  onChange={(e) => handleFieldChange('leetcodeUrl', e.target.value)}
                  placeholder="https://leetcode.com/u/handle"
                  className="w-full h-11 px-4 text-sm font-medium rounded-lg bg-secondary/40 border border-border focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-ring text-foreground"
                />
              </div>

              <div className="sm:col-span-2 space-y-1.5">
                <label htmlFor="profile-codeforcesUrl" className="text-xs sm:text-sm font-medium text-foreground flex items-center gap-2">
                  <Award className="w-4 h-4 text-rose-500" />
                  Codeforces Profile
                </label>
                <input
                  id="profile-codeforcesUrl" name="codeforcesUrl"
                  type="url"
                  value={profile.codeforcesUrl || ''}
                  onChange={(e) => handleFieldChange('codeforcesUrl', e.target.value)}
                  placeholder="https://codeforces.com/profile/handle"
                  className="w-full h-11 px-4 text-sm font-medium rounded-lg bg-secondary/40 border border-border focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-ring text-foreground"
                />
              </div>
            </div>
          </Card>

          {/* Card 3: Projects (Requirement 5) */}
          <Card className="p-6 sm:p-7 rounded-xl bg-card border-border  space-y-5">
            <div className="flex items-center justify-between pb-2 border-b border-border/50">
              <div className="flex items-center gap-2.5">
                <FolderGit2 className="w-5 h-5 text-primary" />
                <h2 className="text-lg font-medium text-foreground">Projects</h2>
              </div>
              <Button
                type="button"
                variant="outline"
                size="sm"
                onClick={() => setShowAddProject(!showAddProject)}
                className="text-xs font-medium gap-1 rounded-xl"
              >
                <Plus className="w-3.5 h-3.5" />
                <span>{showAddProject ? 'Close' : 'Add Project'}</span>
              </Button>
            </div>

            {/* Add Project Form Drawer */}
            {showAddProject && (
              <div className="p-4 rounded-lg bg-secondary/40 border border-border space-y-3">
                <h4 className="text-xs font-medium text-foreground uppercase font-mono">
                  New project
                </h4>
                <div className="grid grid-cols-1 sm:grid-cols-2 gap-3">
                  <input
                    type="text"
                    placeholder="Project Title (e.g. Distributed Task Queue)"
                    aria-label="Project title"
                  value={projTitle}
                    onChange={(e) => setProjTitle(e.target.value)}
                    className="h-10 px-3 text-xs sm:text-sm rounded-xl bg-card border border-border text-foreground"
                  />
                  <input
                    type="url"
                    placeholder="Project / Demo Link (GitHub, Vercel)"
                    aria-label="Project link"
                  value={projLink}
                    onChange={(e) => setProjLink(e.target.value)}
                    className="h-10 px-3 text-xs sm:text-sm rounded-xl bg-card border border-border text-foreground"
                  />
                </div>
                <input
                  type="text"
                  placeholder="Tech Stack (comma-separated: Python, Redis, Docker)"
                  aria-label="Project skills"
                  value={projSkills}
                  onChange={(e) => setProjSkills(e.target.value)}
                  className="w-full h-10 px-3 text-xs sm:text-sm rounded-xl bg-card border border-border text-foreground"
                />
                <textarea
                  placeholder="Short description of technical architecture and impact..."
                  aria-label="Project description"
                  value={projDesc}
                  onChange={(e) => setProjDesc(e.target.value)}
                  rows={2}
                  className="w-full p-3 text-xs sm:text-sm rounded-xl bg-card border border-border text-foreground resize-none"
                />
                <div className="flex justify-end gap-2">
                  <Button
                    type="button"
                    variant="ghost"
                    size="sm"
                    onClick={() => setShowAddProject(false)}
                    className="text-xs font-semibold"
                  >
                    Cancel
                  </Button>
                  <Button
                    type="button"
                    size="sm"
                    onClick={handleCreateProject}
                    className="bg-primary hover:bg-primary/90 text-primary-foreground text-xs font-medium"
                  >
                    Save Project
                  </Button>
                </div>
              </div>
            )}

            {/* Existing Projects List */}
            <div className="space-y-3">
              {(profile.bestProjects || []).length === 0 ? (
                <p className="text-xs sm:text-sm text-muted-foreground italic">
                  No projects added yet.
                </p>
              ) : (
                profile.bestProjects?.map((proj, idx) => (
                  <div
                    key={idx}
                    className="p-4 rounded-lg bg-secondary/20 border border-border/80 hover:border-primary/40 transition-colors space-y-2 group"
                  >
                    <div className="flex items-start justify-between gap-3">
                      <div>
                        <h4 className="text-sm font-medium text-foreground flex items-center gap-2">
                          {proj.title}
                          {proj.link && (
                            <a
                              href={proj.link}
                              target="_blank"
                              rel="noreferrer"
                              aria-label={`Open ${proj.title}`}
                              className="text-muted-foreground hover:text-primary"
                            >
                              <ExternalLink className="w-3.5 h-3.5" />
                            </a>
                          )}
                        </h4>
                        <p className="text-xs text-muted-foreground mt-1 leading-relaxed">
                          {proj.description}
                        </p>
                      </div>
                      <button
                        type="button"
                        onClick={() => handleDeleteProject(idx)}
                        className="text-muted-foreground hover:text-destructive p-2 transition-colors"
                        aria-label={`Remove ${proj.title}`}
                      >
                        <Trash2 className="w-4 h-4" />
                      </button>
                    </div>

                    <div className="flex flex-wrap gap-1.5 pt-1">
                      {proj.skills.map((skill) => (
                        <span
                          key={skill}
                          className="px-2 py-0.5 rounded-md text-xs font-medium bg-accent text-accent-foreground border border-primary/20"
                        >
                          {skill}
                        </span>
                      ))}
                    </div>
                  </div>
                ))
              )}
            </div>
          </Card>

          {/* Card 4: ATS Application Compliance & Authorization (Requirement 5) */}
          <Card className="p-6 sm:p-7 rounded-xl bg-card border-border  space-y-5">
            <div className="flex items-center gap-2.5 pb-2 border-b border-border/50">
              <Shield className="w-5 h-5 text-primary" />
              <h2 className="text-lg font-medium text-foreground">Work authorization (optional)</h2>
            </div>

            <div className="grid grid-cols-1 sm:grid-cols-2 gap-4">
              <div className="space-y-1.5">
                <label htmlFor="profile-citizenship" className="text-xs sm:text-sm font-medium text-foreground">Primary Citizenship</label>
                <input
                  id="profile-citizenship" name="citizenship"
                  type="text"
                  value={profile.citizenship || ''}
                  onChange={(e) => handleFieldChange('citizenship', e.target.value)}
                  placeholder="e.g. US Citizen, Indian, Canadian"
                  className="w-full h-11 px-4 text-sm font-medium rounded-lg bg-secondary/40 border border-border focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-ring text-foreground"
                />
              </div>

              <div className="space-y-1.5">
                <label htmlFor="profile-workAuthorization" className="text-xs sm:text-sm font-medium text-foreground">Work Authorization</label>
                <input
                  id="profile-workAuthorization" name="workAuthorization"
                  type="text"
                  value={profile.workAuthorization || ''}
                  onChange={(e) => handleFieldChange('workAuthorization', e.target.value)}
                  placeholder="e.g. Authorized to work for any employer"
                  className="w-full h-11 px-4 text-sm font-medium rounded-lg bg-secondary/40 border border-border focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-ring text-foreground"
                />
              </div>

              <div className="space-y-1.5">
                <label htmlFor="profile-visaSponsorship" className="text-xs sm:text-sm font-medium text-foreground">Visa Sponsorship Requirement</label>
                <select
                  id="profile-visaSponsorship" name="visaSponsorship"
                  value={profile.visaSponsorship || ''}
                  onChange={(e) => handleFieldChange('visaSponsorship', e.target.value)}
                  className="w-full h-11 px-4 text-sm font-medium rounded-lg bg-secondary/40 border border-border focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-ring text-foreground"
                >
                  <option value="">Not provided</option>
                  <option value="No" className="bg-card text-foreground">No, I do not require sponsorship</option>
                  <option value="Yes" className="bg-card text-foreground">Yes, I will require sponsorship now or in the future</option>
                </select>
              </div>

              <div className="space-y-1.5">
                <label htmlFor="profile-governmentEmployee" className="text-xs sm:text-sm font-medium text-foreground">Government Employee History</label>
                <select
                  id="profile-governmentEmployee" name="governmentEmployee"
                  value={profile.governmentEmployee || ''}
                  onChange={(e) => handleFieldChange('governmentEmployee', e.target.value)}
                  className="w-full h-11 px-4 text-sm font-medium rounded-lg bg-secondary/40 border border-border focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-ring text-foreground"
                >
                  <option value="">Not provided</option>
                  <option value="No" className="bg-card text-foreground">No, never a government employee</option>
                  <option value="Yes" className="bg-card text-foreground">Yes, currently or previously a public employee</option>
                </select>
              </div>

              <div className="sm:col-span-2 space-y-1.5">
                <label htmlFor="profile-militaryVeteranStatus" className="text-xs sm:text-sm font-medium text-foreground">Protected Veteran / Military Service</label>
                <select
                  id="profile-militaryVeteranStatus" name="militaryVeteranStatus"
                  value={profile.militaryVeteranStatus || ''}
                  onChange={(e) => handleFieldChange('militaryVeteranStatus', e.target.value)}
                  className="w-full h-11 px-4 text-sm font-medium rounded-lg bg-secondary/40 border border-border focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-ring text-foreground"
                >
                  <option value="">Not provided</option>
                  <option value="I am not a protected veteran" className="bg-card text-foreground">I am not a protected veteran</option>
                  <option value="I identify as one or more classifications of protected veteran" className="bg-card text-foreground">I identify as one or more classifications of protected veteran</option>
                  <option value="I do not wish to self-identify" className="bg-card text-foreground">I do not wish to self-identify</option>
                </select>
              </div>
            </div>
          </Card>

        </div>

        {/* Right Column: Resume Upload & Extracted Skills */}
        <div className="lg:col-span-5 space-y-6">
          {/* Card: Resume Upload & Skills Parser (Requirements 2, 5, 6, 7) */}
          <Card className="p-6 sm:p-7 rounded-xl bg-card border-border  space-y-5">
            <div className="flex items-center justify-between pb-2 border-b border-border/50">
              <div className="flex items-center gap-2.5">
                <FileText className="w-5 h-5 text-primary" />
                <h2 className="text-lg font-medium text-foreground">Resume and skills</h2>
              </div>
              <Badge variant="outline" className="text-xs bg-accent text-accent-foreground border-primary/20 font-medium">
                Optional
              </Badge>
            </div>

            <p className="text-xs sm:text-sm font-medium text-muted-foreground leading-relaxed">
              Upload a PDF or TXT resume to identify skills for job matching. Review the extracted skills and add or remove any that need correcting.
            </p>

            {/* Mode Switcher: Upload file vs Paste Text */}
            <div className="flex items-center gap-2 p-1 bg-secondary/60 rounded-lg border border-border/80">
              <button
                type="button"
                onClick={() => setResumeMode('upload')}
                className={`flex-1 py-1.5 px-3 rounded-xl text-xs font-medium transition-colors ${
                  resumeMode === 'upload'
                    ? 'bg-card text-foreground '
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
                    ? 'bg-card text-foreground '
                    : 'text-muted-foreground hover:text-foreground'
                }`}
              >
                Paste text
              </button>
            </div>

            {resumeMode === 'upload' ? (
              <div>
                {/* Input OUTSIDE the label to prevent double-activation event bubbling */}
                <input
                  id="profile-resume-upload-input"
                  ref={fileInputRef}
                  type="file"
                  accept=".pdf,.txt"
                  onChange={handleFileUpload}
                  onClick={(e) => e.stopPropagation()}
                  className="sr-only"
                />

                <label
                  htmlFor="profile-resume-upload-input"
                  onDragOver={handleDragOver}
                  onDragEnter={handleDragOver}
                  onDragLeave={handleDragLeave}
                  onDrop={handleDrop}
                  className={`border-2 border-dashed ${
                    isDraggingOver
                      ? 'border-primary bg-primary/15'
                      : 'border-primary/40 hover:border-primary bg-primary/5 hover:bg-primary/10'
                  } rounded-xl p-6 text-center cursor-pointer transition-colors space-y-3 group block`}
                >
                  <div className="w-14 h-14 mx-auto rounded-lg bg-primary/10 border border-primary/20 flex items-center justify-center text-primary">
                    <UploadCloud className="w-7 h-7" />
                  </div>
                  <div>
                    <p className="text-sm font-medium text-foreground">
                      {isUploading
                        ? 'Reading resume…'
                        : isDraggingOver
                        ? 'Drop your resume here'
                        : 'Choose a file or drag it here'}
                    </p>
                    <p className="text-xs font-semibold text-muted-foreground mt-1">
                      PDF or TXT, up to 10 MB
                    </p>
                  </div>
                  {profile.resumeFileName && (
                    <div className="inline-flex items-center gap-2 px-3 py-1.5 rounded-xl bg-card border border-border text-xs font-medium text-foreground ">
                      <FileText className="w-3.5 h-3.5 text-primary" />
                      <span className="break-all">Current: {profile.resumeFileName}</span>
                    </div>
                  )}
                </label>
                {profile.resumeText && (
                  <div className="mt-2 flex items-center justify-between gap-2">
                    <span className="text-xs text-muted-foreground">
                      {hasAutoExtracted ? 'Profile details & links synced from resume' : 'Auto-fill blank links & GitHub projects from resume'}
                    </span>
                    <Button
                      type="button"
                      variant="ghost"
                      size="sm"
                      disabled={isParsingText || isUploading}
                      onClick={handleExtractFromExistingResume}
                      className="text-xs h-8 px-2.5"
                    >
                      {isParsingText ? 'Extracting…' : 'Extract links'}
                    </Button>
                  </div>
                )}
              </div>
            ) : (
              <div className="space-y-3">
                <textarea
                  id="profile-resume-text" name="resumeText" aria-label="Resume text"
                  value={pastedResumeText}
                  onChange={(e) => setPastedResumeText(e.target.value)}
                  placeholder="Paste your resume content, plain text, or markdown here..."
                  rows={6}
                  className="w-full p-3.5 text-xs sm:text-sm font-mono rounded-lg bg-secondary/30 border border-border focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-ring text-foreground resize-y"
                />
                <Button
                  type="button"
                  onClick={handleParsePastedText}
                  disabled={isParsingText || !pastedResumeText.trim()}
                  className="w-full rounded-xl bg-primary hover:bg-primary/90 text-primary-foreground font-medium text-xs h-10 gap-2"
                >

                  <span>{isParsingText ? 'Reading text…' : 'Extract skills'}</span>
                </Button>
              </div>
            )}

            {/* Extracted Skills List */}
            <div className="space-y-3 pt-2">
              <div className="flex items-center justify-between">
                <label className="text-sm font-medium text-foreground flex items-center gap-1.5">

                  Skills ({profile.resumeSkills.length})
                </label>
                <span className="text-xs font-semibold text-muted-foreground">
                  Used for skill matching
                </span>
              </div>

              {profile.resumeSkills.length === 0 && <p className="text-sm text-muted-foreground">No skills added yet. Upload a resume or add skills below.</p>}
              <div className="flex flex-wrap gap-2">
                {profile.resumeSkills.map((skill) => (
                  <span
                    key={skill}
                    className="inline-flex items-center gap-1.5 px-3 py-1.5 rounded-xl bg-accent text-accent-foreground border border-primary/20 text-xs sm:text-sm font-medium"
                  >
                    <span>{skill}</span>
                    <button
                      type="button"
                      onClick={() => handleRemoveSkill(skill)}
                      aria-label={`Remove ${skill}`}
                      className="text-accent-foreground/70 hover:text-accent-foreground transition-colors"
                    >
                      <X className="w-3.5 h-3.5" />
                    </button>
                  </span>
                ))}
              </div>

              {/* Add Custom Skill Input */}
              <div className="flex items-center gap-2 pt-2">
                <input
                  type="text"
                  placeholder="Add custom skill (e.g. C++, Rust)..."
                  name="newSkill" aria-label="Add a skill"
                  value={newSkillInput}
                  onChange={(e) => setNewSkillInput(e.target.value)}
                  onKeyDown={(e) => {
                    if (e.key === 'Enter') {
                      e.preventDefault();
                      handleAddSkill();
                    }
                  }}
                  className="flex-1 h-10 px-3.5 text-xs sm:text-sm rounded-xl bg-secondary/50 border border-border focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-ring text-foreground"
                />
                <Button
                  type="button"
                  size="sm"
                  onClick={handleAddSkill}
                  aria-label="Add skill"
                  className="h-10 px-3.5 rounded-xl bg-secondary hover:bg-secondary/80 text-foreground font-medium text-xs"
                >
                  <Plus className="w-4 h-4" />
                </Button>
              </div>
            </div>
          </Card>

          {/* Card: Return to Dashboard Callout */}
          <Card className="p-6 rounded-xl bg-card border-border  space-y-4">
            <h3 className="text-base font-medium text-foreground flex items-center gap-2">

              Ready to explore matching jobs?
            </h3>
            <p className="text-xs sm:text-sm text-muted-foreground font-medium leading-relaxed">
              Save any changes before browsing jobs. You can use your resume skills to adjust the results.
            </p>
            <Button
              type="button"
              onClick={() => { if (!isDirty || window.confirm('Leave without saving your profile changes?')) router.push('/explore'); }}
              className="w-full rounded-lg bg-primary hover:bg-primary/90 text-primary-foreground font-medium text-sm h-11 gap-2 "
            >
              <span>Browse jobs</span>
              <ArrowRight className="w-4 h-4" />
            </Button>
          </Card>
        </div>
      </fieldset>
    </form>
  );
}
