'use client';

import Link from 'next/link';
import { usePathname } from 'next/navigation';
import { BrandLogo } from '@/components/layout/BrandLogo';

export function Footer() {
  const pathname = usePathname();
  if (pathname === '/explore' || pathname === '/saved-roles') return null;

  return (
    <footer className="mt-auto w-full border-t border-border bg-background">
      <div className="mx-auto flex max-w-7xl flex-col gap-6 px-4 py-8 sm:flex-row sm:items-center sm:justify-between sm:px-6 lg:px-8">
        <div className="space-y-2">
          <Link href="/" aria-label="HireMe home" className="inline-block rounded-sm"><BrandLogo className="text-lg" /></Link>
          <p className="text-xs text-muted-foreground">Tech jobs from company career pages.</p>
        </div>
        <nav aria-label="Footer navigation" className="flex flex-wrap gap-x-5 gap-y-3 text-sm text-muted-foreground">
          <Link href="/explore" className="hover:text-foreground">Browse jobs</Link>
          <Link href="/saved-roles" className="hover:text-foreground">Saved jobs</Link>
          <Link href="/profile" className="hover:text-foreground">Profile</Link>
        </nav>
        <p className="text-xs text-muted-foreground">© {new Date().getFullYear()} HireMe</p>
      </div>
    </footer>
  );
}
