'use client';

import React, { useState, useRef, useEffect } from 'react';
import { Search, MapPin, ChevronDown, X, Bookmark, GraduationCap, Building2 } from 'lucide-react';
import Link from 'next/link';
import { JobFilters, WorkSetup, JobType, CompanyOption } from '@/types/job';
import { fetchCompanies } from '@/lib/api';

interface SearchSubHeaderProps {
  filters: JobFilters;
  onFilterChange: (partial: Partial<JobFilters>) => void;
  onReset: () => void;
}

const WORK_SETUPS: { label: string; value: WorkSetup }[] = [
  { label: 'Remote', value: 'remote' },
  { label: 'Hybrid', value: 'hybrid' },
  { label: 'Onsite', value: 'on-site' },
];

const JOB_TYPES: { label: string; value: JobType }[] = [
  { label: 'Full-time', value: 'full-time' },
  { label: 'Part-time', value: 'part-time' },
  { label: 'Intern', value: 'internship' },
  { label: 'Contract', value: 'contract' },
];

const DATE_OPTIONS = [
  { label: 'Any time', value: 'all' },
  { label: 'Past 24 hours', value: '24h' },
  { label: 'Past 7 days', value: '7d' },
  { label: 'Past 30 days', value: '30d' },
];

const EXPERIENCE_OPTIONS = [
  { label: 'Any', min: 0, max: 15 },
  { label: 'Fresher (0-1 yr)', min: 0, max: 1 },
  { label: 'Junior (1-3 yr)', min: 1, max: 3 },
  { label: 'Mid (3-5 yr)', min: 3, max: 5 },
  { label: 'Senior (5+ yr)', min: 5, max: 15 },
];

const SALARY_OPTIONS = [
  { label: 'Any', value: 0 },
  { label: '$50k+', value: 50000 },
  { label: '$80k+', value: 80000 },
  { label: '$100k+', value: 100000 },
  { label: '$150k+', value: 150000 },
];

const SORT_OPTIONS = [
  { label: 'Relevance', value: 'relevant' },
  { label: 'Newest', value: 'date' },
  { label: 'Highest Salary', value: 'salary' },
];

function DropdownFilter({
  label,
  active,
  children,
}: {
  label: string;
  active?: boolean;
  children: React.ReactNode;
}) {
  const [open, setOpen] = useState(false);
  const ref = useRef<HTMLDivElement>(null);

  useEffect(() => {
    function onClickOutside(e: MouseEvent) {
      if (ref.current && !ref.current.contains(e.target as Node)) setOpen(false);
    }
    document.addEventListener('mousedown', onClickOutside);
    return () => document.removeEventListener('mousedown', onClickOutside);
  }, []);

  return (
    <div className="relative" ref={ref}>
      <button
        type="button"
        onClick={() => setOpen((v) => !v)}
        className={`inline-flex items-center gap-1.5 px-3 py-1.5 rounded-lg border text-sm font-medium transition-colors whitespace-nowrap ${
          active
            ? 'border-navy-500 bg-navy-50 dark:bg-navy-950/30 text-navy-700 dark:text-navy-300'
            : 'border-border text-muted-foreground hover:text-foreground hover:bg-secondary/70 bg-background'
        }`}
      >
        <span>{label}</span>
        {active && <span className="w-1.5 h-1.5 rounded-full bg-navy-600 shrink-0" />}
        <ChevronDown className="w-3.5 h-3.5 shrink-0" />
      </button>

      {open && (
        <div className="absolute top-full left-0 mt-1.5 z-30 min-w-[160px] bg-card border border-border rounded-xl shadow-lg p-1.5">
          {children}
        </div>
      )}
    </div>
  );
}

function CompanyDropdownFilter({
  selected,
  onChange,
}: {
  selected: string[];
  onChange: (orgs: string[]) => void;
}) {
  const [open, setOpen] = useState(false);
  const [search, setSearch] = useState('');
  const [companies, setCompanies] = useState<CompanyOption[]>([]);
  const ref = useRef<HTMLDivElement>(null);

  useEffect(() => {
    fetchCompanies().then(setCompanies).catch(() => {});
  }, []);

  useEffect(() => {
    function onClickOutside(e: MouseEvent) {
      if (ref.current && !ref.current.contains(e.target as Node)) setOpen(false);
    }
    document.addEventListener('mousedown', onClickOutside);
    return () => document.removeEventListener('mousedown', onClickOutside);
  }, []);

  const filtered = companies.filter(c =>
    c.name.toLowerCase().includes(search.toLowerCase())
  );

  const toggle = (name: string) => {
    const next = selected.includes(name)
      ? selected.filter(s => s !== name)
      : [...selected, name];
    onChange(next);
  };

  const label = selected.length === 0
    ? 'Company'
    : selected.length === 1
      ? selected[0]
      : `${selected.length} companies`;

  return (
    <div className="relative" ref={ref}>
      <button
        type="button"
        onClick={() => setOpen(v => !v)}
        className={`inline-flex items-center gap-1.5 px-3 py-1.5 rounded-lg border text-sm font-medium transition-colors whitespace-nowrap ${
          selected.length > 0
            ? 'border-navy-500 bg-navy-50 dark:bg-navy-950/30 text-navy-700 dark:text-navy-300'
            : 'border-border text-muted-foreground hover:text-foreground hover:bg-secondary/70 bg-background'
        }`}
      >
        <Building2 className="w-3.5 h-3.5 shrink-0" />
        <span>{label}</span>
        {selected.length > 0 && <span className="w-1.5 h-1.5 rounded-full bg-navy-600 shrink-0" />}
        <ChevronDown className="w-3.5 h-3.5 shrink-0" />
      </button>

      {open && (
        <div className="absolute top-full left-0 mt-1.5 z-30 w-56 bg-card border border-border rounded-xl shadow-lg p-2 space-y-1">
          {/* Search input */}
          <div className="relative">
            <Search className="w-3.5 h-3.5 absolute left-2.5 top-1/2 -translate-y-1/2 text-muted-foreground" />
            <input
              type="text"
              placeholder="Search company…"
              value={search}
              onChange={e => setSearch(e.target.value)}
              className="w-full h-8 pl-8 pr-3 text-sm rounded-lg border border-border bg-background focus:outline-none focus:ring-1 focus:ring-navy-500 text-foreground placeholder:text-muted-foreground"
              autoFocus
            />
          </div>
          {/* Options */}
          <div className="max-h-48 overflow-y-auto space-y-0.5">
            {filtered.length === 0 && (
              <p className="text-xs text-muted-foreground px-2 py-2">No companies found</p>
            )}
            {filtered.map(c => (
              <label key={c.name} className="flex items-center gap-2.5 px-2 py-1.5 rounded-lg hover:bg-secondary/70 cursor-pointer text-sm">
                <input
                  type="checkbox"
                  checked={selected.includes(c.name)}
                  onChange={() => toggle(c.name)}
                  className="accent-navy-600"
                />
                <span className="font-medium text-foreground flex-1 truncate">{c.name}</span>
                <span className="text-xs text-muted-foreground shrink-0">{c.count}</span>
              </label>
            ))}
          </div>
          {selected.length > 0 && (
            <button
              type="button"
              onClick={() => { onChange([]); setOpen(false); }}
              className="w-full text-xs text-muted-foreground hover:text-foreground py-1 border-t border-border mt-1 pt-2 text-center"
            >
              Clear selection
            </button>
          )}
        </div>
      )}
    </div>
  );
}

export function SearchSubHeader({ filters, onFilterChange, onReset }: SearchSubHeaderProps) {
  const [localSearch, setLocalSearch] = useState(filters.searchQuery || '');
  const [localLocation, setLocalLocation] = useState((filters.locations || []).join(', '));
  const [skillsInput, setSkillsInput] = useState((filters.skills || []).join(', '));

  const handleSearch = () => {
    const locs = localLocation
      .split(',')
      .map((l) => l.trim())
      .filter(Boolean);
    onFilterChange({ searchQuery: localSearch, locations: locs, page: 1 });
  };

  const handleKeyDown = (e: React.KeyboardEvent) => {
    if (e.key === 'Enter') handleSearch();
  };

  const handleSkillsCommit = () => {
    const skills = skillsInput.split(',').map(s => s.trim()).filter(Boolean);
    onFilterChange({ skills, page: 1 });
  };

  const handleSkillsKeyDown = (e: React.KeyboardEvent) => {
    if (e.key === 'Enter') handleSkillsCommit();
  };

  const activeWorkSetups = filters.workSetups || [];
  const activeJobTypes = filters.jobTypes || [];
  const minExp = filters.minExperience ?? 0;
  const maxExp = filters.maxExperience ?? 15;
  const minSalary = filters.minSalary ?? 0;
  const sortBy = filters.sortBy || 'relevant';

  const activeExpOption = EXPERIENCE_OPTIONS.find(o => o.min === minExp && o.max === maxExp);
  const activeSalaryOption = SALARY_OPTIONS.find(o => o.value === minSalary);
  const activeSortOption = SORT_OPTIONS.find(o => o.value === sortBy);

  const toggleWorkSetup = (val: WorkSetup) => {
    const updated = activeWorkSetups.includes(val)
      ? activeWorkSetups.filter((v) => v !== val)
      : [...activeWorkSetups, val];
    onFilterChange({ workSetups: updated, page: 1 });
  };

  const toggleJobType = (val: JobType) => {
    const updated = activeJobTypes.includes(val)
      ? activeJobTypes.filter((v) => v !== val)
      : [...activeJobTypes, val];
    onFilterChange({ jobTypes: updated, page: 1 });
  };

  const activeOrganisations = filters.organisations || filters.companies || [];

  const hasFilters =
    activeWorkSetups.length > 0 ||
    activeJobTypes.length > 0 ||
    (filters.datePosted && filters.datePosted !== 'all') ||
    filters.isStudent ||
    (filters.skills && filters.skills.length > 0) ||
    activeOrganisations.length > 0 ||
    minSalary > 0 ||
    (minExp > 0 || maxExp < 15);

  return (
    <div className="border-b border-border bg-background shrink-0">
      {/* Search row */}
      <div className="max-w-7xl mx-auto px-4 sm:px-6 lg:px-8 py-3">
        <div className="flex items-center gap-2">
          {/* Keyword input */}
          <div className="relative flex-1">
            <Search className="w-4 h-4 absolute left-3 top-1/2 -translate-y-1/2 text-muted-foreground" />
            <input
              type="text"
              placeholder="Job title, keywords, or company"
              value={localSearch}
              onChange={(e) => setLocalSearch(e.target.value)}
              onKeyDown={handleKeyDown}
              className="w-full h-10 pl-9 pr-3 text-sm rounded-lg border border-border bg-background focus:outline-none focus:ring-2 focus:ring-navy-500 text-foreground placeholder:text-muted-foreground"
            />
          </div>

          {/* Location input */}
          <div className="relative hidden sm:block w-52">
            <MapPin className="w-4 h-4 absolute left-3 top-1/2 -translate-y-1/2 text-muted-foreground" />
            <input
              type="text"
              placeholder="Location"
              value={localLocation}
              onChange={(e) => setLocalLocation(e.target.value)}
              onKeyDown={handleKeyDown}
              className="w-full h-10 pl-9 pr-3 text-sm rounded-lg border border-border bg-background focus:outline-none focus:ring-2 focus:ring-navy-500 text-foreground placeholder:text-muted-foreground"
            />
          </div>

          {/* Search button */}
          <button
            type="button"
            onClick={handleSearch}
            className="shrink-0 h-10 px-5 rounded-lg bg-navy-600 hover:bg-navy-700 text-white text-sm font-semibold transition-colors"
          >
            Search
          </button>

          {/* Saved roles link */}
          <Link
            href="/saved-roles"
            className="hidden md:flex shrink-0 items-center justify-center w-10 h-10 rounded-lg border border-border text-muted-foreground hover:text-foreground hover:bg-secondary/70 transition-colors"
            title="Saved Roles"
          >
            <Bookmark className="w-4 h-4" />
          </Link>
        </div>
      </div>

      {/* Filter row */}
      <div className="max-w-7xl mx-auto px-4 sm:px-6 lg:px-8 pb-3">
        <div className="flex items-center gap-2 flex-wrap">
          {/* Work arrangement dropdown */}
          <DropdownFilter label="Work Type" active={activeWorkSetups.length > 0}>
            {WORK_SETUPS.map((opt) => (
              <label key={opt.value} className="flex items-center gap-2.5 px-2.5 py-2 rounded-lg hover:bg-secondary/70 cursor-pointer text-sm">
                <input
                  type="checkbox"
                  checked={activeWorkSetups.includes(opt.value)}
                  onChange={() => toggleWorkSetup(opt.value)}
                  className="accent-navy-600"
                />
                <span className="font-medium text-foreground">{opt.label}</span>
              </label>
            ))}
          </DropdownFilter>

          {/* Job type dropdown */}
          <DropdownFilter label="Job Type" active={activeJobTypes.length > 0}>
            {JOB_TYPES.map((opt) => (
              <label key={opt.value} className="flex items-center gap-2.5 px-2.5 py-2 rounded-lg hover:bg-secondary/70 cursor-pointer text-sm">
                <input
                  type="checkbox"
                  checked={activeJobTypes.includes(opt.value)}
                  onChange={() => toggleJobType(opt.value)}
                  className="accent-navy-600"
                />
                <span className="font-medium text-foreground">{opt.label}</span>
              </label>
            ))}
          </DropdownFilter>

          {/* Date posted dropdown */}
          <DropdownFilter label="Date Posted" active={!!filters.datePosted && filters.datePosted !== 'all'}>
            {DATE_OPTIONS.map((opt) => (
              <button
                key={opt.value}
                type="button"
                onClick={() => onFilterChange({ datePosted: opt.value as JobFilters['datePosted'], page: 1 })}
                className={`w-full text-left px-2.5 py-2 rounded-lg text-sm font-medium transition-colors ${
                  filters.datePosted === opt.value
                    ? 'bg-navy-50 dark:bg-navy-950/30 text-navy-700 dark:text-navy-300'
                    : 'text-foreground hover:bg-secondary/70'
                }`}
              >
                {opt.label}
              </button>
            ))}
          </DropdownFilter>

          {/* Experience dropdown */}
          <DropdownFilter
            label={activeExpOption && (minExp > 0 || maxExp < 15) ? activeExpOption.label : 'Experience'}
            active={minExp > 0 || maxExp < 15}
          >
            {EXPERIENCE_OPTIONS.map((opt) => (
              <button
                key={opt.label}
                type="button"
                onClick={() => onFilterChange({ minExperience: opt.min, maxExperience: opt.max, experienceRange: [opt.min, opt.max], page: 1 })}
                className={`w-full text-left px-2.5 py-2 rounded-lg text-sm font-medium transition-colors whitespace-nowrap ${
                  minExp === opt.min && maxExp === opt.max
                    ? 'bg-navy-50 dark:bg-navy-950/30 text-navy-700 dark:text-navy-300'
                    : 'text-foreground hover:bg-secondary/70'
                }`}
              >
                {opt.label}
              </button>
            ))}
          </DropdownFilter>

          {/* Salary dropdown */}
          <DropdownFilter
            label={activeSalaryOption && minSalary > 0 ? activeSalaryOption.label : 'Salary'}
            active={minSalary > 0}
          >
            {SALARY_OPTIONS.map((opt) => (
              <button
                key={opt.value}
                type="button"
                onClick={() => onFilterChange({ minSalary: opt.value, page: 1 })}
                className={`w-full text-left px-2.5 py-2 rounded-lg text-sm font-medium transition-colors ${
                  minSalary === opt.value
                    ? 'bg-navy-50 dark:bg-navy-950/30 text-navy-700 dark:text-navy-300'
                    : 'text-foreground hover:bg-secondary/70'
                }`}
              >
                {opt.label}
              </button>
            ))}
          </DropdownFilter>

          {/* Sort By dropdown */}
          <DropdownFilter
            label={activeSortOption && sortBy !== 'relevant' ? activeSortOption.label : 'Sort By'}
            active={sortBy !== 'relevant'}
          >
            {SORT_OPTIONS.map((opt) => (
              <button
                key={opt.value}
                type="button"
                onClick={() => onFilterChange({ sortBy: opt.value as JobFilters['sortBy'], page: 1 })}
                className={`w-full text-left px-2.5 py-2 rounded-lg text-sm font-medium transition-colors whitespace-nowrap ${
                  sortBy === opt.value
                    ? 'bg-navy-50 dark:bg-navy-950/30 text-navy-700 dark:text-navy-300'
                    : 'text-foreground hover:bg-secondary/70'
                }`}
              >
                {opt.label}
              </button>
            ))}
          </DropdownFilter>

          {/* Student Mode toggle */}
          <button
            type="button"
            onClick={() => onFilterChange({ isStudent: !filters.isStudent, page: 1 })}
            className={`inline-flex items-center gap-1.5 px-3 py-1.5 rounded-lg border text-sm font-medium transition-colors whitespace-nowrap ${
              filters.isStudent
                ? 'border-navy-500 bg-navy-50 dark:bg-navy-950/30 text-navy-700 dark:text-navy-300'
                : 'border-border text-muted-foreground hover:text-foreground hover:bg-secondary/70 bg-background'
            }`}
          >
            <GraduationCap className="w-3.5 h-3.5 shrink-0" />
            <span>Student</span>
            {filters.isStudent && <span className="w-1.5 h-1.5 rounded-full bg-navy-600 shrink-0" />}
          </button>

          {/* Skills input */}
          <div className="relative">
            <input
              type="text"
              placeholder="Skills (comma-separated)"
              value={skillsInput}
              onChange={(e) => setSkillsInput(e.target.value)}
              onKeyDown={handleSkillsKeyDown}
              onBlur={handleSkillsCommit}
              className={`h-[34px] px-3 text-sm rounded-lg border bg-background focus:outline-none focus:ring-2 focus:ring-navy-500 text-foreground placeholder:text-muted-foreground transition-colors w-48 ${
                (filters.skills?.length ?? 0) > 0
                  ? 'border-navy-500 bg-navy-50 dark:bg-navy-950/30'
                  : 'border-border'
              }`}
            />
          </div>

          {/* Company dropdown */}
          <CompanyDropdownFilter
            selected={activeOrganisations}
            onChange={(orgs) => onFilterChange({ organisations: orgs, companies: orgs, page: 1 })}
          />

          {/* Clear all */}
          {hasFilters && (
            <button
              type="button"
              onClick={onReset}
              className="inline-flex items-center gap-1 text-sm text-muted-foreground hover:text-foreground transition-colors ml-1"
            >
              <X className="w-3.5 h-3.5" />
              <span>Clear all</span>
            </button>
          )}
        </div>
      </div>
    </div>
  );
}
