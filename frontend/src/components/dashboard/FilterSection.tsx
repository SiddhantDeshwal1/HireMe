'use client';

import React, { useState, useId } from 'react';
import { motion, AnimatePresence } from 'framer-motion';
import { ChevronDown } from 'lucide-react';
import { cn } from 'cn';

export interface FilterSectionProps {
  id?: string;
  title: React.ReactNode;
  icon?: React.ComponentType<{ className?: string }> | React.ReactNode;
  activeBadge?: React.ReactNode;
  defaultOpen?: boolean;
  isOpen?: boolean;
  onOpenChange?: (open: boolean) => void;
  onClear?: () => void;
  clearText?: string;
  children: React.ReactNode;
  className?: string;
  headerClassName?: string;
  contentClassName?: string;
}

export function FilterSection({
  id,
  title,
  icon,
  activeBadge,
  defaultOpen = true,
  isOpen: controlledOpen,
  onOpenChange,
  onClear,
  clearText = 'Clear',
  children,
  className,
  headerClassName,
  contentClassName,
}: FilterSectionProps) {
  const generatedId = useId();
  const sectionId = id || generatedId;
  const triggerId = `${sectionId}-trigger`;
  const contentId = `${sectionId}-content`;
  const headerId = `${sectionId}-header`;

  const isControlled = controlledOpen !== undefined;
  const [internalOpen, setInternalOpen] = useState(defaultOpen);
  const isOpen = isControlled ? controlledOpen : internalOpen;

  const toggleOpen = () => {
    const next = !isOpen;
    if (!isControlled) {
      setInternalOpen(next);
    }
    onOpenChange?.(next);
  };

  return (
    <div className={cn('w-full space-y-1', className)}>
      {/* Header Container */}
      <div className={cn('flex items-center justify-between gap-2 py-1', headerClassName)}>
        {/* Left Side: Clickable Trigger with Icon and Title */}
        <button
          type="button"
          id={triggerId}
          aria-expanded={isOpen}
          aria-controls={contentId}
          onClick={toggleOpen}
          className="flex items-center gap-2 flex-1 min-w-0 text-left cursor-pointer group focus-visible:outline-hidden focus-visible:ring-2 focus-visible:ring-ring rounded-lg py-1 pr-2 select-none"
        >
          {icon && (
            <span className="text-muted-foreground group-hover:text-primary transition-colors shrink-0">
              {React.isValidElement(icon)
                ? icon
                : React.createElement(icon as React.ComponentType<{ className?: string }>, {
                    className: 'w-4 h-4 text-violet-500',
                  })}
            </span>
          )}
          <span
            id={headerId}
            className="text-sm sm:text-base font-bold text-foreground group-hover:text-primary transition-colors truncate"
          >
            {title}
          </span>
        </button>

        {/* Right Side: Optional Action (Clear), Active Badge, and Rotating Chevron */}
        <div className="flex items-center gap-2 shrink-0">
          {onClear && (
            <button
              type="button"
              onClick={(e) => {
                e.stopPropagation();
                onClear();
              }}
              className="text-xs text-primary dark:text-violet-400 font-semibold hover:underline px-1.5 py-0.5 rounded cursor-pointer transition-colors"
              aria-label={`Clear ${typeof title === 'string' ? title : 'filters'}`}
            >
              {clearText}
            </button>
          )}

          {activeBadge != null && activeBadge !== '' && (
            <span className="inline-flex items-center px-2 py-0.5 rounded-full text-xs font-semibold bg-primary/10 text-primary dark:bg-violet-500/15 dark:text-violet-300 border border-primary/20 dark:border-violet-500/30">
              {activeBadge}
            </span>
          )}

          <button
            type="button"
            onClick={toggleOpen}
            aria-expanded={isOpen}
            aria-controls={contentId}
            aria-label={isOpen ? 'Collapse section' : 'Expand section'}
            className="p-1 text-muted-foreground hover:text-foreground transition-colors rounded-md cursor-pointer"
          >
            <ChevronDown
              className={cn(
                'w-4 h-4 transition-transform duration-200 ease-in-out',
                isOpen ? 'rotate-180' : 'rotate-0'
              )}
            />
          </button>
        </div>
      </div>

      {/* Expand/Collapse Animated Body */}
      <AnimatePresence initial={false}>
        {isOpen && (
          <motion.div
            id={contentId}
            role="region"
            aria-labelledby={headerId}
            initial={{ height: 0, opacity: 0 }}
            animate={{ height: 'auto', opacity: 1 }}
            exit={{ height: 0, opacity: 0 }}
            transition={{ duration: 0.2, ease: 'easeInOut' }}
            className="overflow-hidden"
          >
            <div className={cn('pt-2 pb-1 space-y-2', contentClassName)}>
              {children}
            </div>
          </motion.div>
        )}
      </AnimatePresence>
    </div>
  );
}
