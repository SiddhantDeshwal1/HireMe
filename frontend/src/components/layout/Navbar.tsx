'use client';

import Link from 'next/link';
import { usePathname } from 'next/navigation';
import { Menu } from '@base-ui/react/menu';
import { Menu as MenuIcon } from 'lucide-react';
import { ProfileDropdown } from '@/components/layout/ProfileDropdown';
import { BrandLogo } from '@/components/layout/BrandLogo';
import { usePreferences } from '@/context/PreferencesContext';

export function Navbar() {
  const pathname = usePathname();
  const { currentUser } = usePreferences();
  const navLinks = [
    { name: 'Jobs', href: '/explore' },
    { name: 'Resume Studio', href: '/resumes' },
    { name: 'My Career', href: '/my-career' },
    { name: 'Interviews', href: '/interviews' },
    { name: 'Alerts', href: '/alerts' },
    ...(currentUser?.role === 'admin' ? [{ name: 'Admin', href: '/admin' }] : []),
  ];
  const isActive = (href: string) =>
    pathname === href ||
    (href === '/explore' && pathname.startsWith('/jobs/')) ||
    (href === '/my-career' && (pathname.startsWith('/my-career') || pathname.startsWith('/history') || pathname.startsWith('/saved'))) ||
    (href === '/resumes' && pathname.startsWith('/resumes')) ||
    (href === '/interviews' && pathname.startsWith('/interviews'));

  return (
    <header className="sticky top-0 z-40 w-full border-b border-border bg-background">
      <div className="mx-auto flex h-16 max-w-7xl items-center justify-between gap-4 px-4 sm:px-6 lg:px-8">
        <Link href="/" aria-label="HireMe home" className="shrink-0 rounded-sm"><BrandLogo /></Link>
        <nav aria-label="Main navigation" className="hidden items-center gap-1 md:flex">
          {navLinks.map((link) => (
            <Link key={link.href} href={link.href} aria-current={isActive(link.href) ? 'page' : undefined}
              className={`rounded-md px-3 py-2 text-sm font-medium transition-colors ${isActive(link.href) ? 'bg-secondary text-foreground' : 'text-muted-foreground hover:bg-secondary hover:text-foreground'}`}>
              {link.name}
            </Link>
          ))}
        </nav>
        <div className="flex items-center gap-2">
          <div className="md:hidden">
            <Menu.Root>
              <Menu.Trigger aria-label="Open navigation menu" className="flex size-11 items-center justify-center rounded-md border border-border hover:bg-secondary">
                <MenuIcon className="size-5" aria-hidden="true" />
              </Menu.Trigger>
              <Menu.Portal>
                <Menu.Positioner align="end" sideOffset={8} className="z-50">
                  <Menu.Popup aria-label="Main navigation" className="min-w-48 rounded-lg border border-border bg-popover p-1.5 text-popover-foreground shadow-lg outline-none">
                    {navLinks.map((link) => (
                      <Menu.Item key={link.href} render={<Link href={link.href} />} aria-current={isActive(link.href) ? 'page' : undefined}
                        className="block rounded-md px-3 py-3 text-sm data-highlighted:bg-secondary data-highlighted:outline-none">
                        {link.name}
                      </Menu.Item>
                    ))}
                  </Menu.Popup>
                </Menu.Positioner>
              </Menu.Portal>
            </Menu.Root>
          </div>
          <ProfileDropdown />
        </div>
      </div>
    </header>
  );
}
