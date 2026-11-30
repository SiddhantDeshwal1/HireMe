'use client';

import React, { useState, useSyncExternalStore } from 'react';
import Link from 'next/link';
import { X, FileText } from 'lucide-react';

const BANNER_KEY = 'hireme_banner_dismissed_v1';
const emptySubscribe = () => () => {};

interface PromoBannerProps {
  hasResume?: boolean;
}

export function PromoBanner({ hasResume = false }: PromoBannerProps) {
  const [isDismissed, setIsDismissed] = useState(false);

  const isVisible = useSyncExternalStore(
    emptySubscribe,
    () => {
      try {
        return localStorage.getItem(BANNER_KEY) !== '1';
      } catch {
        return false;
      }
    },
    () => false
  );

  const dismiss = () => {
    try {
      localStorage.setItem(BANNER_KEY, '1');
    } catch {}
    setIsDismissed(true);
  };

  if (!isVisible || hasResume || isDismissed) return null;

  return (
    <div className="bg-secondary/40 border-b border-border">
      <div className="max-w-7xl mx-auto px-4 sm:px-6 lg:px-8 py-2 flex items-center gap-3">
        <FileText aria-hidden="true" className="w-4 h-4 text-muted-foreground shrink-0" />
        <div className="flex-1 min-w-0">
          <span className="text-sm font-semibold text-foreground">
            Compare jobs with your resume
          </span>
          <span className="hidden sm:inline text-sm text-muted-foreground ml-2">
            See which skills appear in each listing.
          </span>
        </div>
        <Link href="/profile"
          className="shrink-0 inline-flex items-center gap-1.5 px-3 py-1.5 rounded-lg bg-navy-600 text-white text-xs font-semibold hover:bg-navy-700 transition-colors"
        >
          <span>Add resume</span>
        </Link>
        <button
          type="button"
          onClick={dismiss}
          aria-label="Dismiss resume reminder"
          className="flex h-9 w-9 items-center justify-center shrink-0 text-muted-foreground hover:text-navy-700 dark:hover:text-navy-300 transition-colors"
        >
          <X className="w-4 h-4" />
        </button>
      </div>
    </div>
  );
}
