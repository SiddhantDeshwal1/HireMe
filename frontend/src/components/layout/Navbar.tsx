'use client';

import React from 'react';
import Link from 'next/link';
import { usePathname } from 'next/navigation';
import { motion } from 'framer-motion';
import { Compass, Briefcase, Search } from 'lucide-react';
import { ProfileDropdown } from '@/components/layout/ProfileDropdown';

const navLinks = [
  { name: 'Explore', href: '/explore', icon: Compass },
];

export function Navbar() {
  const pathname = usePathname();

  return (
    <header className="sticky top-0 z-40 w-full border-b border-border bg-background/95 backdrop-blur-md">
      <div className="max-w-7xl mx-auto px-4 sm:px-6 lg:px-8 h-16 flex items-center justify-between gap-6">
        {/* Brand Logo */}
        <Link href="/" className="flex items-center gap-2.5 shrink-0 group">
          <div className="w-8 h-8 rounded-lg bg-navy-600 flex items-center justify-center text-white shrink-0 shadow-sm">
            <Briefcase className="w-4 h-4" />
          </div>
          <span className="font-bold text-lg tracking-tight text-foreground group-hover:text-navy-600 transition-colors">
            HireMe
          </span>
        </Link>

        {/* Desktop Nav Links */}
        <nav className="hidden md:flex items-center gap-1">
          {navLinks.map((link) => {
            const isActive = pathname === link.href || pathname?.startsWith(link.href + '/') || pathname?.startsWith(link.href + '?');
            const Icon = link.icon;
            return (
              <Link
                key={link.name}
                href={link.href}
                className={`flex items-center gap-1.5 px-3.5 py-2 rounded-lg text-sm font-medium transition-colors ${
                  isActive
                    ? 'text-foreground bg-secondary'
                    : 'text-muted-foreground hover:text-foreground hover:bg-secondary/70'
                }`}
              >
                <Icon className="w-4 h-4" />
                <span>{link.name}</span>
              </Link>
            );
          })}
        </nav>

        {/* Right section */}
        <div className="flex items-center gap-1.5 ml-auto">
          <motion.button
            whileTap={{ scale: 0.95 }}
            type="button"
            className="hidden md:flex items-center justify-center w-9 h-9 rounded-lg text-muted-foreground hover:text-foreground hover:bg-secondary/70 transition-colors"
            aria-label="Search"
          >
            <Search className="w-4 h-4" />
          </motion.button>
          <ProfileDropdown />
        </div>
      </div>
    </header>
  );
}
