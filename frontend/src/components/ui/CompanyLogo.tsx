'use client';

import React, { useState, memo } from 'react';
import { getCompanyLogo, getCanonicalCompanyName } from '@/lib/companyLogo';

export interface CompanyLogoProps {
  name: string;
  domain?: string | null;
  logoUrl?: string | null;
  size?: 'sm' | 'md' | 'lg' | 'xl';
  className?: string;
}

const SIZE_MAP = {
  sm: { container: 'w-9 h-9', letter: 'text-sm', pixels: 36 },
  md: { container: 'w-12 h-12', letter: 'text-lg', pixels: 48 },
  lg: { container: 'w-16 h-16', letter: 'text-xl', pixels: 64 },
  xl: { container: 'w-20 h-20', letter: 'text-2xl', pixels: 80 },
};

/** Keying the image state by source resets fallbacks when a detail pane changes jobs. */
function LogoImage({ src, name, pixels, letterClass }: { src: string; name: string; pixels: number; letterClass: string }) {
  const [attempt, setAttempt] = useState(0);
  const canTrySvg = src.startsWith('/logos/') && src.endsWith('.png');
  const failed = !src || attempt >= (canTrySvg ? 2 : 1);
  const initials = name.trim().split(/\s+/).slice(0, 2).map(word => word.charAt(0)).join('').toUpperCase() || '?';

  if (failed) {
    return <span role="img" aria-label={name} className={`${letterClass} font-semibold text-slate-700`}>{initials}</span>;
  }

  return (
    // Arbitrary employer assets retain a browser-native onError fallback.
    // eslint-disable-next-line @next/next/no-img-element
    <img
      src={attempt === 1 ? src.replace(/\.png$/, '.svg') : src}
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
  const canonicalName = getCanonicalCompanyName(name, domain ?? undefined);
  const { container, letter, pixels } = SIZE_MAP[size];

  return (
    <div className={`${container} flex shrink-0 items-center justify-center overflow-hidden rounded-lg border border-slate-200 bg-white p-1.5 ${className}`}>
      <LogoImage key={`${src}:${canonicalName}`} src={src} name={canonicalName} pixels={pixels} letterClass={letter} />
    </div>
  );
}

export const CompanyLogo = memo(CompanyLogoComponent);
export default CompanyLogo;
