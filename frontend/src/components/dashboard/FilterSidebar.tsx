'use client';

import React, { useState, useEffect, useMemo } from 'react';
import {
  RotateCcw,
  Sparkles,
  DollarSign,
  Coins,
  Flame,
  Calendar,
  Briefcase,
  Layers,
  MapPin,
  Building2,
  Search,
  X,
  Plus,
  Check,
  ChevronsUpDown,
  ChevronsDownUp,
  GraduationCap,
  Code2,
  ArrowUpDown,
  ChevronDown,
} from 'lucide-react';
import { searchWorldwideLocations } from '@/data/locations';
import { searchComprehensiveSkills } from '@/lib/skills';
import {
  CompanyOption,
  DegreeType,
  EmploymentType,
  JobFilters,
  JobType,
  SupportedCurrency,
  WorkArrangement,
  WorkSetup,
} from '@/types/job';
import { usePreferences } from '@/context/PreferencesContext';
import { fetchCompanies } from '@/lib/api';
import { Button } from '@/components/ui/button';
import { Separator } from '@/components/ui/separator';
import { Checkbox } from '@/components/ui/checkbox';
import {
  Select,
  SelectContent,
  SelectItem,
  SelectTrigger,
  SelectValue,
} from '@/components/ui/select';
import { getCompanyLogo, getCanonicalCompanyName } from '@/lib/companyLogo';
import { FilterSection } from './FilterSection';
import { ExperienceRangeFilter, formatExperienceBadge } from './ExperienceRangeFilter';
import { StudentFilterSection } from './StudentFilterSection';
import {
  SUPPORTED_CURRENCIES,
  CURRENCY_MAP,
  convertUSDToCurrency,
  convertCurrencyToUSD,
  formatSalaryFilterLabel,
  getCurrencySymbol,
} from '@/lib/currency';
import { cn } from '@/lib/utils';
import { toast } from 'sonner';

interface FilterSidebarProps {
  filters: JobFilters;
  onChange: (updated: Partial<JobFilters>) => void;
  onReset: () => void;
  onSyncPreferences?: () => void;
  duplicatesMergedCount?: number;
  availableCompanies?: CompanyOption[];
}

const DATE_OPTIONS: { id: JobFilters['datePosted']; label: string }[] = [
  { id: 'all', label: 'Any time' },
  { id: '24h', label: 'Past 24 hours' },
  { id: '7d', label: 'Past 7 days' },
  { id: '30d', label: 'Past 30 days' },
];

const WORK_ARRANGEMENTS: { id: WorkArrangement; legacyId: WorkSetup; label: string }[] = [
  { id: 'Remote', legacyId: 'remote', label: 'Remote' },
  { id: 'Hybrid', legacyId: 'hybrid', label: 'Hybrid' },
  { id: 'Onsite', legacyId: 'on-site', label: 'Onsite' },
];

const EMPLOYMENT_TYPES: { id: EmploymentType; legacyId: JobType; label: string }[] = [
  { id: 'Full-time', legacyId: 'full-time', label: 'Full-time' },
  { id: 'Part-time', legacyId: 'part-time', label: 'Part-time' },
  { id: 'Temporary', legacyId: 'contract', label: 'Temporary' },
  { id: 'Intern', legacyId: 'internship', label: 'Intern' },
];

const DEGREE_OPTIONS: DegreeType[] = [
  'Associate',
  'Bachelors',
  'Masters',
  'Ph.D.',
];

const SECTION_KEYS = [
  'locations',
  'workArrangement',
  'employmentType',
  'experience',
  'skills',
  'organisations',
  'salary',
  'datePosted',
  'sortBy',
] as const;

type SectionKey = (typeof SECTION_KEYS)[number];

export function FilterSidebar({
  filters,
  onChange,
  onReset,
  onSyncPreferences,
  duplicatesMergedCount = 0,
  availableCompanies: initialCompanies,
}: FilterSidebarProps) {
  const { currency: contextCurrency, setCurrency } = usePreferences();

  // Active currency resolution
  const activeCurrency: SupportedCurrency = (filters.currency ||
    filters.selectedCurrency ||
    contextCurrency ||
    'USD') as SupportedCurrency;
  const currencyConfig = CURRENCY_MAP[activeCurrency] || CURRENCY_MAP.USD;

  // Companies state
  const [fetchedCompanies, setFetchedCompanies] = useState<CompanyOption[]>([]);
  const companies = (initialCompanies && initialCompanies.length > 0) ? initialCompanies : fetchedCompanies;
  const [companySearch, setCompanySearch] = useState('');

  // Location search state
  const [locationSearch, setLocationSearch] = useState('');

  // Skills input state
  const [skillInput, setSkillInput] = useState('');

  // Currency search state
  const [currencySearch, setCurrencySearch] = useState('');
  const [isCurrencyDropdownOpen, setIsCurrencyDropdownOpen] = useState(false);

  // Collapsible section open/close tracking - Initially all filters collapsed
  const [sectionsOpen, setSectionsOpen] = useState<Record<SectionKey, boolean>>({
    locations: false,
    workArrangement: false,
    employmentType: false,
    experience: false,
    skills: false,
    organisations: false,
    salary: false,
    datePosted: false,
    sortBy: false,
  });

  const isAllExpanded = useMemo(() => {
    return SECTION_KEYS.every((k) => sectionsOpen[k]);
  }, [sectionsOpen]);

  const toggleAllSections = () => {
    const nextState = !isAllExpanded;
    const nextObj = {} as Record<SectionKey, boolean>;
    SECTION_KEYS.forEach((k) => {
      nextObj[k] = nextState;
    });
    setSectionsOpen(nextObj);
  };

  const toggleSection = (key: SectionKey, open?: boolean) => {
    setSectionsOpen((prev) => ({
      ...prev,
      [key]: open !== undefined ? open : !prev[key],
    }));
  };

  // Fetch companies if not passed in
  useEffect(() => {
    if (initialCompanies && initialCompanies.length > 0) {
      return;
    }
    let isMounted = true;
    fetchCompanies().then((comps) => {
      if (isMounted) setFetchedCompanies(comps);
    });
    return () => {
      isMounted = false;
    };
  }, [initialCompanies]);

  // Derived filter values wrapped in useMemo for stability
  const selectedCompanies = useMemo(
    () => filters.companies || filters.organisations || [],
    [filters.companies, filters.organisations]
  );
  const selectedLocations = useMemo(
    () => filters.locations || [],
    [filters.locations]
  );
  const selectedSkills = useMemo(
    () => filters.skills || [],
    [filters.skills]
  );
  const selectedDegrees = useMemo(
    () => (filters.degrees as DegreeType[]) || [],
    [filters.degrees]
  );
  const selectedEmpTypes = useMemo(
    () => filters.employmentTypes || [],
    [filters.employmentTypes]
  );
  const selectedWorkArrangements = useMemo(
    () => filters.workArrangements || [],
    [filters.workArrangements]
  );

  const expMin = filters.experienceRange?.[0] ?? filters.minExperience ?? 0;
  const expMax = filters.experienceRange?.[1] ?? filters.maxExperience ?? 15;
  const isAnyExp = expMin <= 0 && expMax >= 15;

  // Total active filter count calculation
  const totalActiveCount = useMemo(() => {
    let count = 0;
    if (selectedLocations.length > 0) count += selectedLocations.length;
    if (filters.remoteEligible) count += 1;

    const waCount = Math.max(
      selectedWorkArrangements.length,
      filters.workSetups?.length || 0
    );
    count += waCount;

    const etCount = Math.max(
      selectedEmpTypes.length,
      filters.jobTypes?.length || 0
    );
    count += etCount;

    if (!isAnyExp) count += 1;

    if (filters.isStudent) {
      count += 1;
      if (filters.graduationYears && filters.graduationYears.length > 0) {
        count += filters.graduationYears.length;
      }
    }

    if (selectedSkills.length > 0) count += selectedSkills.length;
    if (selectedDegrees.length > 0) count += selectedDegrees.length;
    if (selectedCompanies.length > 0) count += selectedCompanies.length;

    if (filters.minSalary > 0) count += 1;
    if (filters.includeNoSalary || filters.includePayNotMentioned) count += 1;
    if (filters.datePosted && filters.datePosted !== 'all') count += 1;
    if (filters.matchResume) count += 1;
    if (filters.sortBy && filters.sortBy !== 'relevant') count += 1;

    return count;
  }, [
    selectedLocations,
    filters.remoteEligible,
    selectedWorkArrangements,
    filters.workSetups,
    selectedEmpTypes,
    filters.jobTypes,
    isAnyExp,
    filters.isStudent,
    filters.graduationYears,
    selectedSkills,
    selectedDegrees,
    selectedCompanies,
    filters.minSalary,
    filters.includeNoSalary,
    filters.includePayNotMentioned,
    filters.datePosted,
    filters.matchResume,
    filters.sortBy,
  ]);

  // Handlers for Work Arrangement
  const toggleWorkArrangement = (id: WorkArrangement, legacyId: WorkSetup) => {
    const current = selectedWorkArrangements;
    const currentLegacy = filters.workSetups || [];

    const isChecked = current.includes(id) || currentLegacy.includes(legacyId);
    const updated = isChecked ? current.filter((a) => a !== id) : [...current, id];
    const updatedLegacy = isChecked
      ? currentLegacy.filter((s) => s !== legacyId)
      : [...currentLegacy, legacyId];

    onChange({
      workArrangements: updated,
      workSetups: updatedLegacy,
    });
  };

  // Handlers for Employment Type
  const toggleEmploymentType = (id: EmploymentType, legacyId: JobType) => {
    const current = selectedEmpTypes;
    const currentLegacy = filters.jobTypes || [];

    const isChecked = current.includes(id) || currentLegacy.includes(legacyId);
    const updated = isChecked ? current.filter((t) => t !== id) : [...current, id];
    const updatedLegacy = isChecked
      ? currentLegacy.filter((t) => t !== legacyId)
      : [...currentLegacy, legacyId];

    onChange({
      employmentTypes: updated,
      jobTypes: updatedLegacy,
    });
  };

  // Handlers for Locations (Unlimited worldwide selection)
  const addLocation = (loc: string) => {
    const trimmed = loc.trim();
    if (!trimmed) return;
    if (!selectedLocations.some((l) => l.toLowerCase() === trimmed.toLowerCase())) {
      onChange({ locations: [...selectedLocations, trimmed] });
    }
    setLocationSearch('');
  };

  const removeLocation = (loc: string) => {
    onChange({ locations: selectedLocations.filter((l) => l !== loc) });
  };

  const locationSuggestions = searchWorldwideLocations(
    locationSearch,
    selectedLocations,
    14
  );

  // Handlers for Skills (Live autocomplete matching)
  const addSkill = (skill: string) => {
    const trimmed = skill.trim();
    if (!trimmed) return;
    if (!selectedSkills.some((s) => s.toLowerCase() === trimmed.toLowerCase())) {
      onChange({ skills: [...selectedSkills, trimmed] });
    }
    setSkillInput('');
  };

  const removeSkill = (skill: string) => {
    onChange({ skills: selectedSkills.filter((s) => s !== skill) });
  };

  const handleSkillKeyDown = (e: React.KeyboardEvent<HTMLInputElement>) => {
    if (e.key === 'Enter' || e.key === ',') {
      e.preventDefault();
      addSkill(skillInput);
    }
  };

  const skillSuggestions = searchComprehensiveSkills(
    skillInput,
    selectedSkills,
    14
  );

  // Handlers for Degrees
  const toggleDegree = (degree: DegreeType) => {
    const exists = selectedDegrees.includes(degree);
    const updated = exists
      ? selectedDegrees.filter((d) => d !== degree)
      : [...selectedDegrees, degree];
    onChange({ degrees: updated });
  };

  // Handlers for Companies
  const toggleCompany = (companyName: string) => {
    const exists = selectedCompanies.includes(companyName);
    const updated = exists
      ? selectedCompanies.filter((c) => c !== companyName)
      : [...selectedCompanies, companyName];
    onChange({ companies: updated, organisations: updated });
  };

  const filteredCompanyList = companies.filter((c) =>
    c.name.toLowerCase().includes(companySearch.toLowerCase())
  );

  // Filtered Currencies for live search
  const filteredCurrencies = useMemo(() => {
    const q = currencySearch.toLowerCase().trim();
    if (!q) return SUPPORTED_CURRENCIES;
    return SUPPORTED_CURRENCIES.filter((code) => {
      const cfg = CURRENCY_MAP[code];
      return (
        code.toLowerCase().includes(q) ||
        (cfg?.name && cfg.name.toLowerCase().includes(q))
      );
    });
  }, [currencySearch]);

  // Handlers for Salary
  const handleCurrencySelect = (code: string | null) => {
    if (!code) return;
    const newCurr = code as SupportedCurrency;
    setCurrency(newCurr);
    onChange({ currency: newCurr, selectedCurrency: newCurr });
    setIsCurrencyDropdownOpen(false);
    setCurrencySearch('');
    toast.success(`Currency switched to ${newCurr} (${getCurrencySymbol(newCurr)})`);
  };

  const currentLocalSalary = convertUSDToCurrency(filters.minSalary || 0, activeCurrency);

  const handleSalarySliderChange = (e: React.ChangeEvent<HTMLInputElement>) => {
    const localVal = Number(e.target.value);
    const usdEquivalent =
      localVal <= 0 ? 0 : Math.round(convertCurrencyToUSD(localVal, activeCurrency));
    onChange({ minSalary: usdEquivalent });
  };

  const handlePresetSalaryClick = (floor: number) => {
    const usdEquivalent =
      floor <= 0 ? 0 : Math.round(convertCurrencyToUSD(floor, activeCurrency));
    onChange({ minSalary: usdEquivalent });
  };

  const isUnlistedPayChecked = Boolean(
    filters.includeNoSalary ?? filters.includePayNotMentioned
  );

  const toggleUnlistedPay = (checked: boolean) => {
    onChange({
      includeNoSalary: checked,
      includePayNotMentioned: checked,
    });
  };

  const toggleResumeMatch = () => {
    onChange({ matchResume: !filters.matchResume });
  };

  return (
    <aside className="w-full space-y-5">
      {/* Sidebar Header & Expand/Reset Controls */}
      <div className="flex items-center justify-between pb-1 gap-2">
        <div className="flex items-center gap-2 min-w-0">
          <h3 className="text-base sm:text-lg font-black tracking-tight text-foreground flex items-center gap-2 truncate">
            <span>Smart Filters</span>
          </h3>
          {totalActiveCount > 0 && (
            <span className="inline-flex items-center px-2 py-0.5 rounded-full text-xs font-bold bg-violet-600 text-white shrink-0 animate-in fade-in">
              {totalActiveCount}
            </span>
          )}
        </div>

        <div className="flex items-center gap-1 shrink-0">
          <Button
            variant="ghost"
            size="sm"
            onClick={toggleAllSections}
            className="text-xs font-bold text-muted-foreground hover:text-foreground gap-1 h-8 px-2 rounded-lg cursor-pointer"
            title={isAllExpanded ? 'Collapse all sections' : 'Expand all sections'}
          >
            {isAllExpanded ? (
              <>
                <ChevronsDownUp className="w-3.5 h-3.5" />
                <span className="hidden sm:inline">Collapse</span>
              </>
            ) : (
              <>
                <ChevronsUpDown className="w-3.5 h-3.5" />
                <span className="hidden sm:inline">Expand</span>
              </>
            )}
          </Button>

          <Button
            variant="ghost"
            size="sm"
            onClick={() => {
              setLocationSearch('');
              setSkillInput('');
              setCompanySearch('');
              onReset();
            }}
            className="text-xs font-bold text-muted-foreground hover:text-foreground gap-1 h-8 px-2 rounded-lg cursor-pointer"
            title="Reset all filters"
          >
            <RotateCcw className="w-3.5 h-3.5" />
            <span>Reset</span>
          </Button>
        </div>
      </div>

      {/* Profile Matcher Card */}
      <div className="p-3.5 rounded-2xl bg-gradient-to-br from-violet-600/15 via-indigo-600/10 to-violet-600/10 border border-violet-500/35 space-y-2 shadow-xs">
        <div className="flex items-center justify-between">
          <div className="flex items-center gap-2">
            <Sparkles className="w-4 h-4 text-violet-500" />
            <span className="text-sm font-extrabold text-foreground">
              Match with Profile
            </span>
            {onSyncPreferences && (
              <button
                type="button"
                onClick={onSyncPreferences}
                className="text-xs text-violet-600 dark:text-violet-400 font-semibold hover:underline cursor-pointer ml-1"
                title="Sync preferences"
              >
                Sync
              </button>
            )}
          </div>
          <label className="relative inline-flex items-center cursor-pointer">
            <input
              type="checkbox"
              checked={Boolean(filters.matchResume)}
              onChange={toggleResumeMatch}
              className="sr-only peer"
              aria-label="Toggle profile matching"
            />
            <div className="w-10 h-5 bg-secondary peer-focus:outline-hidden rounded-full peer peer-checked:after:translate-x-full peer-checked:after:border-white after:content-[''] after:absolute after:top-[2px] after:left-[2px] after:bg-white after:border-border after:border after:rounded-full after:h-4 after:w-4 after:transition-all peer-checked:bg-violet-600"></div>
          </label>
        </div>
        <p className="text-xs font-medium text-muted-foreground leading-relaxed">
          {filters.matchResume ? (
            <>
              <Flame className="w-3.5 h-3.5 text-amber-500 shrink-0 inline mr-1" />
              Prioritizing roles matching your profile preferences and skills.
            </>
          ) : (
            'Toggle on to re-rank jobs according to your profile preferences & skills.'
          )}
        </p>
      </div>

      {/* Deduplication status alert */}
      {duplicatesMergedCount > 0 && (
        <div className="px-3.5 py-2 rounded-xl bg-emerald-500/10 border border-emerald-500/30 text-xs sm:text-sm text-emerald-600 dark:text-emerald-400 font-semibold flex items-center justify-between shadow-2xs">
          <span>Deduplication Active</span>
          <span className="font-mono font-bold">{duplicatesMergedCount} merged</span>
        </div>
      )}

      {/* 1. LOCATIONS SECTION */}
      <FilterSection
        id="locations"
        title="Locations"
        icon={MapPin}
        isOpen={sectionsOpen.locations}
        onOpenChange={(open) => toggleSection('locations', open)}
        activeBadge={selectedLocations.length > 0 ? `${selectedLocations.length} locations` : undefined}
        onClear={
          selectedLocations.length > 0 || filters.remoteEligible
            ? () => onChange({ locations: [], remoteEligible: false })
            : undefined
        }
      >
        <div className="space-y-3">
          <p className="text-xs text-muted-foreground font-medium">
            Search any city, country, or remote hub worldwide. Select as many as you want.
          </p>

          {/* Location search input */}
          <div className="relative">
            <Search className="w-3.5 h-3.5 absolute left-3 top-1/2 -translate-y-1/2 text-muted-foreground" />
            <input
              type="text"
              placeholder="Search all locations of the world..."
              value={locationSearch}
              onChange={(e) => setLocationSearch(e.target.value)}
              onKeyDown={(e) => {
                if (e.key === 'Enter') {
                  e.preventDefault();
                  if (locationSuggestions.length > 0) {
                    addLocation(locationSuggestions[0]);
                  } else {
                    addLocation(locationSearch);
                  }
                }
              }}
              className="w-full h-8 pl-8 pr-8 text-xs rounded-xl bg-secondary/50 border border-border focus:outline-hidden focus:ring-1 focus:ring-violet-500 text-foreground"
            />
            {locationSearch && (
              <button
                type="button"
                onClick={() => addLocation(locationSearch)}
                className="absolute right-2 top-1/2 -translate-y-1/2 p-1 text-violet-600 hover:text-violet-700 cursor-pointer"
                title="Add location"
              >
                <Plus className="w-3.5 h-3.5" />
              </button>
            )}
          </div>

          {/* Autocomplete / Suggested Location Chips */}
          {locationSuggestions.length > 0 && (
            <div className="space-y-1">
              <span className="text-[11px] font-semibold text-muted-foreground block">
                {locationSearch ? 'Matching locations:' : 'Popular worldwide suggestions:'}
              </span>
              <div className="flex flex-wrap gap-1 max-h-28 overflow-y-auto pr-1">
                {locationSuggestions.map((loc) => (
                  <button
                    key={loc}
                    type="button"
                    onClick={() => addLocation(loc)}
                    className="inline-flex items-center gap-1 px-2 py-0.5 rounded-lg text-[11px] font-medium bg-secondary/60 hover:bg-violet-500/10 hover:text-violet-600 text-muted-foreground border border-border/50 cursor-pointer transition-colors"
                  >
                    <Plus className="w-3 h-3 text-muted-foreground" />
                    <span>{loc}</span>
                  </button>
                ))}
              </div>
            </div>
          )}

          {/* Selected Location Chips */}
          {selectedLocations.length > 0 && (
            <div className="space-y-1 pt-1">
              <div className="flex items-center justify-between text-[11px] font-semibold text-muted-foreground">
                <span>Selected ({selectedLocations.length}):</span>
                <button
                  type="button"
                  onClick={() => onChange({ locations: [] })}
                  className="text-violet-600 hover:underline cursor-pointer"
                >
                  Clear all
                </button>
              </div>
              <div className="flex flex-wrap gap-1.5 max-h-32 overflow-y-auto pr-1">
                {selectedLocations.map((loc) => (
                  <span
                    key={loc}
                    className="inline-flex items-center gap-1.5 px-2.5 py-1 rounded-xl text-xs font-semibold bg-violet-500/10 text-violet-700 dark:text-violet-300 border border-violet-500/30"
                  >
                    <MapPin className="w-3 h-3 text-violet-500 shrink-0" />
                    <span className="truncate max-w-[130px]">{loc}</span>
                    <button
                      type="button"
                      onClick={() => removeLocation(loc)}
                      className="text-violet-600 hover:text-violet-900 dark:hover:text-white ml-0.5 cursor-pointer"
                      aria-label={`Remove ${loc}`}
                    >
                      <X className="w-3 h-3" />
                    </button>
                  </span>
                ))}
              </div>
            </div>
          )}

          {/* Remote eligible checkbox */}
          <div className="pt-1 border-t border-border/40">
            <label className="flex items-center gap-2.5 text-xs sm:text-sm text-muted-foreground hover:text-foreground cursor-pointer select-none">
              <Checkbox
                id="remote-eligible"
                checked={Boolean(filters.remoteEligible)}
                onCheckedChange={(checked) =>
                  onChange({ remoteEligible: Boolean(checked) })
                }
              />
              <span
                className={
                  filters.remoteEligible
                    ? 'text-foreground font-bold'
                    : 'font-medium'
                }
              >
                Include remote-eligible roles (optional)
              </span>
            </label>
          </div>
        </div>
      </FilterSection>

      <Separator className="bg-border/60" />

      {/* 2. WORK ARRANGEMENT SECTION */}
      <FilterSection
        id="workArrangement"
        title="Work Arrangement"
        icon={MapPin}
        isOpen={sectionsOpen.workArrangement}
        onOpenChange={(open) => toggleSection('workArrangement', open)}
        activeBadge={
          selectedWorkArrangements.length > 0 || (filters.workSetups?.length || 0) > 0
            ? `${Math.max(selectedWorkArrangements.length, filters.workSetups?.length || 0)} selected`
            : undefined
        }
        onClear={
          selectedWorkArrangements.length > 0 || (filters.workSetups?.length || 0) > 0
            ? () => onChange({ workArrangements: [], workSetups: [] })
            : undefined
        }
      >
        <div className="space-y-2">
          {WORK_ARRANGEMENTS.map((setup) => {
            const isChecked =
              selectedWorkArrangements.includes(setup.id) ||
              Boolean(filters.workSetups?.includes(setup.legacyId));
            return (
              <label
                key={setup.id}
                className="flex items-center gap-3 text-sm text-muted-foreground hover:text-foreground cursor-pointer select-none py-1 px-1 rounded-lg hover:bg-secondary/40 transition-colors"
              >
                <Checkbox
                  checked={isChecked}
                  onCheckedChange={() =>
                    toggleWorkArrangement(setup.id, setup.legacyId)
                  }
                />
                <span
                  className={
                    isChecked
                      ? 'text-foreground font-bold text-sm'
                      : 'text-sm font-medium'
                  }
                >
                  {setup.label}
                </span>
              </label>
            );
          })}
        </div>
      </FilterSection>

      <Separator className="bg-border/60" />

      {/* 3. EMPLOYMENT TYPE SECTION */}
      <FilterSection
        id="employmentType"
        title="Employment Type"
        icon={Briefcase}
        isOpen={sectionsOpen.employmentType}
        onOpenChange={(open) => toggleSection('employmentType', open)}
        activeBadge={
          selectedEmpTypes.length > 0 || (filters.jobTypes?.length || 0) > 0
            ? `${Math.max(selectedEmpTypes.length, filters.jobTypes?.length || 0)} selected`
            : undefined
        }
        onClear={
          selectedEmpTypes.length > 0 || (filters.jobTypes?.length || 0) > 0
            ? () => onChange({ employmentTypes: [], jobTypes: [] })
            : undefined
        }
      >
        <div className="space-y-2">
          {EMPLOYMENT_TYPES.map((type) => {
            const isChecked =
              selectedEmpTypes.includes(type.id) ||
              Boolean(filters.jobTypes?.includes(type.legacyId));
            return (
              <label
                key={type.id}
                className="flex items-center gap-3 text-sm text-muted-foreground hover:text-foreground cursor-pointer select-none py-1 px-1 rounded-lg hover:bg-secondary/40 transition-colors"
              >
                <Checkbox
                  checked={isChecked}
                  onCheckedChange={() =>
                    toggleEmploymentType(type.id, type.legacyId)
                  }
                />
                <span
                  className={
                    isChecked
                      ? 'text-foreground font-bold text-sm'
                      : 'text-sm font-medium'
                  }
                >
                  {type.label}
                </span>
              </label>
            );
          })}
        </div>
      </FilterSection>

      <Separator className="bg-border/60" />

      {/* 4. EXPERIENCE & EARLY CAREER SECTION */}
      <FilterSection
        id="experience"
        title="Experience"
        icon={Layers}
        isOpen={sectionsOpen.experience}
        onOpenChange={(open) => toggleSection('experience', open)}
        activeBadge={
          filters.isStudent
            ? 'Early Career active'
            : formatExperienceBadge(expMin, expMax)
        }
        onClear={
          isAnyExp && !filters.isStudent
            ? undefined
            : () =>
                onChange({
                  experienceRange: [0, 15],
                  minExperience: 0,
                  maxExperience: 15,
                  isStudent: false,
                  studentCriteriaOptional: false,
                  graduationYears: [],
                  degrees: [],
                })
        }
        clearText="Reset"
      >
        <div className="space-y-4">
          <ExperienceRangeFilter
            showHeader={false}
            value={
              filters.experienceRange || [
                filters.minExperience ?? 0,
                filters.maxExperience ?? 15,
              ]
            }
            onChange={(range) =>
              onChange({
                experienceRange: range,
                minExperience: range[0],
                maxExperience: range[1],
              })
            }
          />

          {/* Students & Early Career Sub-Section nested inside Experience */}
          <div className="pt-2 border-t border-border/40">
            <StudentFilterSection
              enabled={Boolean(filters.isStudent)}
              isOptional={Boolean(filters.studentCriteriaOptional)}
              graduationBatches={(filters.graduationYears as string[]) || []}
              degrees={(filters.degrees as string[]) || []}
              onToggleEnabled={(enabled) => onChange({ isStudent: enabled })}
              onToggleOptional={(isOpt) => onChange({ studentCriteriaOptional: isOpt })}
              onToggleBatch={(batch) => {
                const prev = (filters.graduationYears as string[]) || [];
                const next = prev.includes(batch)
                  ? prev.filter((b) => b !== batch)
                  : [...prev, batch];
                onChange({ graduationYears: next });
              }}
              onToggleDegree={(degree) => {
                const prev = (filters.degrees as string[]) || [];
                const next = prev.includes(degree)
                  ? prev.filter((d) => d !== degree)
                  : [...prev, degree as DegreeType];
                onChange({ degrees: next as DegreeType[] });
              }}
              onClear={() =>
                onChange({
                  isStudent: false,
                  studentCriteriaOptional: false,
                  graduationYears: [],
                  degrees: [],
                })
              }
            />
          </div>
        </div>
      </FilterSection>

      <Separator className="bg-border/60" />

      {/* 5. SKILLS & QUALIFICATIONS SECTION */}
      <FilterSection
        id="skills"
        title="Skills & Qualifications"
        icon={Code2}
        isOpen={sectionsOpen.skills}
        onOpenChange={(open) => toggleSection('skills', open)}
        activeBadge={
          selectedSkills.length > 0 ? `${selectedSkills.length} skills` : undefined
        }
        onClear={selectedSkills.length > 0 ? () => onChange({ skills: [] }) : undefined}
      >
        <div className="space-y-3">
          {/* Skill Tag Input */}
          <div className="relative">
            <Search className="w-3.5 h-3.5 absolute left-3 top-1/2 -translate-y-1/2 text-muted-foreground" />
            <input
              type="text"
              placeholder="Search or add skill..."
              value={skillInput}
              onChange={(e) => setSkillInput(e.target.value)}
              onKeyDown={(e) => {
                if (e.key === 'Enter' || e.key === ',') {
                  e.preventDefault();
                  if (skillSuggestions.length > 0) {
                    addSkill(skillSuggestions[0]);
                  } else {
                    addSkill(skillInput);
                  }
                }
              }}
              className="w-full h-8 pl-8 pr-8 text-xs rounded-xl bg-secondary/50 border border-border focus:outline-hidden focus:ring-1 focus:ring-violet-500 text-foreground"
            />
            {skillInput && (
              <button
                type="button"
                onClick={() => addSkill(skillInput)}
                className="absolute right-2 top-1/2 -translate-y-1/2 p-1 text-violet-600 hover:text-violet-700 cursor-pointer"
                title="Add skill tag"
              >
                <Plus className="w-3.5 h-3.5" />
              </button>
            )}
          </div>

          {/* Autocomplete / Suggested Skill Chips */}
          {skillSuggestions.length > 0 && (
            <div className="space-y-1">
              <span className="text-[11px] font-semibold text-muted-foreground block">
                {skillInput ? 'Matching skills:' : 'Popular tech stack:'}
              </span>
              <div className="flex flex-wrap gap-1 max-h-28 overflow-y-auto pr-1">
                {skillSuggestions.map((sk) => (
                  <button
                    key={sk}
                    type="button"
                    onClick={() => addSkill(sk)}
                    className="inline-flex items-center gap-1 px-2 py-0.5 rounded-lg text-[11px] font-medium bg-secondary/60 hover:bg-violet-500/10 hover:text-violet-600 text-muted-foreground border border-border/50 cursor-pointer transition-colors"
                  >
                    <Plus className="w-3 h-3 text-muted-foreground" />
                    <span>{sk}</span>
                  </button>
                ))}
              </div>
            </div>
          )}

          {/* Selected Skill Tags */}
          {selectedSkills.length > 0 && (
            <div className="space-y-1 pt-1">
              <div className="flex items-center justify-between text-[11px] font-semibold text-muted-foreground">
                <span>Selected ({selectedSkills.length}):</span>
                <button
                  type="button"
                  onClick={() => onChange({ skills: [] })}
                  className="text-violet-600 hover:underline cursor-pointer"
                >
                  Clear all
                </button>
              </div>
              <div className="flex flex-wrap gap-1.5 max-h-32 overflow-y-auto pr-1">
                {selectedSkills.map((sk) => (
                  <span
                    key={sk}
                    className="inline-flex items-center gap-1.5 px-2.5 py-1 rounded-xl text-xs font-semibold bg-violet-500/10 text-violet-700 dark:text-violet-300 border border-violet-500/30 shadow-2xs"
                  >
                    <Code2 className="w-3 h-3 text-violet-500" />
                    <span>{sk}</span>
                    <button
                      type="button"
                      onClick={() => removeSkill(sk)}
                      className="text-violet-600 hover:text-violet-900 dark:hover:text-white ml-0.5 cursor-pointer"
                      aria-label={`Remove skill ${sk}`}
                    >
                      <X className="w-3 h-3" />
                    </button>
                  </span>
                ))}
              </div>
            </div>
          )}
        </div>
      </FilterSection>

      <Separator className="bg-border/60" />

      {/* 8. ORGANISATIONS (COMPANIES) SECTION */}
      <FilterSection
        id="organisations"
        title="Organisations"
        icon={Building2}
        isOpen={sectionsOpen.organisations}
        onOpenChange={(open) => toggleSection('organisations', open)}
        activeBadge={
          selectedCompanies.length > 0
            ? `${selectedCompanies.length} selected`
            : undefined
        }
        onClear={
          selectedCompanies.length > 0
            ? () => onChange({ companies: [], organisations: [] })
            : undefined
        }
      >
        <div className="space-y-3">
          {/* Quick Filter Search */}
          <div className="relative">
            <Search className="w-3.5 h-3.5 absolute left-3 top-1/2 -translate-y-1/2 text-muted-foreground" />
            <input
              type="text"
              placeholder="Search organisations..."
              value={companySearch}
              onChange={(e) => setCompanySearch(e.target.value)}
              className="w-full h-8 pl-8 pr-3 text-xs rounded-xl bg-secondary/50 border border-border focus:outline-hidden focus:ring-1 focus:ring-violet-500 text-foreground"
            />
          </div>

          {/* Selected company chips */}
          {selectedCompanies.length > 0 && (
            <div className="flex flex-wrap gap-1">
              {selectedCompanies.map((cName) => (
                <span
                  key={cName}
                  className="inline-flex items-center gap-1 px-2 py-0.5 rounded-lg text-xs font-semibold bg-violet-500/10 text-violet-700 dark:text-violet-300 border border-violet-500/30"
                >
                  <span className="truncate max-w-[120px]">
                    {getCanonicalCompanyName(cName)}
                  </span>
                  <button
                    type="button"
                    onClick={() => toggleCompany(cName)}
                    className="text-violet-600 hover:text-violet-900 dark:hover:text-white"
                  >
                    <X className="w-3 h-3" />
                  </button>
                </span>
              ))}
            </div>
          )}

          {/* Scrollable list */}
          <div className="space-y-1 max-h-56 overflow-y-auto pr-1">
            {filteredCompanyList.map((comp) => {
              const isChecked = selectedCompanies.includes(comp.name);
              const compLogo = getCompanyLogo(comp.name);
              const canonicalName = getCanonicalCompanyName(comp.name);
              return (
                <label
                  key={comp.name}
                  className={cn(
                    'flex items-center justify-between text-sm py-1.5 px-2 rounded-xl cursor-pointer select-none transition-all',
                    isChecked
                      ? 'bg-violet-500/10 text-violet-900 dark:text-violet-200 font-bold border border-violet-500/30'
                      : 'text-muted-foreground hover:text-foreground hover:bg-secondary/60'
                  )}
                >
                  <div className="flex items-center gap-2.5 min-w-0">
                    <Checkbox
                      checked={isChecked}
                      onCheckedChange={() => toggleCompany(comp.name)}
                    />
                    <div className="w-5 h-5 rounded-md bg-white p-0.5 shrink-0 flex items-center justify-center border border-border/40 overflow-hidden shadow-2xs">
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
                          }
                        }}
                      />
                    </div>
                    <span className="truncate text-sm">{canonicalName}</span>
                  </div>
                  <span className="text-xs font-mono font-bold px-2 py-0.5 rounded-lg bg-secondary text-muted-foreground shrink-0">
                    {comp.count}
                  </span>
                </label>
              );
            })}
          </div>
        </div>
      </FilterSection>

      <Separator className="bg-border/60" />

      {/* 8. SALARY FILTER SECTION */}
      <FilterSection
        id="salary"
        title="Salary Filter"
        icon={DollarSign}
        isOpen={sectionsOpen.salary}
        onOpenChange={(open) => toggleSection('salary', open)}
        activeBadge={
          filters.minSalary > 0
            ? `≥ ${formatSalaryFilterLabel(filters.minSalary, activeCurrency)}`
            : isUnlistedPayChecked
              ? 'Unlisted included'
              : undefined
        }
        onClear={
          filters.minSalary > 0 || filters.maxSalary || isUnlistedPayChecked
            ? () =>
                onChange({
                  minSalary: 0,
                  maxSalary: undefined,
                  includeNoSalary: false,
                  includePayNotMentioned: false,
                })
            : undefined
        }
      >
        <div className="space-y-4">
          {/* Searchable Multi-Currency Selector */}
          <div className="space-y-1.5 relative">
            <label className="text-xs font-bold text-foreground flex items-center justify-between">
              <span className="flex items-center gap-1.5">
                <Coins className="w-3.5 h-3.5 text-violet-500" />
                <span>Currency</span>
              </span>
              <span className="text-[11px] font-mono text-muted-foreground">
                Active: {activeCurrency} ({getCurrencySymbol(activeCurrency)})
              </span>
            </label>

            <div className="relative">
              <button
                type="button"
                onClick={() => setIsCurrencyDropdownOpen(!isCurrencyDropdownOpen)}
                className="w-full h-9 px-3 rounded-xl text-xs sm:text-sm font-bold bg-secondary/50 border border-border flex items-center justify-between hover:bg-secondary/70 transition-colors cursor-pointer"
              >
                <span>
                  {activeCurrency} ({currencyConfig.symbol}) - {currencyConfig.name}
                </span>
                <ChevronDown className="w-4 h-4 text-muted-foreground" />
              </button>

              {isCurrencyDropdownOpen && (
                <div className="absolute top-full left-0 right-0 mt-1 p-2 rounded-2xl bg-card border border-border shadow-xl z-30 space-y-2">
                  <div className="relative">
                    <Search className="w-3.5 h-3.5 absolute left-2.5 top-1/2 -translate-y-1/2 text-muted-foreground" />
                    <input
                      type="text"
                      placeholder="Search currency code or name..."
                      value={currencySearch}
                      onChange={(e) => setCurrencySearch(e.target.value)}
                      className="w-full h-8 pl-8 pr-2 text-xs rounded-xl bg-secondary/50 border border-border focus:outline-none focus:ring-1 focus:ring-violet-500 text-foreground"
                      autoFocus
                    />
                  </div>

                  <div className="max-h-44 overflow-y-auto space-y-1 pr-1">
                    {filteredCurrencies.map((code) => {
                      const cfg = CURRENCY_MAP[code];
                      const isSelected = activeCurrency === code;
                      return (
                        <button
                          key={code}
                          type="button"
                          onClick={() => handleCurrencySelect(code)}
                          className={cn(
                            "w-full text-left px-2.5 py-1.5 rounded-lg text-xs font-medium flex items-center justify-between transition-colors cursor-pointer",
                            isSelected
                              ? "bg-violet-600 text-white font-bold"
                              : "hover:bg-secondary text-foreground"
                          )}
                        >
                          <span>
                            <span className="font-bold">{code}</span> ({cfg?.symbol || '$'}) - {cfg?.name || code}
                          </span>
                          {isSelected && <Check className="w-3 h-3 stroke-[3]" />}
                        </button>
                      );
                    })}
                    {filteredCurrencies.length === 0 && (
                      <p className="text-xs text-muted-foreground text-center py-2">
                        No matching currencies
                      </p>
                    )}
                  </div>
                </div>
              )}
            </div>
          </div>

          {/* Typed Range Inputs (Min & Max apart from slider) */}
          <div className="space-y-1">
            <span className="text-xs font-bold text-muted-foreground block">
              Salary Range ({getCurrencySymbol(activeCurrency)})
            </span>
            <div className="grid grid-cols-2 gap-2">
              <div>
                <label className="text-[10px] uppercase font-bold text-muted-foreground block mb-0.5">
                  Min Salary
                </label>
                <div className="relative">
                  <span className="absolute left-2.5 top-1/2 -translate-y-1/2 text-xs font-bold text-muted-foreground select-none">
                    {getCurrencySymbol(activeCurrency)}
                  </span>
                  <input
                    type="number"
                    min={0}
                    step={currencyConfig.sliderStep}
                    placeholder="0"
                    value={
                      filters.minSalary
                        ? Math.round(convertUSDToCurrency(filters.minSalary, activeCurrency))
                        : ''
                    }
                    onChange={(e) => {
                      const val = e.target.value === '' ? 0 : Number(e.target.value);
                      const usd = val <= 0 ? 0 : Math.round(convertCurrencyToUSD(val, activeCurrency));
                      onChange({ minSalary: usd });
                    }}
                    className="w-full h-8 pl-6 pr-2 text-xs font-semibold rounded-xl bg-secondary/50 border border-border focus:outline-none focus:ring-1 focus:ring-violet-500 text-foreground"
                  />
                </div>
              </div>

              <div>
                <label className="text-[10px] uppercase font-bold text-muted-foreground block mb-0.5">
                  Max Salary
                </label>
                <div className="relative">
                  <span className="absolute left-2.5 top-1/2 -translate-y-1/2 text-xs font-bold text-muted-foreground select-none">
                    {getCurrencySymbol(activeCurrency)}
                  </span>
                  <input
                    type="number"
                    min={0}
                    step={currencyConfig.sliderStep}
                    placeholder="No max"
                    value={
                      filters.maxSalary
                        ? Math.round(convertUSDToCurrency(filters.maxSalary, activeCurrency))
                        : ''
                    }
                    onChange={(e) => {
                      const val = e.target.value === '' ? undefined : Number(e.target.value);
                      const usd =
                        val === undefined || val <= 0
                          ? undefined
                          : Math.round(convertCurrencyToUSD(val, activeCurrency));
                      onChange({ maxSalary: usd });
                    }}
                    className="w-full h-8 pl-6 pr-2 text-xs font-semibold rounded-xl bg-secondary/50 border border-border focus:outline-none focus:ring-1 focus:ring-violet-500 text-foreground"
                  />
                </div>
              </div>
            </div>
          </div>

          {/* Dynamic Slider Label */}
          <div className="flex items-center justify-between">
            <span className="text-xs font-bold text-muted-foreground">
              Minimum Salary Slider
            </span>
            <span className="text-sm font-mono font-black text-emerald-600 dark:text-emerald-400">
              {filters.minSalary === 0
                ? 'Any'
                : formatSalaryFilterLabel(filters.minSalary, activeCurrency)}
            </span>
          </div>

          {/* Dynamic Slider */}
          <div className="space-y-1.5">
            <input
              type="range"
              min={0}
              max={currencyConfig.sliderMax}
              step={currencyConfig.sliderStep}
              value={currentLocalSalary}
              onChange={handleSalarySliderChange}
              className="w-full h-2 bg-secondary rounded-lg appearance-none cursor-pointer accent-violet-600"
              aria-label="Minimum salary range"
            />

            {/* Slider Scale Endpoints */}
            <div className="flex justify-between text-xs font-mono font-semibold text-muted-foreground select-none">
              <span>{getCurrencySymbol(activeCurrency)}0</span>
              <span>
                {formatSalaryFilterLabel(
                  convertCurrencyToUSD(
                    currencyConfig.sliderMax / 2,
                    activeCurrency
                  ),
                  activeCurrency
                )}
              </span>
              <span>
                {formatSalaryFilterLabel(
                  convertCurrencyToUSD(
                    currencyConfig.sliderMax,
                    activeCurrency
                  ),
                  activeCurrency
                )}
                +
              </span>
            </div>
          </div>

          {/* Quick preset chips */}
          <div className="space-y-1.5">
            <span className="text-[11px] font-semibold text-muted-foreground uppercase tracking-wider block">
              Quick Presets
            </span>
            <div className="flex flex-wrap gap-1.5">
              {currencyConfig.presetFloors.map((floor) => {
                const usdEquivalent = Math.round(
                  convertCurrencyToUSD(floor, activeCurrency)
                );
                const isActive =
                  floor === 0
                    ? filters.minSalary === 0
                    : Math.abs(filters.minSalary - usdEquivalent) <
                      convertCurrencyToUSD(currencyConfig.sliderStep, activeCurrency);

                const label =
                  floor === 0
                    ? 'Any'
                    : formatSalaryFilterLabel(usdEquivalent, activeCurrency);

                return (
                  <button
                    key={floor}
                    type="button"
                    onClick={() => handlePresetSalaryClick(floor)}
                    className={cn(
                      'px-2.5 py-1 rounded-lg text-xs font-semibold cursor-pointer transition-all border select-none',
                      isActive
                        ? 'bg-violet-600 text-white border-violet-600 shadow-2xs'
                        : 'bg-secondary/50 hover:bg-secondary text-muted-foreground hover:text-foreground border-border/60'
                    )}
                  >
                    {label}
                  </button>
                );
              })}
            </div>
          </div>

          {/* Unlisted Pay Checkbox */}
          <div className="pt-2 border-t border-border/40">
            <label className="flex items-start gap-2.5 text-xs sm:text-sm text-muted-foreground hover:text-foreground cursor-pointer select-none">
              <Checkbox
                id="unlisted-pay"
                checked={isUnlistedPayChecked}
                onCheckedChange={(checked) => toggleUnlistedPay(Boolean(checked))}
                className="mt-0.5"
              />
              <div className="space-y-0.5">
                <span
                  className={
                    isUnlistedPayChecked
                      ? 'text-foreground font-bold block'
                      : 'font-medium block'
                  }
                >
                  Include unlisted pay
                </span>
                <span className="text-[11px] text-muted-foreground leading-normal block">
                  Show jobs where compensation is not publicly disclosed.
                </span>
              </div>
            </label>
          </div>
        </div>
      </FilterSection>

      <Separator className="bg-border/60" />

      {/* 10. DATE POSTED SECTION */}
      <FilterSection
        id="datePosted"
        title="Date Posted"
        icon={Calendar}
        isOpen={sectionsOpen.datePosted}
        onOpenChange={(open) => toggleSection('datePosted', open)}
        activeBadge={
          filters.datePosted && filters.datePosted !== 'all'
            ? DATE_OPTIONS.find((o) => o.id === filters.datePosted)?.label
            : undefined
        }
        onClear={
          filters.datePosted && filters.datePosted !== 'all'
            ? () => onChange({ datePosted: 'all' })
            : undefined
        }
      >
        <div className="grid grid-cols-2 gap-2">
          {DATE_OPTIONS.map((opt) => {
            const isSelected = filters.datePosted === opt.id;
            return (
              <button
                key={opt.id}
                type="button"
                onClick={() => onChange({ datePosted: opt.id })}
                className={cn(
                  'px-3 py-2 rounded-xl text-xs sm:text-sm font-bold text-left transition-all border cursor-pointer',
                  isSelected
                    ? 'bg-violet-600 text-white border-violet-500 shadow-2xs'
                    : 'bg-card/70 text-muted-foreground border-border/80 hover:text-foreground hover:bg-secondary/60'
                )}
              >
                {opt.label}
              </button>
            );
          })}
        </div>
      </FilterSection>

      <Separator className="bg-border/60" />

      {/* 11. SORT BY SECTION */}
      <FilterSection
        id="sortBy"
        title="Sort By"
        icon={ArrowUpDown}
        isOpen={sectionsOpen.sortBy}
        onOpenChange={(open) => toggleSection('sortBy', open)}
        activeBadge={
          filters.sortBy === 'newest'
            ? 'Date'
            : filters.sortBy === 'salary'
              ? 'Salary'
              : 'Relevance'
        }
        onClear={
          filters.sortBy && filters.sortBy !== 'relevant'
            ? () => onChange({ sortBy: 'relevant' })
            : undefined
        }
      >
        <div className="grid grid-cols-3 gap-1.5 p-1 bg-secondary/50 rounded-xl border border-border/60">
          <button
            type="button"
            onClick={() => onChange({ sortBy: 'relevant' })}
            className={cn(
              'flex items-center justify-center gap-1.5 py-1.5 px-2 rounded-lg text-xs font-bold transition-all cursor-pointer',
              filters.sortBy === 'relevant' || !filters.sortBy
                ? 'bg-violet-600 text-white shadow-2xs'
                : 'text-muted-foreground hover:text-foreground'
            )}
          >
            <Sparkles className="w-3.5 h-3.5" />
            <span>Relevance</span>
          </button>

          <button
            type="button"
            onClick={() => onChange({ sortBy: 'newest' })}
            className={cn(
              'flex items-center justify-center gap-1.5 py-1.5 px-2 rounded-lg text-xs font-bold transition-all cursor-pointer',
              filters.sortBy === 'newest'
                ? 'bg-violet-600 text-white shadow-2xs'
                : 'text-muted-foreground hover:text-foreground'
            )}
          >
            <Calendar className="w-3.5 h-3.5" />
            <span>Date</span>
          </button>

          <button
            type="button"
            onClick={() => onChange({ sortBy: 'salary' })}
            className={cn(
              'flex items-center justify-center gap-1.5 py-1.5 px-2 rounded-lg text-xs font-bold transition-all cursor-pointer',
              filters.sortBy === 'salary'
                ? 'bg-violet-600 text-white shadow-2xs'
                : 'text-muted-foreground hover:text-foreground'
            )}
          >
            <DollarSign className="w-3.5 h-3.5" />
            <span>Salary</span>
          </button>
        </div>
      </FilterSection>
    </aside>
  );
}
