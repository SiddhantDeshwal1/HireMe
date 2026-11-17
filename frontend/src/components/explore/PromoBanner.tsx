'use client';

import React, { useState, useSyncExternalStore } from 'react';
import { useRouter } from 'next/navigation';
import { X, Upload, Sparkles } from 'lucide-react';

const BANNER_KEY = 'hireme_banner_dismissed_v1';
const emptySubscribe = () => () => {};

interface PromoBannerProps {
  hasResume?: boolean;
}

export function PromoBanner({ hasResume = false }: PromoBannerProps) {
  const router = useRouter();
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
    <div className="bg-navy-50 dark:bg-navy-950/20 border-b border-navy-200/60 dark:border-navy-800/40">
      <div className="max-w-7xl mx-auto px-4 sm:px-6 lg:px-8 py-3 flex items-center gap-4">
        <Sparkles className="w-4 h-4 text-navy-600 shrink-0" />
        <div className="flex-1 min-w-0">
          <span className="text-sm font-semibold text-navy-900 dark:text-navy-200">
            Upload your resume to unlock Smart Matching
          </span>
          <span className="hidden sm:inline text-sm text-navy-700 dark:text-navy-400 ml-2">
            — get personalized role recommendations based on your skills.
          </span>
        </div>
        <button
          type="button"
          onClick={() => router.push('/profile')}
          className="shrink-0 inline-flex items-center gap-1.5 px-3 py-1.5 rounded-lg bg-navy-600 text-white text-xs font-semibold hover:bg-navy-700 transition-colors"
        >
          <Upload className="w-3.5 h-3.5" />
          <span>Upload Resume</span>
        </button>
        <button
          type="button"
          onClick={dismiss}
          aria-label="Dismiss"
          className="shrink-0 text-navy-500 hover:text-navy-700 dark:hover:text-navy-300 transition-colors"
        >
          <X className="w-4 h-4" />
        </button>
      </div>
    </div>
  );
}
