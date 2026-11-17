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
  sm: { container: 'w-9 h-9', letter: 'text-sm font-black' },
  md: { container: 'w-14 h-14', letter: 'text-xl font-black' },
  lg: { container: 'w-16 h-16', letter: 'text-2xl font-black' },
  xl: { container: 'w-20 h-20', letter: 'text-3xl font-black' },
};

function CompanyLogoComponent({ name, domain, logoUrl, size = 'md', className = '' }: CompanyLogoProps) {
  const [failed, setFailed] = useState(false);
  const [triedSvg, setTriedSvg] = useState(false);

  const src = getCompanyLogo(name, domain ?? undefined, logoUrl ?? undefined);
  const canonicalName = getCanonicalCompanyName(name, domain ?? undefined);
  const letter = canonicalName.charAt(0).toUpperCase();
  const { container, letter: letterClass } = SIZE_MAP[size];

  if (failed) {
    return (
      <div className={`${container} rounded-xl bg-navy-50 dark:bg-navy-950/30 border border-border/60 flex items-center justify-center shrink-0 overflow-hidden ${className}`}>
        <span className={`${letterClass} text-navy-600`}>{letter}</span>
      </div>
    );
  }

  return (
    <div className={`${container} rounded-xl bg-white border border-border/60 flex items-center justify-center p-1.5 shrink-0 overflow-hidden shadow-xs ${className}`}>
      <img
        src={src}
        alt={canonicalName}
        loading="lazy"
        decoding="async"
        className="w-full h-full object-contain"
        onError={(e) => {
          const target = e.currentTarget;
          if (!triedSvg && target.src.endsWith('.png')) {
            setTriedSvg(true);
            target.src = target.src.replace(/\.png$/, '.svg');
          } else {
            setFailed(true);
          }
        }}
      />
    </div>
  );
}

export const CompanyLogo = memo(CompanyLogoComponent);
export default CompanyLogo;
