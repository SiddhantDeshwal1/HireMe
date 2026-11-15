'use client';

import React, { useState } from 'react';
import { motion, AnimatePresence } from 'framer-motion';
import { GraduationCap, Check } from 'lucide-react';
import { Checkbox } from '@/components/ui/checkbox';
import { cn } from 'cn';

export const GRADUATION_BATCH_OPTIONS = [
  'Class of 2024',
  'Class of 2025',
  'Class of 2026',
  'Class of 2027',
  'Class of 2028+',
] as const;

export const DEGREE_QUALIFICATION_OPTIONS = [
  'Pursuing degree',
  'Associate',
  'Bachelors',
  'Masters',
  'Ph.D.',
] as const;

export type GraduationBatch = (typeof GRADUATION_BATCH_OPTIONS)[number];
export type DegreeQualification = (typeof DEGREE_QUALIFICATION_OPTIONS)[number];

export interface StudentFilterValues {
  enabled: boolean;
  isOptional: boolean;
  graduationBatches: string[];
  degrees: string[];
}

export interface StudentFilterSectionProps {
  values?: StudentFilterValues;
  onChange?: (values: StudentFilterValues) => void;
  enabled?: boolean;
  isOptional?: boolean;
  graduationBatches?: string[];
  degrees?: string[];
  onToggleEnabled?: (enabled: boolean) => void;
  onToggleOptional?: (isOptional: boolean) => void;
  onToggleBatch?: (batch: string) => void;
  onToggleDegree?: (degree: string) => void;
  onClear?: () => void;
  className?: string;
}

export function StudentFilterSection({
  values,
  onChange,
  enabled,
  isOptional,
  graduationBatches,
  degrees,
  onToggleEnabled,
  onToggleOptional,
  onToggleBatch,
  onToggleDegree,
  onClear,
  className,
}: StudentFilterSectionProps) {
  // Internal state for uncontrolled usage
  const [internalValues, setInternalValues] = useState<StudentFilterValues>({
    enabled: false,
    isOptional: false,
    graduationBatches: [],
    degrees: [],
  });

  const effectiveEnabled =
    values?.enabled ?? (enabled !== undefined ? enabled : internalValues.enabled);
  const effectiveOptional =
    values?.isOptional ?? (isOptional !== undefined ? isOptional : internalValues.isOptional);
  const effectiveBatches =
    values?.graduationBatches ??
    (graduationBatches !== undefined ? graduationBatches : internalValues.graduationBatches);
  const effectiveDegrees =
    values?.degrees ?? (degrees !== undefined ? degrees : internalValues.degrees);

  const handleToggleEnabled = (next: boolean) => {
    if (!values && enabled === undefined) {
      setInternalValues((prev) => ({ ...prev, enabled: next }));
    }
    onToggleEnabled?.(next);
    onChange?.({
      enabled: next,
      isOptional: effectiveOptional,
      graduationBatches: effectiveBatches,
      degrees: effectiveDegrees,
    });
  };

  const handleToggleOptional = (next: boolean) => {
    if (!values && isOptional === undefined) {
      setInternalValues((prev) => ({ ...prev, isOptional: next }));
    }
    onToggleOptional?.(next);
    onChange?.({
      enabled: effectiveEnabled,
      isOptional: next,
      graduationBatches: effectiveBatches,
      degrees: effectiveDegrees,
    });
  };

  const handleToggleBatch = (batch: string) => {
    const exists = effectiveBatches.includes(batch);
    const updated = exists
      ? effectiveBatches.filter((b) => b !== batch)
      : [...effectiveBatches, batch];

    if (!values && graduationBatches === undefined) {
      setInternalValues((prev) => ({ ...prev, graduationBatches: updated }));
    }
    onToggleBatch?.(batch);
    onChange?.({
      enabled: effectiveEnabled,
      isOptional: effectiveOptional,
      graduationBatches: updated,
      degrees: effectiveDegrees,
    });
  };

  const handleToggleDegree = (degree: string) => {
    const exists = effectiveDegrees.includes(degree);
    const updated = exists
      ? effectiveDegrees.filter((d) => d !== degree)
      : [...effectiveDegrees, degree];

    if (!values && degrees === undefined) {
      setInternalValues((prev) => ({ ...prev, degrees: updated }));
    }
    onToggleDegree?.(degree);
    onChange?.({
      enabled: effectiveEnabled,
      isOptional: effectiveOptional,
      graduationBatches: effectiveBatches,
      degrees: updated,
    });
  };

  const handleClearBatches = () => {
    if (!values && graduationBatches === undefined) {
      setInternalValues((prev) => ({ ...prev, graduationBatches: [] }));
    }
    onChange?.({
      enabled: effectiveEnabled,
      isOptional: effectiveOptional,
      graduationBatches: [],
      degrees: effectiveDegrees,
    });
  };

  const handleClearDegrees = () => {
    if (!values && degrees === undefined) {
      setInternalValues((prev) => ({ ...prev, degrees: [] }));
    }
    onChange?.({
      enabled: effectiveEnabled,
      isOptional: effectiveOptional,
      graduationBatches: effectiveBatches,
      degrees: [],
    });
  };

  const totalSelectedCount = effectiveBatches.length + effectiveDegrees.length;

  return (
    <div
      className={cn(
        'p-3.5 rounded-2xl border transition-all duration-200 space-y-3',
        effectiveEnabled
          ? 'bg-gradient-to-br from-violet-600/15 via-indigo-600/10 to-violet-600/10 border-violet-500/35 shadow-xs'
          : 'bg-secondary/30 border-border/60 hover:border-border',
        className
      )}
    >
      {/* Header with Icon, Title, Active Badge, and Toggle Switch */}
      <div className="flex items-center justify-between gap-2">
        <div className="flex items-center gap-2 min-w-0">
          <div className="w-8 h-8 rounded-xl bg-violet-500/10 dark:bg-violet-500/20 flex items-center justify-center shrink-0 border border-violet-500/20">
            <GraduationCap className="w-4 h-4 text-violet-600 dark:text-violet-400" />
          </div>
          <div className="min-w-0">
            <span className="text-sm font-extrabold text-foreground block truncate">
              Students & Early Career
            </span>
          </div>
        </div>

        <div className="flex items-center gap-2 shrink-0">
          {effectiveEnabled && totalSelectedCount > 0 && (
            <span className="inline-flex items-center px-2 py-0.5 rounded-full text-xs font-semibold bg-violet-500/15 text-violet-700 dark:text-violet-300 border border-violet-500/30">
              {totalSelectedCount} active
            </span>
          )}

          {/* Accessible Switch */}
          <button
            type="button"
            role="switch"
            aria-checked={effectiveEnabled}
            onClick={() => handleToggleEnabled(!effectiveEnabled)}
            className={cn(
              'relative inline-flex h-5 w-10 shrink-0 cursor-pointer rounded-full border-2 border-transparent transition-colors duration-200 ease-in-out focus-visible:outline-hidden focus-visible:ring-2 focus-visible:ring-violet-500 focus-visible:ring-offset-2',
              effectiveEnabled ? 'bg-violet-600' : 'bg-muted dark:bg-muted/70'
            )}
            aria-label="Toggle Students & Early Career filters"
          >
            <span
              aria-hidden="true"
              className={cn(
                'pointer-events-none inline-block size-4 transform rounded-full bg-white shadow-md ring-0 transition duration-200 ease-in-out',
                effectiveEnabled ? 'translate-x-5' : 'translate-x-0'
              )}
            />
          </button>
        </div>
      </div>

      {/* Subtitle / Helper when collapsed */}
      {!effectiveEnabled && (
        <p className="text-xs font-medium text-muted-foreground leading-relaxed">
          Filter by graduation year or degree qualifications for internships & new grad roles.
        </p>
      )}

      {/* Smoothly expanding content */}
      <AnimatePresence initial={false}>
        {effectiveEnabled && (
          <motion.div
            initial={{ height: 0, opacity: 0 }}
            animate={{ height: 'auto', opacity: 1 }}
            exit={{ height: 0, opacity: 0 }}
            transition={{ duration: 0.25, ease: 'easeInOut' }}
            className="overflow-hidden"
          >
            <div className="pt-2 space-y-4">
              {/* Optional Criteria Checkbox */}
              <div className="flex items-start gap-2.5 p-2.5 rounded-xl bg-background/60 dark:bg-card/60 border border-border/50">
                <Checkbox
                  id="student-criteria-optional"
                  checked={effectiveOptional}
                  onCheckedChange={(checked) => handleToggleOptional(Boolean(checked))}
                  className="mt-0.5"
                />
                <div className="space-y-0.5">
                  <label
                    htmlFor="student-criteria-optional"
                    className="text-xs font-bold text-foreground cursor-pointer select-none"
                  >
                    Make student criteria optional
                  </label>
                  <p className="text-[11px] text-muted-foreground leading-normal">
                    OR matching vs strict AND matching. When enabled, roles matching either student
                    criteria OR your other filters will be shown.
                  </p>
                </div>
              </div>

              {/* Graduation Batch Multi-select Chips */}
              <div className="space-y-2">
                <div className="flex items-center justify-between">
                  <span className="text-xs font-bold text-foreground">
                    Graduation Batch
                  </span>
                  {effectiveBatches.length > 0 && (
                    <button
                      type="button"
                      onClick={handleClearBatches}
                      className="text-[11px] text-violet-600 dark:text-violet-400 font-medium hover:underline cursor-pointer"
                    >
                      Clear ({effectiveBatches.length})
                    </button>
                  )}
                </div>
                <div className="flex flex-wrap gap-1.5">
                  {GRADUATION_BATCH_OPTIONS.map((batch) => {
                    const isSelected = effectiveBatches.includes(batch);
                    return (
                      <button
                        key={batch}
                        type="button"
                        onClick={() => handleToggleBatch(batch)}
                        className={cn(
                          'inline-flex items-center gap-1.5 px-2.5 py-1 rounded-xl text-xs font-medium cursor-pointer transition-all border select-none',
                          isSelected
                            ? 'bg-violet-600 text-white border-violet-600 shadow-xs font-semibold'
                            : 'bg-secondary/50 hover:bg-secondary text-muted-foreground hover:text-foreground border-border/60'
                        )}
                      >
                        {isSelected && <Check className="w-3.5 h-3.5 stroke-[2.5]" />}
                        <span>{batch}</span>
                      </button>
                    );
                  })}
                </div>
              </div>

              {/* Degree Qualification Multi-select Pills */}
              <div className="space-y-2">
                <div className="flex items-center justify-between">
                  <span className="text-xs font-bold text-foreground">
                    Degree Qualification
                  </span>
                  {effectiveDegrees.length > 0 && (
                    <button
                      type="button"
                      onClick={handleClearDegrees}
                      className="text-[11px] text-violet-600 dark:text-violet-400 font-medium hover:underline cursor-pointer"
                    >
                      Clear ({effectiveDegrees.length})
                    </button>
                  )}
                </div>
                <div className="flex flex-wrap gap-1.5">
                  {DEGREE_QUALIFICATION_OPTIONS.map((deg) => {
                    const isSelected = effectiveDegrees.includes(deg);
                    return (
                      <button
                        key={deg}
                        type="button"
                        onClick={() => handleToggleDegree(deg)}
                        className={cn(
                          'inline-flex items-center gap-1.5 px-3 py-1 rounded-full text-xs font-medium cursor-pointer transition-all border select-none',
                          isSelected
                            ? 'bg-violet-600 text-white border-violet-600 shadow-xs font-semibold'
                            : 'bg-secondary/50 hover:bg-secondary text-muted-foreground hover:text-foreground border-border/60'
                        )}
                      >
                        {isSelected && <Check className="w-3.5 h-3.5 stroke-[2.5]" />}
                        <span>{deg}</span>
                      </button>
                    );
                  })}
                </div>
              </div>

              {/* Overall Clear button if any criteria active */}
              {totalSelectedCount > 0 && onClear && (
                <div className="pt-1 flex justify-end">
                  <button
                    type="button"
                    onClick={onClear}
                    className="text-xs text-muted-foreground hover:text-foreground font-medium underline"
                  >
                    Reset student filters
                  </button>
                </div>
              )}
            </div>
          </motion.div>
        )}
      </AnimatePresence>
    </div>
  );
}
