'use client';

import React, { useState, useRef, useEffect } from 'react';
import { Search, MapPin, ChevronDown, X, Building2, Globe, Plus, Check } from 'lucide-react';
import { Popover } from '@base-ui/react/popover';
import { JobFilters, WorkSetup, JobType, CompanyOption, SupportedCurrency } from '@/types/job';
import { fetchCompanies } from '@/lib/api';
import { CURRENCY_MAP, SUPPORTED_CURRENCIES } from '@/lib/currency';
import { searchWorldwideLocations } from '@/data/locations';
import { CompanyLogo } from '@/components/ui/CompanyLogo';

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


function DropdownFilter({
  label,
  active,
  children,
}: {
  label: string;
  active?: boolean;
  children: React.ReactNode;
}) {
  return (
    <Popover.Root>
      <Popover.Trigger className={`inline-flex min-h-10 items-center gap-1.5 px-3 py-1.5 rounded-lg border text-sm font-medium transition-colors whitespace-nowrap ${active ? 'border-primary bg-accent text-accent-foreground' : 'border-border text-muted-foreground hover:text-foreground hover:bg-secondary bg-background'}`}>
        <span>{label}</span>
        {active && <span aria-hidden="true" className="h-1.5 w-1.5 rounded-full bg-primary" />}
        <ChevronDown aria-hidden="true" className="h-3.5 w-3.5 shrink-0" />
      </Popover.Trigger>
      <Popover.Portal>
        <Popover.Positioner sideOffset={6} align="start" collisionPadding={16} className="z-50">
          <Popover.Popup aria-label={label} className="max-h-[min(65vh,24rem)] min-w-40 max-w-[calc(100vw-2rem)] overflow-y-auto rounded-lg border border-border bg-popover p-2 text-popover-foreground shadow-lg outline-none">
            {children}
          </Popover.Popup>
        </Popover.Positioner>
      </Popover.Portal>
    </Popover.Root>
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

  useEffect(() => {
    fetchCompanies().then(setCompanies).catch(() => {});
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
    <Popover.Root open={open} onOpenChange={setOpen}>
      <Popover.Trigger
        className={`inline-flex min-h-10 items-center gap-1.5 px-3 py-1.5 rounded-lg border text-sm font-medium transition-colors whitespace-nowrap ${
          selected.length > 0
            ? 'border-primary bg-accent text-accent-foreground'
            : 'border-border text-muted-foreground hover:text-foreground hover:bg-secondary bg-background'
        }`}
      >
        <Building2 className="w-3.5 h-3.5 shrink-0" />
        <span>{label}</span>
        {selected.length > 0 && <span className="h-1.5 w-1.5 rounded-full bg-primary shrink-0" />}
        <ChevronDown className="w-3.5 h-3.5 shrink-0" />
      </Popover.Trigger>
      <Popover.Portal>
        <Popover.Positioner sideOffset={6} align="start" collisionPadding={16} className="z-50">
        <Popover.Popup aria-label="Filter by company" className="w-64 max-w-[calc(100vw-2rem)] rounded-lg border border-border bg-popover p-2 text-popover-foreground shadow-lg space-y-1">
          {/* Search input */}
          <div className="relative">
            <Search className="w-3.5 h-3.5 absolute left-2.5 top-1/2 -translate-y-1/2 text-muted-foreground" />
            <input
              type="text"
              placeholder="Search company…"
              value={search}
              onChange={e => setSearch(e.target.value)}
              className="w-full h-8 pl-8 pr-3 text-sm rounded-lg border border-border bg-background focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-ring text-foreground placeholder:text-muted-foreground"
              aria-label="Search companies"
            />
          </div>
          {/* Options */}
          <div className="max-h-48 overflow-y-auto space-y-0.5">
            {filtered.length === 0 && (
              <p className="text-xs text-muted-foreground px-2 py-2">No companies found</p>
            )}
            {filtered.map(c => (
              <label key={c.name} className="flex items-center gap-2 px-2 py-1.5 rounded-lg hover:bg-secondary/70 cursor-pointer text-sm">
                <input
                  type="checkbox"
                  checked={selected.includes(c.name)}
                  onChange={() => toggle(c.name)}
                  className="accent-primary"
                />
                <CompanyLogo name={c.name} size="xs" />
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
        </Popover.Popup>
        </Popover.Positioner>
      </Popover.Portal>
    </Popover.Root>
  );
}

export function SearchSubHeader({ filters, onFilterChange, onReset }: SearchSubHeaderProps) {
  const [localSearch, setLocalSearch] = useState(filters.searchQuery || '');
  const [locationSearch, setLocationSearch] = useState('');
  const [isMobileFiltersOpen, setIsMobileFiltersOpen] = useState(false);
  const [skillsInput, setSkillsInput] = useState((filters.skills || []).join(', '));
  const [isLocationOpen, setIsLocationOpen] = useState(false);
  const [highlightedIndex, setHighlightedIndex] = useState(-1);
  const locationContainerRef = useRef<HTMLDivElement>(null);

  const prevSearchRef = useRef(filters.searchQuery || '');

  useEffect(() => {
    const nextSearch = filters.searchQuery || '';
    if (prevSearchRef.current !== nextSearch) {
      prevSearchRef.current = nextSearch;
      setLocalSearch(nextSearch);
    }
  }, [filters.searchQuery]);

  useEffect(() => {
    setSkillsInput((filters.skills || []).join(', '));
  }, [filters.skills]);

  useEffect(() => {
    function onClickOutside(e: MouseEvent) {
      if (locationContainerRef.current && !locationContainerRef.current.contains(e.target as Node)) {
        setIsLocationOpen(false);
      }
    }
    document.addEventListener('mousedown', onClickOutside);
    return () => document.removeEventListener('mousedown', onClickOutside);
  }, []);

  const selectedLocations = filters.locations || [];
  const rawLocationSuggestions = searchWorldwideLocations(locationSearch, [], 18);
  const locationSuggestions = locationSearch.trim()
    ? rawLocationSuggestions
    : Array.from(new Set([...selectedLocations, ...rawLocationSuggestions]));

  const hasExactSuggestion = locationSuggestions.some(
    (loc) => loc.toLowerCase() === locationSearch.trim().toLowerCase()
  );

  const handleSearch = () => {
    setIsLocationOpen(false);
    onFilterChange({ searchQuery: localSearch, page: 1 });
  };

  const toggleLocation = (loc: string) => {
    const trimmed = loc.trim();
    if (!trimmed) return;
    const exists = selectedLocations.some((l) => l.toLowerCase() === trimmed.toLowerCase());
    const next = exists
      ? selectedLocations.filter((l) => l.toLowerCase() !== trimmed.toLowerCase())
      : [...selectedLocations, trimmed];
    onFilterChange({ locations: next, page: 1 });
  };

  const addCustomLocation = (loc: string) => {
    const trimmed = loc.trim();
    if (!trimmed) return;
    if (!selectedLocations.some((l) => l.toLowerCase() === trimmed.toLowerCase())) {
      onFilterChange({ locations: [...selectedLocations, trimmed], page: 1 });
    }
    setLocationSearch('');
  };

  const clearLocationSearch = (e: React.MouseEvent) => {
    e.stopPropagation();
    setLocationSearch('');
    setHighlightedIndex(-1);
  };

  const handleLocationKeyDown = (e: React.KeyboardEvent) => {
    if (e.key === 'ArrowDown') {
      e.preventDefault();
      setIsLocationOpen(true);
      setHighlightedIndex((prev) => (prev + 1) % (locationSuggestions.length || 1));
    } else if (e.key === 'ArrowUp') {
      e.preventDefault();
      setHighlightedIndex((prev) => (prev <= 0 ? (locationSuggestions.length || 1) - 1 : prev - 1));
    } else if (e.key === 'Enter') {
      if (isLocationOpen && highlightedIndex >= 0 && locationSuggestions[highlightedIndex]) {
        e.preventDefault();
        toggleLocation(locationSuggestions[highlightedIndex]);
      } else if (locationSearch.trim()) {
        e.preventDefault();
        const exact = locationSuggestions.find(
          (l) => l.toLowerCase() === locationSearch.trim().toLowerCase()
        );
        if (exact) {
          toggleLocation(exact);
          setLocationSearch('');
        } else {
          addCustomLocation(locationSearch);
        }
      } else {
        handleSearch();
      }
    } else if (e.key === 'Escape') {
      setIsLocationOpen(false);
    }
  };

  const handleKeyDown = (e: React.KeyboardEvent) => {
    if (e.key === 'Enter') handleSearch();
  };

  const handleSkillsCommit = () => {
    const skills = skillsInput.split(',').map(s => s.trim()).filter(Boolean);
    if (skills.join(',') === (filters.skills || []).join(',')) return;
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

  const activeExpOption = EXPERIENCE_OPTIONS.find(o => o.min === minExp && o.max === maxExp);
  const expIsModified = minExp > 0 || maxExp !== 15;
  const experienceLabel = activeExpOption && expIsModified
    ? activeExpOption.label
    : expIsModified
      ? `${minExp}–${maxExp} yr`
      : 'Experience';

  const requestedCurrency = filters.selectedCurrency || filters.currency || 'USD';
  const salaryCurrency = SUPPORTED_CURRENCIES.includes(requestedCurrency) ? requestedCurrency : 'USD';
  const formatCompactSalary = (value: number) =>
    new Intl.NumberFormat(undefined, { style: 'currency', currency: salaryCurrency, notation: 'compact', maximumFractionDigits: 1 }).format(value);
  const salaryOptions = (CURRENCY_MAP[salaryCurrency] || CURRENCY_MAP.USD).presetFloors.map(value => ({
    value,
    label: value === 0 ? 'Any salary' : `${formatCompactSalary(value)}+`,
  }));
  const activeSalaryOption = salaryOptions.find(option => option.value === minSalary);
  const salaryLabel = activeSalaryOption && minSalary > 0 && !filters.maxSalary
    ? activeSalaryOption.label
    : minSalary > 0 && filters.maxSalary
      ? `${formatCompactSalary(minSalary)}–${formatCompactSalary(filters.maxSalary)}`
      : minSalary > 0
        ? `${formatCompactSalary(minSalary)}+`
        : filters.maxSalary
          ? `Up to ${formatCompactSalary(filters.maxSalary)}`
          : 'Salary';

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
    Boolean(filters.searchQuery?.trim()) ||
    Boolean(filters.locations?.length) ||
    activeWorkSetups.length > 0 ||
    activeJobTypes.length > 0 ||
    (filters.datePosted && filters.datePosted !== 'all') ||
    (filters.skills && filters.skills.length > 0) ||
    activeOrganisations.length > 0 ||
    minSalary > 0 || Boolean(filters.maxSalary) ||
    filters.includeNoSalary === false || filters.includeUnmentionedExp === false ||
    Boolean(filters.remoteEligible) || Boolean(filters.experienceLevels.length) ||
    (minExp > 0 || maxExp !== 15);

  return (
    <div className="border-b border-border bg-background shrink-0">
      {/* Search row */}
      <div className="max-w-7xl mx-auto px-4 sm:px-6 lg:px-8 py-3 space-y-2.5">
        <div className="flex flex-col sm:flex-row sm:items-center gap-2">
          {/* Keyword input */}
          <div className="relative min-w-0 flex-1">
            <Search className="w-4 h-4 absolute left-3 top-1/2 -translate-y-1/2 text-muted-foreground" />
            <input
              id="job-search"
              name="search"
              type="search"
              aria-label="Search jobs by title, keyword, or company"
              placeholder="Title, keyword, or company…"
              value={localSearch}
              onChange={(e) => setLocalSearch(e.target.value)}
              onKeyDown={handleKeyDown}
              className="w-full h-10 pl-9 pr-3 text-sm rounded-lg border border-border bg-background focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-ring text-foreground placeholder:text-muted-foreground"
            />
          </div>

          <div className="flex items-center gap-2 shrink-0">
            {/* Location combobox right of search bar */}
            <div className="relative flex-1 sm:flex-initial sm:w-64 lg:w-72" ref={locationContainerRef} aria-label="Location filter">
              <MapPin className="w-3.5 h-3.5 absolute left-2.5 top-1/2 -translate-y-1/2 text-muted-foreground pointer-events-none" />
              <input
                type="text"
                id="job-location"
                aria-label="Job location"
                role="combobox"
                aria-expanded={isLocationOpen}
                aria-controls="job-location-options"
                aria-autocomplete="list"
                aria-activedescendant={isLocationOpen && highlightedIndex >= 0 && locationSuggestions[highlightedIndex] ? `location-option-${highlightedIndex}` : undefined}
                placeholder={selectedLocations.length > 0 ? `${selectedLocations.length} selected — add more…` : 'City, country, or Remote…'}
                value={locationSearch}
                onChange={(e) => {
                  setLocationSearch(e.target.value);
                  setIsLocationOpen(true);
                  setHighlightedIndex(-1);
                }}
                onFocus={() => setIsLocationOpen(true)}
                onKeyDown={handleLocationKeyDown}
                className="w-full h-10 pl-8 pr-10 text-xs sm:text-sm rounded-lg border border-border bg-background focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-ring text-foreground placeholder:text-muted-foreground transition-colors"
              />
              {locationSearch && (
                <button
                  type="button"
                  onClick={clearLocationSearch}
                  className="absolute right-1 top-1/2 -translate-y-1/2 flex h-8 w-8 items-center justify-center text-muted-foreground hover:text-foreground rounded-full hover:bg-secondary/70 transition-colors cursor-pointer"
                  title="Clear location search"
                  aria-label="Clear location search"
                >
                  <X className="w-3.5 h-3.5" aria-hidden="true" />
                </button>
              )}

              {isLocationOpen && (
                <div id="job-location-options" role="listbox" aria-multiselectable="true" aria-label="Location options" className="absolute top-full left-0 sm:left-auto sm:right-0 mt-1.5 w-full sm:w-80 max-h-72 overflow-y-auto bg-card border border-border rounded-xl shadow-xl z-50 p-1.5 scrollbar-thin">
                  <div className="px-2.5 py-1.5 text-xs font-semibold text-muted-foreground uppercase tracking-wider flex items-center justify-between border-b border-border/50 mb-1">
                    <span>{!locationSearch.trim() ? 'Select locations' : 'Matching locations'}</span>
                    <span className="text-xs text-primary font-medium">
                      {selectedLocations.length > 0
                        ? `${selectedLocations.length} selected`
                        : !locationSearch.trim()
                          ? 'Multi-select'
                          : `${locationSuggestions.length} found`}
                    </span>
                  </div>
                  {locationSearch.trim() && !hasExactSuggestion && (
                    <button
                      type="button"
                      onClick={() => addCustomLocation(locationSearch)}
                      className="w-full text-left px-2.5 py-2 rounded-lg text-xs sm:text-sm font-medium text-primary hover:bg-secondary/70 flex items-center gap-2 cursor-pointer"
                    >
                      <Plus className="w-3.5 h-3.5 shrink-0" />
                      <span className="truncate">Add &ldquo;{locationSearch.trim()}&rdquo;</span>
                    </button>
                  )}
                  {locationSuggestions.length === 0 ? (
                    <div className="px-3 py-4 text-xs text-muted-foreground text-center">
                      No locations matching &ldquo;{locationSearch}&rdquo;
                    </div>
                  ) : (
                    locationSuggestions.map((loc, idx) => {
                      const isSelected = selectedLocations.some((l) => l.toLowerCase() === loc.toLowerCase());
                      const isHighlighted = idx === highlightedIndex;

                      const isIndiaState =
                        loc.includes(', India') &&
                        (loc.includes('Karnataka') ||
                          loc.includes('Maharashtra') ||
                          loc.includes('Tamil Nadu') ||
                          loc.includes('Telangana') ||
                          loc.includes('Gujarat') ||
                          loc.includes('Uttar Pradesh') ||
                          loc.includes('Haryana') ||
                          loc.includes('Kerala') ||
                          loc.includes('West Bengal') ||
                          loc.includes('Rajasthan') ||
                          loc.includes('Punjab') ||
                          loc.includes('Delhi'));

                      return (
                        <button
                          key={loc}
                          type="button"
                          id={`location-option-${idx}`}
                          role="option"
                          tabIndex={-1}
                          aria-selected={isSelected}
                          onMouseDown={(e) => e.preventDefault()}
                          onMouseEnter={() => setHighlightedIndex(idx)}
                          onClick={() => toggleLocation(loc)}
                          className={`w-full text-left px-2.5 py-2 rounded-lg text-xs sm:text-sm font-medium transition-colors flex items-center justify-between gap-2 cursor-pointer ${
                            isHighlighted || isSelected
                              ? 'bg-accent text-accent-foreground font-semibold'
                              : 'text-foreground hover:bg-secondary/70'
                          }`}
                        >
                          <span className="flex items-center gap-2 min-w-0 truncate">
                            <span
                              aria-hidden="true"
                              className={`flex h-4 w-4 shrink-0 items-center justify-center rounded border transition-colors ${
                                isSelected
                                  ? 'border-primary bg-primary text-primary-foreground'
                                  : 'border-input bg-background'
                              }`}
                            >
                              {isSelected && <Check className="h-3 w-3 stroke-[2.5]" />}
                            </span>
                            <span className="truncate">{loc}</span>
                          </span>
                          {isIndiaState ? (
                            <span className="text-xs uppercase font-bold text-muted-foreground px-1.5 py-0.5 rounded bg-secondary shrink-0">
                              State
                            </span>
                          ) : loc === 'India' ? (
                            <span className="text-xs uppercase font-bold text-primary px-1.5 py-0.5 rounded bg-primary/10 shrink-0">
                              Country
                            </span>
                          ) : null}
                        </button>
                      );
                    })
                  )}
                  {selectedLocations.length > 0 && (
                    <button
                      type="button"
                      onClick={() => onFilterChange({ locations: [], page: 1 })}
                      className="w-full text-xs text-muted-foreground hover:text-foreground py-1.5 border-t border-border mt-1 pt-2 text-center cursor-pointer"
                    >
                      Clear selection
                    </button>
                  )}
                </div>
              )}
            </div>

            {/* Search button */}
            <button
              type="button"
              onClick={handleSearch}
              className="shrink-0 h-10 px-5 rounded-lg bg-primary hover:bg-primary/90 text-primary-foreground text-sm font-semibold transition-colors"
            >
              Search
            </button>
          </div>
        </div>

        {/* Selected location chips */}
        {selectedLocations.length > 0 && (
          <div className="flex items-center gap-1.5 overflow-x-auto pb-0.5" aria-label="Selected locations">
            {selectedLocations.map((loc) => (
              <button
                key={loc}
                type="button"
                onClick={() => toggleLocation(loc)}
                className="inline-flex min-h-8 pointer-coarse:min-h-10 items-center gap-1.5 px-3 py-1.5 rounded-full text-xs font-semibold border border-primary bg-primary text-primary-foreground shadow-xs whitespace-nowrap shrink-0 cursor-pointer hover:opacity-90 transition-opacity"
                aria-label={`Remove ${loc}`}
              >
                <span>{loc}</span>
                <X className="w-3 h-3 shrink-0" />
              </button>
            ))}
          </div>
        )}
      </div>

      {/* Filter row */}
      <div className="max-w-7xl mx-auto px-4 sm:px-6 lg:px-8 pb-3">
        <div className="flex items-center justify-between gap-3 md:hidden">
          <button type="button" aria-expanded={isMobileFiltersOpen} aria-controls="job-filters" onClick={() => setIsMobileFiltersOpen(open => !open)}
            className="inline-flex min-h-10 items-center gap-2 rounded-lg border border-border px-3 text-sm font-medium hover:bg-secondary">
            {isMobileFiltersOpen ? 'Hide filters' : 'Filters'}
            {hasFilters && <span className="size-1.5 rounded-full bg-primary" aria-label="Active search filters" />}
            <ChevronDown aria-hidden="true" className={`size-4 transition-transform ${isMobileFiltersOpen ? 'rotate-180' : ''}`} />
          </button>
          {hasFilters && <button type="button" onClick={onReset} className="min-h-10 px-2 text-sm text-muted-foreground hover:text-foreground">Clear all</button>}
        </div>
        <div id="job-filters" className={`${isMobileFiltersOpen ? 'flex' : 'hidden'} mt-3 max-h-[45dvh] flex-wrap items-center gap-2 overflow-y-auto pb-1 md:mt-0 md:flex md:max-h-none md:overflow-visible md:pb-0`}>
          {/* Work arrangement dropdown */}
          <DropdownFilter label="Work setup" active={activeWorkSetups.length > 0}>
            {WORK_SETUPS.map((opt) => (
              <label key={opt.value} className="flex items-center gap-2.5 px-2.5 py-2 rounded-lg hover:bg-secondary/70 cursor-pointer text-sm">
                <input
                  type="checkbox"
                  checked={activeWorkSetups.includes(opt.value)}
                  onChange={() => toggleWorkSetup(opt.value)}
                  className="accent-primary"
                />
                <span className="font-medium text-foreground">{opt.label}</span>
              </label>
            ))}
          </DropdownFilter>

          {/* Job type dropdown */}
          <DropdownFilter label="Employment type" active={activeJobTypes.length > 0}>
            {JOB_TYPES.map((opt) => (
              <label key={opt.value} className="flex items-center gap-2.5 px-2.5 py-2 rounded-lg hover:bg-secondary/70 cursor-pointer text-sm">
                <input
                  type="checkbox"
                  checked={activeJobTypes.includes(opt.value)}
                  onChange={() => toggleJobType(opt.value)}
                  className="accent-primary"
                />
                <span className="font-medium text-foreground">{opt.label}</span>
              </label>
            ))}
          </DropdownFilter>

          {/* Date posted dropdown */}
          <DropdownFilter label="Posted" active={!!filters.datePosted && filters.datePosted !== 'all'}>
            {DATE_OPTIONS.map((opt) => (
              <button
                key={opt.value}
                type="button"
                onClick={() => onFilterChange({ datePosted: opt.value as JobFilters['datePosted'], page: 1 })}
                className={`w-full text-left px-2.5 py-2 rounded-lg text-sm font-medium transition-colors ${
                  filters.datePosted === opt.value
                    ? 'bg-accent text-accent-foreground'
                    : 'text-foreground hover:bg-secondary/70'
                }`}
              >
                {opt.label}
              </button>
            ))}
          </DropdownFilter>

          {/* Experience dropdown (presets + custom min/max + unspecified toggle) */}
          <DropdownFilter
            label={experienceLabel}
            active={expIsModified || filters.includeUnmentionedExp === false}
          >
            <div className="w-64 space-y-3 p-1">
              <div className="space-y-0.5">
                {EXPERIENCE_OPTIONS.map((opt) => (
                  <button
                    key={opt.label}
                    type="button"
                    onClick={() => onFilterChange({ minExperience: opt.min, maxExperience: opt.max, experienceRange: [opt.min, opt.max], page: 1 })}
                    className={`w-full text-left px-2.5 py-1.5 rounded-lg text-sm font-medium transition-colors whitespace-nowrap ${
                      minExp === opt.min && maxExp === opt.max
                        ? 'bg-accent text-accent-foreground'
                        : 'text-foreground hover:bg-secondary/70'
                    }`}
                  >
                    {opt.label}
                  </button>
                ))}
              </div>
              <fieldset className="space-y-2 border-t border-border pt-3">
                <legend className="text-xs font-semibold uppercase tracking-wider text-muted-foreground">Experience in years</legend>
                <div className="grid grid-cols-2 gap-2">
                  <label className="text-xs text-muted-foreground">Minimum
                    <input
                      type="number"
                      min={0}
                      max={50}
                      value={minExp}
                      onChange={event => {
                        const nextMin = Math.max(0, Math.min(50, Number(event.target.value) || 0));
                        onFilterChange({ minExperience: nextMin, experienceRange: [nextMin, maxExp], page: 1 });
                      }}
                      className="mt-1 h-9 w-full rounded-md border border-border bg-background px-2 text-sm text-foreground"
                    />
                  </label>
                  <label className="text-xs text-muted-foreground">Maximum
                    <input
                      type="number"
                      min={0}
                      max={50}
                      value={maxExp}
                      onChange={event => {
                        const nextMax = Math.max(0, Math.min(50, Number(event.target.value) || 0));
                        onFilterChange({ maxExperience: nextMax, experienceRange: [minExp, nextMax], page: 1 });
                      }}
                      className="mt-1 h-9 w-full rounded-md border border-border bg-background px-2 text-sm text-foreground"
                    />
                  </label>
                </div>
                <label className="flex items-center gap-2 text-sm cursor-pointer">
                  <input
                    type="checkbox"
                    checked={filters.includeUnmentionedExp !== false}
                    onChange={event => onFilterChange({ includeUnmentionedExp: event.target.checked, page: 1 })}
                  />
                  Include unspecified experience
                </label>
              </fieldset>
            </div>
          </DropdownFilter>

          {/* Salary dropdown (currency + preset floors + custom min/max + include no salary) */}
          <DropdownFilter
            label={salaryLabel}
            active={minSalary > 0 || Boolean(filters.maxSalary) || filters.includeNoSalary === false}
          >
            <div className="w-64 space-y-3 p-1">
              <label className="block text-xs text-muted-foreground">Currency
                <select
                  value={salaryCurrency}
                  onChange={event => onFilterChange({
                    currency: event.target.value as SupportedCurrency,
                    selectedCurrency: event.target.value as SupportedCurrency,
                    minSalary: 0,
                    maxSalary: undefined,
                    page: 1,
                  })}
                  className="mt-1 h-9 w-full rounded-md border border-border bg-background px-2 text-sm text-foreground"
                >
                  {SUPPORTED_CURRENCIES.map(currency => <option key={currency} value={currency}>{currency}</option>)}
                </select>
              </label>
              <div className="space-y-0.5 border-t border-border pt-2">
                {salaryOptions.map((opt) => (
                  <button
                    key={opt.value}
                    type="button"
                    onClick={() => onFilterChange({ minSalary: opt.value, page: 1 })}
                    className={`w-full text-left px-2.5 py-1.5 rounded-lg text-sm font-medium transition-colors ${
                      minSalary === opt.value && !filters.maxSalary
                        ? 'bg-accent text-accent-foreground'
                        : 'text-foreground hover:bg-secondary/70'
                    }`}
                  >
                    {opt.label}
                  </button>
                ))}
              </div>
              <fieldset className="space-y-2 border-t border-border pt-3">
                <legend className="text-xs font-semibold uppercase tracking-wider text-muted-foreground">Custom annual salary</legend>
                <div className="grid grid-cols-2 gap-2">
                  <label className="text-xs text-muted-foreground">Minimum
                    <input
                      type="number"
                      min={0}
                      value={minSalary || ''}
                      onChange={event => onFilterChange({ minSalary: Math.max(0, Number(event.target.value) || 0), page: 1 })}
                      placeholder="No minimum"
                      className="mt-1 h-9 w-full rounded-md border border-border bg-background px-2 text-sm text-foreground"
                    />
                  </label>
                  <label className="text-xs text-muted-foreground">Maximum
                    <input
                      type="number"
                      min={0}
                      value={filters.maxSalary || ''}
                      onChange={event => onFilterChange({ maxSalary: Number(event.target.value) > 0 ? Number(event.target.value) : undefined, page: 1 })}
                      placeholder="No maximum"
                      className="mt-1 h-9 w-full rounded-md border border-border bg-background px-2 text-sm text-foreground"
                    />
                  </label>
                </div>
                <label className="flex items-center gap-2 text-sm cursor-pointer">
                  <input
                    type="checkbox"
                    checked={filters.includeNoSalary !== false}
                    onChange={event => onFilterChange({
                      includeNoSalary: event.target.checked,
                      includePayNotMentioned: event.target.checked,
                      includeUnmentionedSalary: event.target.checked,
                      page: 1,
                    })}
                  />
                  Include jobs without a salary
                </label>
              </fieldset>
            </div>
          </DropdownFilter>

          {/* Skills input */}
          <div className="relative">
            <input
              type="text"
              aria-label="Filter by skills, separated by commas"
              placeholder="Skills, e.g. React, Go…"
              value={skillsInput}
              onChange={(e) => setSkillsInput(e.target.value)}
              onKeyDown={handleSkillsKeyDown}
              onBlur={handleSkillsCommit}
              className={`h-9 px-3 text-sm rounded-lg border bg-background focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-ring text-foreground placeholder:text-muted-foreground transition-colors w-44 ${
                (filters.skills?.length ?? 0) > 0
                  ? 'border-primary bg-accent text-accent-foreground'
                  : 'border-border'
              }`}
            />
          </div>

          {/* Company dropdown */}
          <CompanyDropdownFilter
            selected={activeOrganisations}
            onChange={(orgs) => onFilterChange({ organisations: orgs, companies: orgs, page: 1 })}
          />

          {/* Remote-eligible toggle */}
          <button
            type="button"
            aria-pressed={Boolean(filters.remoteEligible)}
            onClick={() => onFilterChange({ remoteEligible: !filters.remoteEligible, page: 1 })}
            className={`inline-flex min-h-9 items-center gap-1.5 px-3 py-1.5 rounded-lg border text-sm font-medium transition-colors whitespace-nowrap cursor-pointer ${
              filters.remoteEligible
                ? 'border-primary bg-accent text-accent-foreground'
                : 'border-border text-muted-foreground hover:text-foreground hover:bg-secondary bg-background'
            }`}
          >
            <Globe className="w-3.5 h-3.5 shrink-0" />
            <span>Remote-eligible</span>
            {filters.remoteEligible && <span aria-hidden="true" className="h-1.5 w-1.5 rounded-full bg-primary" />}
          </button>

          {/* Clear all */}
          {hasFilters && (
            <button
              type="button"
              onClick={onReset}
              className="hidden md:inline-flex items-center gap-1 text-sm text-muted-foreground hover:text-foreground transition-colors ml-1 cursor-pointer"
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
