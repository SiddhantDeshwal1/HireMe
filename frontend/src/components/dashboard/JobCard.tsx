'use client';

import React from 'react';
import Link from 'next/link';
import { motion } from 'framer-motion';
import {
  Building2,
  MapPin,
  Clock,
  Sparkles,
  Bookmark,
  ArrowRight,
  Flame,
  Zap,
  Check,
  Briefcase,
} from 'lucide-react';
import { JobPosting } from '@/types/job';
import { usePreferences } from '@/context/PreferencesContext';
import { Card } from '@/components/ui/card';
import { getCompanyLogo, getCanonicalCompanyName } from '@/lib/companyLogo';
import { formatExperienceRange, formatWorkArrangement, formatEmploymentType } from '@/lib/experience';
import { formatSalary } from '@/lib/currency';

interface JobCardProps {
  job: JobPosting;
  viewMode?: 'gallery' | 'list';
  onSelect?: (job: JobPosting) => void;
}

export function JobCard({ job, viewMode = 'list' }: JobCardProps) {
  const { isJobSaved, toggleSaveJob, currency } = usePreferences();
  const saved = isJobSaved(job.id);

  // Formatted Salary
  const salaryDisplay = formatSalary(job.salary, currency);

  // Format posted date into relative time ("2 days ago", "Just now") + exact date ("Oct 3, 2026")
  const formattedPostedTime = () => {
    if (!job.postedAt) return null;
    const postedDate = new Date(job.postedAt);
    if (isNaN(postedDate.getTime())) return null;

    const now = new Date();
    const diffHours = (now.getTime() - postedDate.getTime()) / (1000 * 60 * 60);

    let relative = 'Just now';
    if (diffHours >= 48) {
      const days = Math.floor(diffHours / 24);
      relative = `${days} days ago`;
    } else if (diffHours >= 24) {
      relative = '1 day ago';
    } else if (diffHours >= 2) {
      relative = `${Math.floor(diffHours)} hours ago`;
    } else if (diffHours >= 1) {
      relative = '1 hour ago';
    }

    const dateFormatted = postedDate.toLocaleDateString('en-US', {
      month: 'short',
      day: 'numeric',
      year: 'numeric',
    });

    return { relative, dateFormatted };
  };

  const postedInfo = formattedPostedTime();
  const compLogo = getCompanyLogo(job.company.name, job.company.domain, job.company.logoUrl);
  const canonicalName = getCanonicalCompanyName(job.company.name, job.company.domain);
  const matchedSkillsSet = new Set((job.matchedResumeSkills || []).map((s) => s.toLowerCase()));

  // Resume Match Badge Styling (Requirement 7)
  const renderResumeMatchBadge = () => {
    if (!job.resumeMatchLevel || job.resumeMatchLevel === 'Standard') return null;

    if (job.resumeMatchLevel === 'Strong Match') {
      return (
        <span className="inline-flex items-center gap-1.5 px-3 py-1 rounded-full bg-gradient-to-r from-emerald-500/15 to-emerald-600/20 text-emerald-700 dark:text-emerald-300 border border-emerald-500/40 text-xs sm:text-sm font-bold shadow-xs">
          <Flame className="w-4 h-4 text-emerald-500 fill-emerald-500" />
          Strong Match
        </span>
      );
    }
    if (job.resumeMatchLevel === 'Good Match') {
      return (
        <span className="inline-flex items-center gap-1.5 px-3 py-1 rounded-full bg-gradient-to-r from-violet-500/15 to-indigo-600/20 text-violet-700 dark:text-violet-300 border border-violet-500/40 text-xs sm:text-sm font-bold shadow-xs">
          <Sparkles className="w-4 h-4 text-violet-500" />
          Good Match
        </span>
      );
    }
    if (job.resumeMatchLevel === 'Moderate Match') {
      return (
        <span className="inline-flex items-center gap-1.5 px-3 py-1 rounded-full bg-amber-500/15 text-amber-700 dark:text-amber-300 border border-amber-500/40 text-xs sm:text-sm font-bold shadow-xs">
          <Zap className="w-4 h-4 text-amber-500" />
          Moderate Match
        </span>
      );
    }
    return null;
  };

  if (viewMode === 'gallery') {
    return (
      <Link href={`/jobs/${job.id}`} className="block group h-full">
        <motion.div
          layout
          initial={{ opacity: 0, y: 10 }}
          animate={{ opacity: 1, y: 0 }}
          exit={{ opacity: 0, scale: 0.98 }}
          whileHover={{ y: -4, transition: { duration: 0.2, ease: 'easeOut' } }}
          transition={{ duration: 0.2 }}
          className="h-full"
        >
          <Card className="p-5 bg-card hover:bg-card/95 border-border/80 hover:border-violet-500/50 transition-all rounded-3xl shadow-sm hover:shadow-xl hover:shadow-violet-500/5 relative overflow-hidden flex flex-col justify-between h-full gap-4">
            {/* Top Indicator */}
            <div className="absolute top-0 inset-x-0 h-1 bg-gradient-to-r from-transparent via-violet-500/0 group-hover:via-violet-500/80 to-transparent transition-all" />

            {/* Header: Company & Bookmark & Match Badge */}
            <div className="space-y-3">
              <div className="flex items-start justify-between gap-3">
                <div className="flex items-center gap-3 min-w-0">
                  <div className="w-12 h-12 rounded-2xl bg-white border border-border/60 flex items-center justify-center p-2 shrink-0 shadow-2xs overflow-hidden group-hover:scale-105 transition-transform">
                    {/* eslint-disable-next-line @next/next/no-img-element */}
                    <img
                      src={compLogo}
                      alt={canonicalName}
                      className="w-full h-full object-contain"
                      onError={(e) => {
                        const target = e.currentTarget;
                        if (target.src.endsWith('.png')) {
                          target.src = target.src.replace(/\.png$/, '.svg');
                        } else {
                          target.style.display = 'none';
                          if (target.parentElement) {
                            target.parentElement.innerHTML = `<span class="text-xl font-black text-violet-600">${canonicalName.charAt(0)}</span>`;
                          }
                        }
                      }}
                    />
                  </div>
                  <div className="min-w-0">
                    <span className="font-extrabold text-foreground text-sm flex items-center gap-1.5 truncate">
                      {canonicalName}
                    </span>
                    <span className="text-xs text-muted-foreground flex items-center gap-1 truncate font-medium">
                      <MapPin className="w-3 h-3 shrink-0 text-muted-foreground" />
                      {job.workSetup === 'remote'
                        ? 'Remote'
                        : job.location.city
                          ? `${job.location.city}, ${job.location.country}`
                          : job.location.country}
                    </span>
                  </div>
                </div>

                <div className="flex items-center gap-1.5 shrink-0">
                  <button
                    type="button"
                    onClick={(e) => {
                      e.preventDefault();
                      e.stopPropagation();
                      toggleSaveJob(job.id);
                    }}
                    className={`p-2 rounded-xl border transition-all cursor-pointer ${
                      saved
                        ? 'bg-violet-600/15 text-violet-600 border-violet-500/50 shadow-xs'
                        : 'bg-card text-muted-foreground border-border hover:text-foreground hover:border-violet-400'
                    }`}
                    title={saved ? 'Remove bookmark' : 'Bookmark job'}
                  >
                    <Bookmark className={`w-4 h-4 ${saved ? 'fill-violet-600 text-violet-600' : ''}`} />
                  </button>
                </div>
              </div>

              {/* Title & Resume Badge */}
              <div className="space-y-1.5">
                <h3 className="text-base sm:text-lg font-black text-foreground group-hover:text-violet-600 dark:group-hover:text-violet-400 transition-colors line-clamp-2 leading-snug">
                  {job.title}
                </h3>
                {renderResumeMatchBadge()}
              </div>

              {/* Tags Row */}
              <div className="flex flex-wrap items-center gap-1.5 text-xs font-semibold">
                <span className="px-2 py-0.5 rounded-lg bg-secondary text-foreground text-[11px] font-bold">
                  {formatWorkArrangement(job.workSetup)}
                </span>
                <span className="px-2 py-0.5 rounded-lg bg-secondary text-foreground text-[11px] font-bold">
                  {formatEmploymentType(job.jobType)}
                </span>
                <span className="px-2 py-0.5 rounded-lg bg-secondary text-foreground text-[11px] font-bold flex items-center gap-1">
                  <Briefcase className="w-3 h-3 text-muted-foreground" />
                  <span>{formatExperienceRange(job)}</span>
                </span>
                {(job.studentEligible || job.studentFriendly) && (
                  <span className="px-2 py-0.5 rounded-lg bg-indigo-500/15 text-indigo-700 dark:text-indigo-300 border border-indigo-500/30 text-[11px] font-bold">
                    🎓 {job.studentEligible ? 'Student' : 'Early Career'}
                  </span>
                )}
              </div>

              {/* Salary Display: NEVER assume anything if not disclosed */}
              <div className="pt-1">
                {salaryDisplay ? (
                  <span className="text-base font-mono font-black text-emerald-600 dark:text-emerald-400 tracking-tight">
                    {salaryDisplay}
                  </span>
                ) : (
                  <span className="text-xs text-muted-foreground/60 italic font-medium">
                    Salary undisclosed
                  </span>
                )}
              </div>
            </div>

            {/* Footer: Skills & View CTA */}
            <div className="pt-3 border-t border-border/60 space-y-2.5">
              <div className="flex flex-wrap items-center gap-1">
                {job.skills.slice(0, 3).map((skill) => {
                  const isMatched = matchedSkillsSet.has(skill.toLowerCase());
                  return (
                    <span
                      key={skill}
                      className={`text-[11px] font-semibold px-2 py-0.5 rounded-lg transition-all ${
                        isMatched
                          ? 'bg-emerald-500/15 text-emerald-700 dark:text-emerald-300 border border-emerald-500/30'
                          : 'bg-secondary/70 text-foreground'
                      }`}
                    >
                      {skill}
                    </span>
                  );
                })}
                {job.skills.length > 3 && (
                  <span className="text-[11px] text-muted-foreground font-semibold px-1">
                    +{job.skills.length - 3}
                  </span>
                )}
              </div>

              <div className="flex items-center justify-between text-xs text-muted-foreground pt-1">
                {postedInfo ? (
                  <span className="flex items-center gap-1">
                    <Clock className="w-3 h-3 text-violet-500" />
                    <span>{postedInfo.relative}</span>
                  </span>
                ) : (
                  <span />
                )}
                <span className="text-xs font-bold text-violet-600 dark:text-violet-400 flex items-center gap-1 group-hover:translate-x-1 transition-transform">
                  <span>Details</span>
                  <ArrowRight className="w-3.5 h-3.5" />
                </span>
              </div>
            </div>
          </Card>
        </motion.div>
      </Link>
    );
  }

  return (
    <Link href={`/jobs/${job.id}`} className="block group">
      <motion.div
        layout
        initial={{ opacity: 0, y: 10 }}
        animate={{ opacity: 1, y: 0 }}
        exit={{ opacity: 0, scale: 0.98 }}
        whileHover={{ y: -3, transition: { duration: 0.2, ease: 'easeOut' } }}
        transition={{ duration: 0.2 }}
      >
        <Card className="p-6 sm:p-7 bg-card hover:bg-card/95 border-border/80 hover:border-violet-500/50 transition-all rounded-3xl shadow-sm hover:shadow-xl hover:shadow-violet-500/5 relative overflow-hidden">
          {/* Subtle top indicator on hover */}
          <div className="absolute top-0 inset-x-0 h-1.5 bg-gradient-to-r from-transparent via-violet-500/0 group-hover:via-violet-500/70 to-transparent transition-all" />

          <div className="flex flex-col sm:flex-row sm:items-start justify-between gap-5">
            {/* Left Info */}
            <div className="flex items-start gap-4 flex-1 min-w-0">
              {/* Company Logo Image */}
              <div className="w-16 h-16 rounded-2xl bg-white border border-border/60 flex items-center justify-center p-2.5 shrink-0 shadow-xs overflow-hidden group-hover:scale-105 transition-transform">
                <img
                  src={compLogo}
                  alt={canonicalName}
                  className="w-full h-full object-contain"
                  onError={(e) => {
                    const target = e.currentTarget;
                    if (target.src.endsWith('.png')) {
                      target.src = target.src.replace(/\.png$/, '.svg');
                    } else {
                      target.style.display = 'none';
                      if (target.parentElement) {
                        target.parentElement.innerHTML = `<span class="text-2xl font-black text-violet-600">${canonicalName.charAt(0)}</span>`;
                      }
                    }
                  }}
                />
              </div>

              <div className="flex-1 min-w-0 space-y-2">
                {/* Title & Badges */}
                <div className="flex flex-wrap items-center gap-2">
                  <h3 className="text-xl sm:text-2xl font-black text-foreground group-hover:text-violet-600 dark:group-hover:text-violet-400 transition-colors tracking-tight leading-snug">
                    {job.title}
                  </h3>

                  {renderResumeMatchBadge()}
                </div>

                {/* Company & Core Keywords (Requirement 4) */}
                <div className="flex flex-wrap items-center gap-x-4 gap-y-2 text-sm sm:text-base text-muted-foreground font-semibold">
                  <span className="font-extrabold text-foreground flex items-center gap-1.5">
                    <Building2 className="w-4 h-4 text-violet-500" />
                    {canonicalName}
                  </span>

                  <span className="flex items-center gap-1.5 font-medium">
                    <MapPin className="w-4 h-4 text-muted-foreground" />
                    {job.workSetup === 'remote' ? '100% Remote' : (job.location.city ? `${job.location.city}, ${job.location.country}` : job.location.country)}
                  </span>

                  <span className="px-2.5 py-1 rounded-xl bg-secondary text-xs sm:text-sm font-bold text-foreground">
                    {formatWorkArrangement(job.workSetup)}
                  </span>

                  <span className="px-2.5 py-1 rounded-xl bg-secondary text-xs sm:text-sm font-bold text-foreground">
                    {formatEmploymentType(job.jobType)}
                  </span>

                  <span className="px-2.5 py-1 rounded-xl bg-secondary text-xs sm:text-sm font-bold text-foreground flex items-center gap-1.5" title={`Experience: ${formatExperienceRange(job)}`}>
                    <Briefcase className="w-3.5 h-3.5 text-muted-foreground shrink-0" />
                    <span>{formatExperienceRange(job)}</span>
                  </span>

                  {(job.studentEligible || job.studentFriendly) && (
                    <span className="px-2.5 py-1 rounded-xl bg-indigo-500/15 text-indigo-700 dark:text-indigo-300 border border-indigo-500/30 text-xs sm:text-sm font-bold flex items-center gap-1.5 shadow-xs">
                      {job.studentEligible ? '🎓 Student Eligible' : '🎓 Early Career'}
                    </span>
                  )}

                  {postedInfo && (
                    <span className="flex items-center gap-1.5 text-xs sm:text-sm font-medium text-muted-foreground">
                      <Clock className="w-3.5 h-3.5 text-violet-500 shrink-0" />
                      <span>{postedInfo.relative}</span>
                      <span className="opacity-40">•</span>
                      <span>{postedInfo.dateFormatted}</span>
                    </span>
                  )}
                </div>
              </div>
            </div>

            {/* Right: Bookmark & Salary */}
            <div className="flex sm:flex-col items-center sm:items-end justify-between sm:justify-start gap-3 shrink-0">
              <div className="flex items-center gap-2">
                {/* Match Score from profile algorithm if present */}
                {job.matchScore !== undefined && job.matchScore > 0 && (
                  <div className="inline-flex items-center gap-1.5 px-3 py-1 rounded-full bg-violet-500/15 text-violet-700 dark:text-violet-300 border border-violet-500/30 text-xs sm:text-sm font-mono font-bold shadow-xs">
                    <Sparkles className="w-3.5 h-3.5 text-violet-500" />
                    {job.matchScore}% Match
                  </div>
                )}

                {/* Bookmark Toggle */}
                <button
                  type="button"
                  onClick={(e) => {
                    e.preventDefault();
                    e.stopPropagation();
                    toggleSaveJob(job.id);
                  }}
                  className={`p-2.5 rounded-2xl border transition-all cursor-pointer ${
                    saved
                      ? 'bg-violet-600/15 text-violet-600 border-violet-500/50 shadow-sm'
                      : 'bg-card text-muted-foreground border-border hover:text-foreground hover:border-violet-400'
                  }`}
                  title={saved ? 'Remove bookmark' : 'Bookmark job'}
                >
                  <Bookmark className={`w-5 h-5 ${saved ? 'fill-violet-600 text-violet-600' : ''}`} />
                </button>
              </div>

              {/* Salary Badge */}
              {salaryDisplay && (
                <div className="pt-1">
                  <span className="text-base sm:text-lg font-mono font-black text-emerald-600 dark:text-emerald-400 tracking-tight">
                    {salaryDisplay}
                  </span>
                </div>
              )}
            </div>
          </div>

          {/* Bottom Skills & View CTA Row (Requirement 4: Technical Skills) */}
          <div className="mt-5 pt-4 border-t border-border/60 flex flex-col sm:flex-row sm:items-center justify-between gap-3">
            <div className="flex flex-wrap items-center gap-2">
              <span className="text-xs font-bold text-muted-foreground uppercase tracking-wider mr-1">
                Required Skills:
              </span>
              {job.skills.map((skill) => {
                const isMatched = matchedSkillsSet.has(skill.toLowerCase());
                return (
                  <span
                    key={skill}
                    className={`text-xs sm:text-sm font-semibold px-3 py-1 rounded-xl transition-all ${
                      isMatched
                        ? 'bg-emerald-500/15 text-emerald-700 dark:text-emerald-300 border border-emerald-500/40 shadow-xs'
                        : 'bg-secondary text-foreground group-hover:border-border/80'
                    }`}
                  >
                    {isMatched && <Check className="w-3 h-3 mr-1 inline-block shrink-0 stroke-[2.5]" />}
                    {skill}
                  </span>
                );
              })}
              {job.skills.length === 0 && (
                <span className="text-xs sm:text-sm text-muted-foreground italic">
                  Software Engineering & Problem Solving
                </span>
              )}
            </div>

            <span className="text-xs sm:text-sm font-extrabold text-violet-600 dark:text-violet-400 flex items-center gap-1.5 group-hover:translate-x-1.5 transition-transform shrink-0 self-end sm:self-auto">
              <span>View Full Details</span>
              <ArrowRight className="w-4 h-4" />
            </span>
          </div>
        </Card>
      </motion.div>
    </Link>
  );
}
