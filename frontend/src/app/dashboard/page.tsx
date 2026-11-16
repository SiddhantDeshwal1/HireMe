"use client";

import React, { useEffect, useState, Suspense } from "react";
import { useRouter, useSearchParams, usePathname } from "next/navigation";
import { AnimatePresence } from "framer-motion";
import {
  Search,
  SlidersHorizontal,
  ArrowUpDown,
  Sparkles,
  X,
  ChevronLeft,
  ChevronRight,
  Building2,
  MapPin,
  GraduationCap,
  Layers,
  LayoutGrid,
  List,
} from "lucide-react";
import { usePreferences } from "@/context/PreferencesContext";
import {
  CompanyOption,
  ExperienceLevel,
  JobFilters,
  JobPosting,
  JobType,
  PaginationDetails,
  WorkSetup,
} from "@/types/job";
import { fetchCompanies, fetchJobs, fetchUserProfile } from "@/lib/api";
import { FilterSidebar } from "@/components/dashboard/FilterSidebar";
import { JobCard } from "@/components/dashboard/JobCard";
import { ZeroResultsEmptyState } from "@/components/dashboard/ZeroResultsEmptyState";
import { LoadingFeedSkeleton } from "@/components/dashboard/LoadingFeedSkeleton";
import { Button } from "@/components/ui/button";
import {
  Sheet,
  SheetContent,
  SheetHeader,
  SheetTitle,
  SheetDescription,
  SheetFooter,
} from "@/components/ui/sheet";
import { toast } from "sonner";

/**
 * Generates a windowed pagination page list with ellipsis ('...').
 * Guarantees a compact UI that never exceeds 7 pill buttons,
 * preventing horizontal screen overflow.
 */
function getPaginationPages(
  current: number,
  total: number,
): (number | "...")[] {
  if (total <= 7) {
    return Array.from({ length: total }, (_, i) => i + 1);
  }

  // Near the start: 1, 2, 3, 4, 5, '...', total
  if (current <= 4) {
    return [1, 2, 3, 4, 5, "...", total];
  }

  // Near the end: 1, '...', total - 4, total - 3, total - 2, total - 1, total
  if (current >= total - 3) {
    return [1, "...", total - 4, total - 3, total - 2, total - 1, total];
  }

  // In the middle: 1, '...', current - 1, current, current + 1, '...', total
  return [1, "...", current - 1, current, current + 1, "...", total];
}

function DashboardContent() {
  const router = useRouter();
  const pathname = usePathname();
  const searchParams = useSearchParams();
  const { profile } = usePreferences();

  const [availableCompanies, setAvailableCompanies] = useState<CompanyOption[]>(
    [],
  );
  const [resumeSkills, setResumeSkills] = useState<string[]>([]);
  const [viewMode, setViewMode] = useState<"gallery" | "list">("gallery");

  // Initialize filters directly from URL search params (Requirement 2)
  const [filters, setFilters] = useState<JobFilters>(() => {
    const q = searchParams.get("search") || searchParams.get("q") || "";
    const page = parseInt(searchParams.get("page") || "1", 10) || 1;
    const sort = (searchParams.get("sort_by") ||
      searchParams.get("sort") ||
      "relevant") as JobFilters["sortBy"];
    const date = (searchParams.get("date_posted") ||
      "all") as JobFilters["datePosted"];

    // Check if user has an explicitly configured profile or resume
    const hasConfiguredProfile = Boolean(
      profile.onboardingCompleted &&
      ((profile.preferences?.targetRoles && profile.preferences.targetRoles.length > 0) ||
       (resumeSkills && resumeSkills.length > 0))
    );

    const wsParam =
      searchParams.get("work_arrangement") || searchParams.get("work_setup");
    const ws = wsParam
      ? (wsParam
          .split(",")
          .map((s) => s.trim())
          .filter(Boolean) as WorkSetup[])
      : (hasConfiguredProfile ? profile.preferences.workSetups : []);

    const jtParam =
      searchParams.get("employment_type") || searchParams.get("job_type");
    const jt = jtParam
      ? (jtParam
          .split(",")
          .map((s) => s.trim())
          .filter(Boolean) as JobType[])
      : (hasConfiguredProfile ? profile.preferences.jobTypes : []);

    const el = searchParams.has("experience_level")
      ? (searchParams
          .get("experience_level")
          ?.split(",")
          .map((s) => s.trim())
          .filter(Boolean) as ExperienceLevel[])
      : (hasConfiguredProfile ? profile.preferences.experienceLevels : []);

    // Experience range & unmentioned flag
    const minExpParam = searchParams.get("min_exp");
    const maxExpParam = searchParams.get("max_exp");
    const parsedMinExp = minExpParam !== null ? parseInt(minExpParam, 10) : 0;
    const parsedMaxExp = maxExpParam !== null ? parseInt(maxExpParam, 10) : 15;
    const minExp = isNaN(parsedMinExp) ? 0 : parsedMinExp;
    const maxExp = isNaN(parsedMaxExp) ? 15 : parsedMaxExp;
    const expRange: [number, number] = [minExp, maxExp];
    const includeUnmentionedExp =
      searchParams.get("include_unmentioned_exp") === "true";

    // Student mode
    const isStudent = searchParams.get("is_student") === "true";
    const gradYearsRaw =
      searchParams.get("grad_years") || searchParams.get("graduation_years");
    const gradYears = gradYearsRaw
      ? gradYearsRaw
          .split(",")
          .map((y) => y.trim())
          .filter(Boolean)
      : [];
    const degrees = searchParams.get("degrees")
      ? searchParams
          .get("degrees")!
          .split(",")
          .map((d) => d.trim())
          .filter(Boolean)
      : [];
    const studentOptional = searchParams.get("student_optional") === "true";
    const strictStudentMatching = searchParams.has("strict_student_matching")
      ? searchParams.get("strict_student_matching") === "true"
      : !studentOptional;

    // Salary range
    const minSalaryParam = searchParams.get("min_salary");
    const minSalary =
      minSalaryParam !== null
        ? parseInt(minSalaryParam, 10)
        : (hasConfiguredProfile ? (profile.preferences.minSalary || 0) : 0);
    const maxSalaryParam = searchParams.get("max_salary");
    const maxSalary =
      maxSalaryParam !== null ? parseInt(maxSalaryParam, 10) : undefined;
    const currency =
      searchParams.get("currency") || profile.preferences.currency || "USD";
    const includeNoSalary =
      searchParams.get("include_no_salary") === "true" ||
      searchParams.get("include_unmentioned_salary") === "true" ||
      searchParams.get("include_pay_not_mentioned") === "true" ||
      !hasConfiguredProfile;

    // Locations (all selected locations, no 4-cap) & Remote
    const rawLocations =
      searchParams.get("locations") || searchParams.get("location");
    const locations = rawLocations
      ? rawLocations
          .split(",")
          .map((l) => l.trim())
          .filter(Boolean)
      : [];
    const remoteEligible = searchParams.get("remote_eligible") === "true";

    // Skills & Organisations
    const skillsParam = searchParams.get("skills");
    const skills = skillsParam
      ? skillsParam
          .split(",")
          .map((s) => s.trim())
          .filter(Boolean)
      : [];
    const orgsParam =
      searchParams.get("organisations") ||
      searchParams.get("company") ||
      searchParams.get("companies");
    const organisations = orgsParam
      ? orgsParam
          .split(",")
          .map((c) => c.trim())
          .filter(Boolean)
      : [];

    const matchProfile =
      searchParams.get("match_profile") === "true" ||
      searchParams.get("match_resume") === "true";

    return {
      searchQuery: q,
      datePosted: date,
      workSetups: ws,
      jobTypes: jt,
      experienceLevels: el,
      minSalary: isNaN(minSalary) ? 0 : minSalary,
      maxSalary:
        maxSalary !== undefined && !isNaN(maxSalary) ? maxSalary : undefined,
      currency,
      selectedCurrency: currency,
      includeNoSalary,
      includePayNotMentioned: includeNoSalary,
      includeUnmentionedSalary: includeNoSalary,
      experienceRange: expRange,
      minExperience: minExp,
      maxExperience: maxExp,
      includeUnmentionedExp,
      isStudent,
      gradYears,
      graduationYears: gradYears,
      degrees,
      studentOptional,
      studentCriteriaOptional: studentOptional,
      strictStudentMatching,
      locations,
      remoteEligible,
      skills,
      organisations,
      companies: organisations,
      sortBy: sort,
      page,
      matchResume: matchProfile,
      resumeSkills: [],
    };
  });

  const [jobs, setJobs] = useState<JobPosting[]>([]);
  const [pagination, setPagination] = useState<PaginationDetails>({
    page: 1,
    limit: 10,
    totalMatching: 0,
    totalPages: 1,
    hasNextPage: false,
    hasPrevPage: false,
  });
  const [isLoading, setIsLoading] = useState<boolean>(true);
  const [isMobileFilterOpen, setIsMobileFilterOpen] = useState<boolean>(false);

  // Sync state to URL search parameters (Requirement 2)
  useEffect(() => {
    const params = new URLSearchParams();

    // Query search
    if (filters.searchQuery?.trim()) {
      params.set("search", filters.searchQuery.trim());
    }

    // Pagination (only if > 1)
    if (filters.page > 1) {
      params.set("page", String(filters.page));
    }

    // Sort (only if not default 'relevant')
    if (filters.sortBy && filters.sortBy !== "relevant") {
      params.set("sort_by", filters.sortBy);
    }

    // Date posted (only if not 'all')
    if (filters.datePosted && filters.datePosted !== "all") {
      params.set("date_posted", filters.datePosted);
    }

    // Work setups / arrangements
    if (filters.workSetups && filters.workSetups.length > 0) {
      params.set("work_setup", filters.workSetups.join(","));
    }

    // Job types / employment types
    if (filters.jobTypes && filters.jobTypes.length > 0) {
      params.set("job_type", filters.jobTypes.join(","));
    }

    // Experience levels
    if (filters.experienceLevels && filters.experienceLevels.length > 0) {
      params.set("experience_level", filters.experienceLevels.join(","));
    }

    // Experience range (only if different from [0, 15])
    const minExp = filters.minExperience ?? filters.experienceRange?.[0];
    const maxExp = filters.maxExperience ?? filters.experienceRange?.[1];
    if (minExp !== undefined && minExp > 0) {
      params.set("min_exp", String(minExp));
    }
    if (maxExp !== undefined && maxExp < 15) {
      params.set("max_exp", String(maxExp));
    }
    if (filters.includeUnmentionedExp) {
      params.set("include_unmentioned_exp", "true");
    }

    // Salary & Currency
    if (filters.minSalary && filters.minSalary > 0) {
      params.set("min_salary", String(filters.minSalary));
    }
    if (filters.maxSalary && filters.maxSalary > 0) {
      params.set("max_salary", String(filters.maxSalary));
    }
    const curr = filters.selectedCurrency || filters.currency;
    if (curr && curr !== "USD") {
      params.set("currency", curr);
    }
    if (
      filters.includeNoSalary ||
      filters.includeUnmentionedSalary ||
      filters.includePayNotMentioned
    ) {
      params.set("include_no_salary", "true");
    }

    // Student mode
    if (filters.isStudent) {
      params.set("is_student", "true");
    }
    const gradYears = filters.graduationYears || filters.gradYears;
    if (gradYears && gradYears.length > 0) {
      params.set("grad_years", gradYears.join(","));
    }
    if (filters.degrees && filters.degrees.length > 0) {
      params.set("degrees", (filters.degrees as string[]).join(","));
    }
    if (filters.studentOptional || filters.studentCriteriaOptional) {
      params.set("student_optional", "true");
    }
    if (
      filters.strictStudentMatching !== undefined &&
      !filters.strictStudentMatching
    ) {
      params.set("strict_student_matching", "false");
    }

    // Locations (all selected locations, no limit) & Remote
    if (filters.locations && filters.locations.length > 0) {
      params.set("locations", filters.locations.join(","));
    }
    if (filters.remoteEligible) {
      params.set("remote_eligible", "true");
    }

    // Skills
    if (filters.skills && filters.skills.length > 0) {
      params.set("skills", filters.skills.join(","));
    }

    // Organisations / Companies
    const orgs =
      filters.organisations && filters.organisations.length > 0
        ? filters.organisations
        : filters.companies && filters.companies.length > 0
          ? filters.companies
          : [];
    if (orgs.length > 0) {
      params.set("organisations", orgs.join(","));
      params.set("company", orgs.join(","));
    }

    // Profile match
    if (filters.matchResume) {
      params.set("match_profile", "true");
    }

    const newQuery = params.toString();
    const currentQuery = searchParams.toString();
    if (newQuery !== currentQuery) {
      router.replace(newQuery ? `${pathname}?${newQuery}` : pathname, {
        scroll: false,
      });
    }
  }, [filters, pathname, router, searchParams]);

  // Load companies and resume skills on mount
  useEffect(() => {
    let isMounted = true;
    fetchCompanies().then((comps) => {
      if (isMounted) setAvailableCompanies(comps);
    });
    fetchUserProfile("admin").then((u) => {
      if (isMounted && u.resumeSkills && u.resumeSkills.length > 0) {
        setResumeSkills(u.resumeSkills);
        setFilters((prev) => ({ ...prev, resumeSkills: u.resumeSkills }));
      }
    });
    return () => {
      isMounted = false;
    };
  }, []);

  // Query jobs from DB when filters change
  useEffect(() => {
    let isCancelled = false;
    async function loadFeed() {
      setIsLoading(true);
      try {
        const response = await fetchJobs(filters, profile.preferences, 10);
        if (!isCancelled) {
          setJobs(response.data);
          setPagination(response.pagination);
        }
      } catch (err) {
        console.error("Error loading jobs from DB:", err);
      } finally {
        if (!isCancelled) {
          setIsLoading(false);
        }
      }
    }

    loadFeed();
    return () => {
      isCancelled = true;
    };
  }, [filters, profile.preferences]);

  const handleUpdateFilters = (partial: Partial<JobFilters>) => {
    const resetPage = partial.page === undefined;
    setFilters((prev) => ({
      ...prev,
      ...partial,
      page: resetPage ? 1 : (partial.page ?? prev.page),
    }));
  };

  const handlePageChange = (newPage: number) => {
    if (newPage < 1 || newPage > pagination.totalPages) return;
    handleUpdateFilters({ page: newPage });
    window.scrollTo({ top: 0, behavior: "smooth" });
  };

  const handleResetFilters = () => {
    setFilters({
      searchQuery: "",
      datePosted: "all",
      workSetups: [],
      jobTypes: [],
      experienceLevels: [],
      minSalary: 0,
      maxSalary: undefined,
      currency: "USD",
      selectedCurrency: "USD",
      includeNoSalary: false,
      includePayNotMentioned: false,
      includeUnmentionedSalary: false,
      experienceRange: [0, 15],
      minExperience: 0,
      maxExperience: 15,
      includeUnmentionedExp: false,
      isStudent: false,
      gradYears: [],
      graduationYears: [],
      degrees: [],
      studentOptional: false,
      studentCriteriaOptional: false,
      strictStudentMatching: true,
      locations: [],
      remoteEligible: false,
      skills: [],
      organisations: [],
      companies: [],
      sortBy: "relevant",
      page: 1,
      matchResume: false,
      resumeSkills,
    });
    toast.info("Filters reset to default");
  };

  const removeCompanyFilter = (companyName: string) => {
    const updated = (filters.organisations || filters.companies || []).filter(
      (c) => c !== companyName,
    );
    handleUpdateFilters({ companies: updated, organisations: updated });
  };

  const removeLocationFilter = (locName: string) => {
    const updated = (filters.locations || []).filter((l) => l !== locName);
    handleUpdateFilters({ locations: updated });
  };

  const removeSkillFilter = (skillName: string) => {
    const updated = (filters.skills || []).filter((s) => s !== skillName);
    handleUpdateFilters({ skills: updated });
  };

  const activeOrgs = filters.organisations?.length
    ? filters.organisations
    : filters.companies || [];

  const hasActiveCustomFilters =
    Boolean(filters.matchResume) ||
    activeOrgs.length > 0 ||
    Boolean(filters.isStudent) ||
    (filters.locations && filters.locations.length > 0) ||
    (filters.skills && filters.skills.length > 0) ||
    Boolean(
      filters.experienceRange &&
        (filters.experienceRange[0] > 0 || filters.experienceRange[1] < 15),
    );

  return (
    <div className="max-w-7xl mx-auto px-4 sm:px-6 lg:px-8 py-8 w-full flex-1">
      {/* Top Banner / Feed Header */}
      <div className="flex flex-col md:flex-row md:items-center justify-between pb-6 mb-6 border-b border-border/70 gap-4">
        <div>
          <div className="flex flex-wrap items-center gap-3">
            <h1 className="text-3xl sm:text-4xl font-black tracking-tight text-foreground">
              Curated Job Feed
            </h1>
          </div>
        </div>

        {/* Search, View Mode & Sort Controls */}
        <div className="flex flex-wrap items-center gap-3 w-full md:w-auto">
          {/* View Mode Toggle (Gallery vs List) */}
          <div className="flex items-center bg-card border border-border rounded-2xl p-1 h-12 shrink-0 shadow-sm">
            <button
              type="button"
              onClick={() => setViewMode("gallery")}
              className={`h-10 px-3 rounded-xl text-xs sm:text-sm font-bold flex items-center gap-1.5 transition-all cursor-pointer ${
                viewMode === "gallery"
                  ? "bg-violet-600 text-white shadow-xs"
                  : "text-muted-foreground hover:text-foreground hover:bg-secondary/60"
              }`}
              title="Gallery Mode (3 cards per row)"
              aria-label="Gallery Mode (3 cards per row)"
            >
              <LayoutGrid className="w-4 h-4" />
              <span className="hidden sm:inline">Gallery</span>
            </button>
            <button
              type="button"
              onClick={() => setViewMode("list")}
              className={`h-10 px-3 rounded-xl text-xs sm:text-sm font-bold flex items-center gap-1.5 transition-all cursor-pointer ${
                viewMode === "list"
                  ? "bg-violet-600 text-white shadow-xs"
                  : "text-muted-foreground hover:text-foreground hover:bg-secondary/60"
              }`}
              title="List View"
              aria-label="List View"
            >
              <List className="w-4 h-4" />
              <span className="hidden sm:inline">List</span>
            </button>
          </div>

          {/* Search Input */}
          <div className="relative flex-1 md:w-80">
            <Search className="w-4 h-4 absolute left-4 top-1/2 -translate-y-1/2 text-muted-foreground" />
            <input
              type="text"
              placeholder="Search title, tech stack, company..."
              value={filters.searchQuery}
              onChange={(e) =>
                handleUpdateFilters({ searchQuery: e.target.value })
              }
              className="w-full h-12 pl-11 pr-10 text-sm sm:text-base rounded-2xl bg-card border border-border focus:outline-none focus:ring-2 focus:ring-violet-500 text-foreground shadow-sm font-medium"
            />
            {filters.searchQuery && (
              <button
                type="button"
                onClick={() => handleUpdateFilters({ searchQuery: "" })}
                className="absolute right-3.5 top-1/2 -translate-y-1/2 text-muted-foreground hover:text-foreground"
              >
                <X className="w-4 h-4" />
              </button>
            )}
          </div>

          {/* Sort Dropdown */}
          <div className="flex items-center gap-2 bg-card border border-border rounded-2xl px-3.5 h-12 shrink-0 shadow-sm">
            <ArrowUpDown className="w-4 h-4 text-muted-foreground" />
            <select
              value={filters.sortBy}
              aria-label="Sort job feed"
              onChange={(e) =>
                handleUpdateFilters({
                  sortBy: e.target.value as JobFilters["sortBy"],
                })
              }
              className="bg-transparent text-sm sm:text-base font-bold text-foreground focus:outline-none cursor-pointer pr-1"
            >
              <option value="relevant">Most Relevant</option>
              <option value="newest">Newest First</option>
              <option value="salary">Highest Salary</option>
            </select>
          </div>

          {/* Mobile Filter Toggle Button */}
          <Button
            variant="outline"
            size="sm"
            onClick={() => setIsMobileFilterOpen(true)}
            className="md:hidden text-sm font-bold h-12 px-4 gap-2 border-border rounded-2xl cursor-pointer"
          >
            <SlidersHorizontal className="w-4 h-4" />
            <span>Filters</span>
          </Button>
        </div>
      </div>

      {/* Active Filter Chips Row */}
      {hasActiveCustomFilters && (
        <div className="flex flex-wrap items-center gap-2 mb-6 p-3 rounded-2xl bg-secondary/40 border border-border/60">
          <span className="text-xs font-bold text-muted-foreground uppercase tracking-wider mr-1">
            Active Filters:
          </span>

          {/* Match with Profile Chip (Requirement 3) */}
          {filters.matchResume && (
            <span className="inline-flex items-center gap-1.5 px-3 py-1 rounded-xl bg-violet-600 text-white text-xs sm:text-sm font-bold shadow-xs">
              <Sparkles className="w-3.5 h-3.5 fill-white text-white" />
              <span>Profile Matched</span>
              <button
                type="button"
                onClick={() => handleUpdateFilters({ matchResume: false })}
                className="hover:opacity-80 ml-1 cursor-pointer"
              >
                <X className="w-3.5 h-3.5" />
              </button>
            </span>
          )}

          {/* Student Mode Chip */}
          {filters.isStudent && (
            <span className="inline-flex items-center gap-1.5 px-3 py-1 rounded-xl bg-indigo-500/15 text-indigo-700 dark:text-indigo-300 border border-indigo-500/30 text-xs sm:text-sm font-bold shadow-xs">
              <GraduationCap className="w-3.5 h-3.5 text-indigo-500" />
              <span>Student / Intern Mode</span>
              <button
                type="button"
                onClick={() => handleUpdateFilters({ isStudent: false })}
                className="hover:opacity-80 ml-1 cursor-pointer"
              >
                <X className="w-3.5 h-3.5" />
              </button>
            </span>
          )}

          {/* Experience Range Chip */}
          {filters.experienceRange &&
            (filters.experienceRange[0] > 0 ||
              filters.experienceRange[1] < 15) && (
              <span className="inline-flex items-center gap-1.5 px-3 py-1 rounded-xl bg-violet-500/15 text-violet-700 dark:text-violet-300 border border-violet-500/30 text-xs sm:text-sm font-bold shadow-xs">
                <Layers className="w-3.5 h-3.5 text-violet-500" />
                <span>
                  {filters.experienceRange[0]} - {filters.experienceRange[1]} yrs exp
                </span>
                <button
                  type="button"
                  onClick={() =>
                    handleUpdateFilters({
                      experienceRange: [0, 15],
                      minExperience: 0,
                      maxExperience: 15,
                    })
                  }
                  className="hover:text-violet-950 dark:hover:text-white transition-colors ml-1 cursor-pointer"
                >
                  <X className="w-3.5 h-3.5" />
                </button>
              </span>
            )}

          {/* Company / Organisation Chips */}
          {activeOrgs.map((company) => (
            <span
              key={company}
              className="inline-flex items-center gap-1.5 px-3 py-1 rounded-xl bg-violet-500/15 text-violet-700 dark:text-violet-300 border border-violet-500/30 text-xs sm:text-sm font-bold shadow-xs"
            >
              <Building2 className="w-3.5 h-3.5 text-violet-500" />
              <span>{company}</span>
              <button
                type="button"
                onClick={() => removeCompanyFilter(company)}
                className="hover:text-violet-950 dark:hover:text-white transition-colors ml-1 cursor-pointer"
              >
                <X className="w-3.5 h-3.5" />
              </button>
            </span>
          ))}

          {/* Location Chips */}
          {filters.locations?.map((loc) => (
            <span
              key={loc}
              className="inline-flex items-center gap-1.5 px-3 py-1 rounded-xl bg-emerald-500/15 text-emerald-700 dark:text-emerald-300 border border-emerald-500/30 text-xs sm:text-sm font-bold shadow-xs"
            >
              <MapPin className="w-3.5 h-3.5 text-emerald-500" />
              <span>{loc}</span>
              <button
                type="button"
                onClick={() => removeLocationFilter(loc)}
                className="hover:text-emerald-950 dark:hover:text-white transition-colors ml-1 cursor-pointer"
              >
                <X className="w-3.5 h-3.5" />
              </button>
            </span>
          ))}

          {/* Skill Chips */}
          {filters.skills?.map((skill) => (
            <span
              key={skill}
              className="inline-flex items-center gap-1.5 px-3 py-1 rounded-xl bg-amber-500/15 text-amber-700 dark:text-amber-300 border border-amber-500/30 text-xs sm:text-sm font-bold shadow-xs"
            >
              <span>{skill}</span>
              <button
                type="button"
                onClick={() => removeSkillFilter(skill)}
                className="hover:text-amber-950 dark:hover:text-white transition-colors ml-1 cursor-pointer"
              >
                <X className="w-3.5 h-3.5" />
              </button>
            </span>
          ))}
        </div>
      )}

      {/* Main Two-Column Layout */}
      <div className="grid grid-cols-1 md:grid-cols-12 gap-8 items-start">
        {/* Left Column (Sticky Filter Sidebar - Desktop Only) */}
        <div className="hidden md:block md:col-span-3 md:sticky md:top-20 z-10">
          <div className="p-6 rounded-3xl bg-card border border-border shadow-sm">
            <FilterSidebar
              filters={filters}
              onChange={handleUpdateFilters}
              onReset={handleResetFilters}
              duplicatesMergedCount={0}
              availableCompanies={availableCompanies}
            />
          </div>
        </div>

        {/* Mobile Filter Sheet Drawer */}
        <Sheet open={isMobileFilterOpen} onOpenChange={setIsMobileFilterOpen}>
          <SheetContent
            side="right"
            showCloseButton={true}
            className="w-[90vw] sm:max-w-md p-0 flex flex-col h-full bg-background border-l border-border"
          >
            <SheetHeader className="p-5 border-b border-border/70">
              <SheetTitle className="text-lg font-black tracking-tight text-foreground flex items-center gap-2">
                <SlidersHorizontal className="w-5 h-5 text-violet-500" />
                <span>Filters</span>
              </SheetTitle>
              <SheetDescription className="text-xs text-muted-foreground">
                Narrow down engineering roles matching your criteria
              </SheetDescription>
            </SheetHeader>

            <div className="flex-1 overflow-y-auto px-5 py-4">
              <FilterSidebar
                filters={filters}
                onChange={handleUpdateFilters}
                onReset={handleResetFilters}
                duplicatesMergedCount={0}
                availableCompanies={availableCompanies}
              />
            </div>

            <SheetFooter className="p-4 border-t border-border/70 bg-secondary/30 flex flex-row items-center gap-3">
              <Button
                variant="outline"
                type="button"
                onClick={handleResetFilters}
                className="flex-1 rounded-xl font-bold text-xs sm:text-sm h-11 border-border"
              >
                Reset
              </Button>
              <Button
                variant="default"
                type="button"
                onClick={() => setIsMobileFilterOpen(false)}
                className="flex-1 bg-violet-600 hover:bg-violet-500 text-white rounded-xl font-bold text-xs sm:text-sm h-11 shadow-sm"
              >
                Show Results{" "}
                {pagination.totalMatching > 0
                  ? `(${pagination.totalMatching})`
                  : ""}
              </Button>
            </SheetFooter>
          </SheetContent>
        </Sheet>

        {/* Right Column: Feed of Job Cards & Compact Pagination */}
        <div className="md:col-span-9 space-y-5">
          {/* Feed Stats Bar */}
          <div className="flex items-center justify-between text-sm sm:text-base text-muted-foreground px-1">
            <div className="flex items-center gap-2 font-bold">
              <span className="text-foreground text-base sm:text-lg font-black">
                {isLoading
                  ? "Scanning database..."
                  : `${pagination.totalMatching} Verified Roles Available!`}
              </span>
              {pagination.totalPages > 1 && (
                <span className="text-xs sm:text-sm text-muted-foreground font-semibold">
                  (Page {pagination.page} of {pagination.totalPages})
                </span>
              )}
            </div>
          </div>

          {/* Feed Content */}
          {isLoading ? (
            <LoadingFeedSkeleton />
          ) : jobs.length === 0 ? (
            <ZeroResultsEmptyState
              filters={filters}
              onReset={handleResetFilters}
              onRelaxSalary={() => handleUpdateFilters({ minSalary: 0 })}
              onClearSearch={() => handleUpdateFilters({ searchQuery: "" })}
            />
          ) : (
            <AnimatePresence mode="popLayout">
              <div
                className={
                  viewMode === "gallery"
                    ? "grid grid-cols-1 md:grid-cols-2 lg:grid-cols-3 gap-5"
                    : "space-y-4"
                }
              >
                {jobs.map((job) => (
                  <JobCard key={job.id} job={job} viewMode={viewMode} />
                ))}
              </div>
            </AnimatePresence>
          )}

          {/* Compact Windowed Pagination Controls (Requirement 1) */}
          {!isLoading && pagination.totalPages > 1 && (
            <div className="flex flex-wrap items-center justify-between gap-3 pt-6 border-t border-border/60">
              <Button
                variant="outline"
                size="sm"
                onClick={() => handlePageChange(pagination.page - 1)}
                disabled={!pagination.hasPrevPage}
                className="gap-1.5 rounded-2xl border-border font-bold text-xs sm:text-sm h-11 px-4 sm:px-5"
              >
                <ChevronLeft className="w-4 h-4" />
                <span>Previous</span>
              </Button>

              {/* Windowed Page Pill Indicators with Ellipsis */}
              <div className="flex items-center gap-1.5 sm:gap-2">
                {getPaginationPages(pagination.page, pagination.totalPages).map(
                  (item, idx) => {
                    if (item === "...") {
                      return (
                        <span
                          key={`ellipsis-${idx}`}
                          className="w-7 sm:w-8 text-center text-muted-foreground font-black text-sm select-none"
                        >
                          ...
                        </span>
                      );
                    }
                    const isCurrent = item === pagination.page;
                    return (
                      <button
                        key={item}
                        type="button"
                        onClick={() => handlePageChange(item)}
                        className={`w-9 sm:w-10 h-9 sm:h-10 rounded-2xl text-xs sm:text-sm font-black transition-all cursor-pointer ${
                          isCurrent
                            ? "bg-violet-600 text-white shadow-md shadow-violet-500/20"
                            : "bg-card text-muted-foreground hover:text-foreground border border-border/80 hover:bg-secondary/60"
                        }`}
                      >
                        {item}
                      </button>
                    );
                  },
                )}
              </div>

              <Button
                variant="outline"
                size="sm"
                onClick={() => handlePageChange(pagination.page + 1)}
                disabled={!pagination.hasNextPage}
                className="gap-1.5 rounded-2xl border-border font-bold text-xs sm:text-sm h-11 px-4 sm:px-5"
              >
                <span>Next</span>
                <ChevronRight className="w-4 h-4" />
              </Button>
            </div>
          )}
        </div>
      </div>
    </div>
  );
}

export default function DashboardPage() {
  return (
    <Suspense fallback={<LoadingFeedSkeleton />}>
      <DashboardContent />
    </Suspense>
  );
}
