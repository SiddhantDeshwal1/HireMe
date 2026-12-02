'use client';

import React, { useState, memo } from 'react';
import { getCompanyLogo, getCompanyLogoSlug, getCanonicalCompanyName } from '@/lib/companyLogo';

const BACKEND_URL = (process.env.NEXT_PUBLIC_BACKEND_URL ?? 'http://localhost:8000').replace(/\/$/, '');
const LOGO_EXTENSIONS = ['.png', '.svg', '.webp', '.jpg', '.jpeg', '.ico'] as const;

export interface CompanyLogoProps {
  name: string;
  domain?: string | null;
  logoUrl?: string | null;
  size?: 'xs' | 'sm' | 'md' | 'lg' | 'xl';
  className?: string;
}

const SIZE_MAP = {
  xs: { container: 'w-5 h-5 rounded-md p-0.5', letter: 'text-[10px]', pixels: 20 },
  sm: { container: 'w-9 h-9 rounded-lg p-1.5', letter: 'text-sm', pixels: 36 },
  md: { container: 'w-12 h-12 rounded-lg p-1.5', letter: 'text-lg', pixels: 48 },
  lg: { container: 'w-16 h-16 rounded-lg p-1.5', letter: 'text-xl', pixels: 64 },
  xl: { container: 'w-20 h-20 rounded-lg p-1.5', letter: 'text-2xl', pixels: 80 },
};

function buildLogoCandidates(src: string, slug: string): string[] {
  const candidates: string[] = [];
  if (src) candidates.push(src);

  const localMatch = src.match(/^(\/logos\/[^.?#]+?)(?:\.(png|svg|webp|jpg|jpeg|ico))?$/i);
  const stem = localMatch ? localMatch[1] : slug ? `/logos/${slug}` : '';

  if (stem) {
    for (const ext of LOGO_EXTENSIONS) {
      candidates.push(`${stem}${ext}`);
    }
    if (BACKEND_URL) {
      if (src.startsWith('/logos/')) {
        candidates.push(`${BACKEND_URL}${src}`);
      }
      for (const ext of LOGO_EXTENSIONS) {
        candidates.push(`${BACKEND_URL}${stem}${ext}`);
      }
    }
  }

  return Array.from(new Set(candidates.filter(Boolean)));
}

/** Keying the image state by source resets fallbacks when a detail pane changes jobs. */
function LogoImage({ candidates, name, pixels, letterClass }: { candidates: string[]; name: string; pixels: number; letterClass: string }) {
  const [attempt, setAttempt] = useState(0);
  const currentSrc = candidates[attempt];
  const initials = name.trim().split(/\s+/).slice(0, 2).map(word => word.charAt(0)).join('').toUpperCase() || '?';

  if (!currentSrc) {
    return <span role="img" aria-label={name} className={`${letterClass} font-semibold text-slate-700`}>{initials}</span>;
  }

  return (
    // Arbitrary employer assets retain a browser-native onError fallback.
    // eslint-disable-next-line @next/next/no-img-element
    <img
      src={currentSrc}
      alt={name}
      width={pixels}
      height={pixels}
      loading="lazy"
      decoding="async"
      className="h-full w-full object-contain"
      onError={() => setAttempt(value => value + 1)}
    />
  );
}

function CompanyLogoComponent({ name, domain, logoUrl, size = 'md', className = '' }: CompanyLogoProps) {
  const src = getCompanyLogo(name, domain ?? undefined, logoUrl);
  const slug = getCompanyLogoSlug(name, domain ?? undefined);
  const candidates = buildLogoCandidates(src, slug);
  const canonicalName = getCanonicalCompanyName(name, domain ?? undefined);
  const { container, letter, pixels } = SIZE_MAP[size];

  return (
    <div className={`${container} flex shrink-0 items-center justify-center overflow-hidden border border-slate-200 bg-white ${className}`}>
      <LogoImage key={`${src}:${slug}:${canonicalName}`} candidates={candidates} name={canonicalName} pixels={pixels} letterClass={letter} />
    </div>
  );
}

export const CompanyLogo = memo(CompanyLogoComponent);
export default CompanyLogo;
