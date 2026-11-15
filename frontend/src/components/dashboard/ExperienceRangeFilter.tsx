'use client';

import React, { useState, useMemo } from 'react';
import { Briefcase } from 'lucide-react';
import { Slider } from '@/components/ui/slider';
import { FilterSection } from '@/components/dashboard/FilterSection';
import { cn } from 'cn';

export interface ExperiencePreset {
  label: string;
  min: number;
  max: number;
}

export const EXPERIENCE_PRESETS: ExperiencePreset[] = [
  { label: 'Any', min: 0, max: 15 },
  { label: '0-2 yrs', min: 0, max: 2 },
  { label: '3-5 yrs', min: 3, max: 5 },
  { label: '5-7 yrs', min: 5, max: 7 },
  { label: '8+ yrs', min: 8, max: 15 },
];

export interface ExperienceRangeFilterProps {
  minExp?: number;
  maxExp?: number;
  value?: [number, number];
  defaultValue?: [number, number];
  onChange?: (range: [number, number]) => void;
  min?: number;
  max?: number;
  step?: number;
  showPresets?: boolean;
  showInputs?: boolean;
  showHeader?: boolean;
  collapsible?: boolean;
  title?: string;
  icon?: React.ComponentType<{ className?: string }> | React.ReactNode;
  className?: string;
}

export function formatExperienceBadge(min: number, max: number, maxLimit = 15): string {
  if (min <= 0 && max >= maxLimit) {
    return 'Any Experience';
  }
  if (min <= 0 && max < maxLimit) {
    return `0 - ${max} yrs exp`;
  }
  if (min > 0 && max >= maxLimit) {
    return `${min}+ yrs exp`;
  }
  if (min === max) {
    return `${min} yrs exp`;
  }
  return `${min} - ${max} yrs exp`;
}

export function ExperienceRangeFilter({
  minExp,
  maxExp,
  value,
  defaultValue = [0, 15],
  onChange,
  min: minLimit = 0,
  max: maxLimit = 15,
  step = 1,
  showPresets = true,
  showInputs = true,
  showHeader = true,
  collapsible = true,
  title = 'Experience Level',
  icon = Briefcase,
  className,
}: ExperienceRangeFilterProps) {
  // Determine controlled vs uncontrolled state
  const isControlledRange = value !== undefined;
  const isControlledSplit = minExp !== undefined && maxExp !== undefined;
  const isControlled = isControlledRange || isControlledSplit;

  const [internalRange, setInternalRange] = useState<[number, number]>(defaultValue);

  const currentMin = useMemo(() => {
    if (isControlledRange && value) return value[0];
    if (minExp !== undefined) return minExp;
    return internalRange[0];
  }, [isControlledRange, value, minExp, internalRange]);

  const currentMax = useMemo(() => {
    if (isControlledRange && value) return value[1];
    if (maxExp !== undefined) return maxExp;
    return internalRange[1];
  }, [isControlledRange, value, maxExp, internalRange]);

  // Local input string state for smooth typing experience
  const [prevMin, setPrevMin] = useState(currentMin);
  const [prevMax, setPrevMax] = useState(currentMax);
  const [minStr, setMinStr] = useState<string>(String(currentMin));
  const [maxStr, setMaxStr] = useState<string>(String(currentMax));

  if (currentMin !== prevMin) {
    setPrevMin(currentMin);
    setMinStr(String(currentMin));
  }

  if (currentMax !== prevMax) {
    setPrevMax(currentMax);
    setMaxStr(String(currentMax));
  }

  const updateRange = (newMin: number, newMax: number) => {
    const clampedMin = Math.max(minLimit, Math.min(newMin, maxLimit));
    const clampedMax = Math.max(minLimit, Math.min(newMax, maxLimit));
    const finalMin = Math.min(clampedMin, clampedMax);
    const finalMax = Math.max(clampedMin, clampedMax);

    if (!isControlled) {
      setInternalRange([finalMin, finalMax]);
    }
    onChange?.([finalMin, finalMax]);
  };

  const handleSliderChange = (val: number | readonly number[]) => {
    if (Array.isArray(val) && val.length >= 2) {
      updateRange(val[0], val[1]);
    }
  };

  const handleMinChange = (raw: string) => {
    setMinStr(raw);
    const parsed = parseInt(raw, 10);
    if (!isNaN(parsed)) {
      const clamped = Math.max(minLimit, Math.min(parsed, currentMax));
      if (clamped !== currentMin) {
        updateRange(clamped, currentMax);
      }
    }
  };

  const handleMinBlur = () => {
    const parsed = parseInt(minStr, 10);
    const clamped = isNaN(parsed)
      ? minLimit
      : Math.max(minLimit, Math.min(parsed, currentMax));
    setMinStr(String(clamped));
    if (clamped !== currentMin) {
      updateRange(clamped, currentMax);
    }
  };

  const handleMaxChange = (raw: string) => {
    setMaxStr(raw);
    const parsed = parseInt(raw, 10);
    if (!isNaN(parsed)) {
      const clamped = Math.max(currentMin, Math.min(parsed, maxLimit));
      if (clamped !== currentMax) {
        updateRange(currentMin, clamped);
      }
    }
  };

  const handleMaxBlur = () => {
    const parsed = parseInt(maxStr, 10);
    const clamped = isNaN(parsed)
      ? maxLimit
      : Math.max(currentMin, Math.min(parsed, maxLimit));
    setMaxStr(String(clamped));
    if (clamped !== currentMax) {
      updateRange(currentMin, clamped);
    }
  };

  const badgeText = formatExperienceBadge(currentMin, currentMax, maxLimit);
  const isAny = currentMin <= minLimit && currentMax >= maxLimit;

  const content = (
    <div className="space-y-4 pt-1">
      {/* Dual Thumb Range Slider */}
      <div className="px-1 pt-1.5 pb-0.5 space-y-2">
        <Slider
          value={[currentMin, currentMax]}
          min={minLimit}
          max={maxLimit}
          step={step}
          onValueChange={handleSliderChange}
          thumbLabels={['Minimum experience years', 'Maximum experience years']}
          className="w-full"
        />

        {/* Ticks scale */}
        <div className="flex justify-between text-[11px] font-semibold text-muted-foreground select-none">
          <span>0 yrs</span>
          <span>5 yrs</span>
          <span>10 yrs</span>
          <span>15+ yrs</span>
        </div>
      </div>

      {/* Numeric Min and Max Input Boxes */}
      {showInputs && (
        <div className="flex items-center justify-between gap-3">
          <div className="flex items-center gap-1.5 bg-secondary/50 border border-border/70 rounded-xl px-2.5 py-1 text-xs">
            <span className="text-muted-foreground font-medium">Min:</span>
            <input
              type="number"
              min={minLimit}
              max={currentMax}
              value={minStr}
              onChange={(e) => handleMinChange(e.target.value)}
              onBlur={handleMinBlur}
              onKeyDown={(e) => e.key === 'Enter' && handleMinBlur()}
              className="w-8 bg-transparent text-center font-bold text-foreground focus:outline-hidden [appearance:textfield] [&::-webkit-outer-spin-button]:appearance-none [&::-webkit-inner-spin-button]:appearance-none"
              aria-label="Minimum years of experience"
            />
            <span className="text-muted-foreground font-medium">yrs</span>
          </div>

          <span className="text-muted-foreground text-xs font-bold">to</span>

          <div className="flex items-center gap-1.5 bg-secondary/50 border border-border/70 rounded-xl px-2.5 py-1 text-xs">
            <span className="text-muted-foreground font-medium">Max:</span>
            <input
              type="number"
              min={currentMin}
              max={maxLimit}
              value={maxStr}
              onChange={(e) => handleMaxChange(e.target.value)}
              onBlur={handleMaxBlur}
              onKeyDown={(e) => e.key === 'Enter' && handleMaxBlur()}
              className="w-8 bg-transparent text-center font-bold text-foreground focus:outline-hidden [appearance:textfield] [&::-webkit-outer-spin-button]:appearance-none [&::-webkit-inner-spin-button]:appearance-none"
              aria-label="Maximum years of experience"
            />
            <span className="text-muted-foreground font-medium">
              {currentMax >= maxLimit ? '+ yrs' : 'yrs'}
            </span>
          </div>
        </div>
      )}

      {/* Quick Preset Buttons */}
      {showPresets && (
        <div className="space-y-1.5">
          <span className="text-[11px] font-semibold text-muted-foreground uppercase tracking-wider block">
            Presets
          </span>
          <div className="flex flex-wrap gap-1.5">
            {EXPERIENCE_PRESETS.map((preset) => {
              const isActive = currentMin === preset.min && currentMax === preset.max;
              return (
                <button
                  key={preset.label}
                  type="button"
                  onClick={() => updateRange(preset.min, preset.max)}
                  className={cn(
                    'px-2.5 py-1 rounded-lg text-xs font-semibold cursor-pointer transition-all border select-none',
                    isActive
                      ? 'bg-primary text-primary-foreground border-primary shadow-xs'
                      : 'bg-secondary/50 hover:bg-secondary text-muted-foreground hover:text-foreground border-border/60'
                  )}
                >
                  {preset.label}
                </button>
              );
            })}
          </div>
        </div>
      )}
    </div>
  );

  if (!showHeader) {
    return <div className={cn('w-full', className)}>{content}</div>;
  }

  if (collapsible) {
    return (
      <FilterSection
        title={title}
        icon={icon}
        activeBadge={badgeText}
        onClear={isAny ? undefined : () => updateRange(minLimit, maxLimit)}
        clearText="Reset"
        className={className}
      >
        {content}
      </FilterSection>
    );
  }

  return (
    <div className={cn('w-full space-y-3', className)}>
      <div className="flex items-center justify-between">
        <label className="text-sm sm:text-base font-bold text-foreground flex items-center gap-2">
          {React.isValidElement(icon)
            ? icon
            : React.createElement(icon as React.ComponentType<{ className?: string }>, {
                className: 'w-4 h-4 text-violet-500',
              })}
          <span>{title}</span>
        </label>
        <span className="inline-flex items-center px-2 py-0.5 rounded-full text-xs font-semibold bg-primary/10 text-primary border border-primary/20">
          {badgeText}
        </span>
      </div>
      {content}
    </div>
  );
}
