'use client';

import React, { useState, useRef, useEffect } from 'react';
import { useRouter } from 'next/navigation';
import { motion, AnimatePresence } from 'framer-motion';
import {
  User,
  Briefcase,
  LogOut,
  Sun,
  Moon,
  Monitor,
} from 'lucide-react';
import { useTheme } from 'next-themes';
import { usePreferences } from '@/context/PreferencesContext';
import { toast } from 'sonner';

export function ProfileDropdown() {
  const router = useRouter();
  const { profile, currentUser, logout } = usePreferences();
  const { theme, setTheme } = useTheme();
  const [isOpen, setIsOpen] = useState(false);
  const dropdownRef = useRef<HTMLDivElement>(null);

  const displayName = currentUser?.name || profile.name || 'User';
  const displayEmail = currentUser?.email || profile.email || 'user@hireme.dev';
  const initial = displayName.charAt(0).toUpperCase();
  const isAdmin = currentUser?.role === 'admin';

  useEffect(() => {
    function handleClickOutside(event: MouseEvent) {
      if (dropdownRef.current && !dropdownRef.current.contains(event.target as Node)) {
        setIsOpen(false);
      }
    }
    document.addEventListener('mousedown', handleClickOutside);
    return () => document.removeEventListener('mousedown', handleClickOutside);
  }, []);

  const handleThemeChange = (newTheme: 'light' | 'dark' | 'system') => {
    setTheme(newTheme);
    toast.success(`Theme: ${newTheme}`);
  };

  const handleLogout = () => {
    setIsOpen(false);
    logout();
    toast.info('Signed out. See you soon!');
  };

  const navigate = (path: string) => {
    setIsOpen(false);
    router.push(path);
  };

  return (
    <div className="relative" ref={dropdownRef}>
      {/* Avatar button */}
      <button
        type="button"
        onClick={() => setIsOpen(!isOpen)}
        className="w-9 h-9 rounded-full bg-navy-600 flex items-center justify-center font-bold text-white text-sm shadow-sm hover:bg-navy-700 transition-colors focus:outline-none focus:ring-2 focus:ring-navy-500 focus:ring-offset-2 focus:ring-offset-background cursor-pointer"
        aria-label="User Profile Menu"
      >
        {initial}
      </button>

      <AnimatePresence>
        {isOpen && (
          <motion.div
            initial={{ opacity: 0, scale: 0.95, y: 8 }}
            animate={{ opacity: 1, scale: 1, y: 0 }}
            exit={{ opacity: 0, scale: 0.95, y: 8 }}
            transition={{ duration: 0.12 }}
            className="absolute right-0 mt-2 w-72 rounded-2xl bg-card border border-border shadow-xl p-2 z-50"
          >
            {/* User identity header */}
            <div className="flex items-center gap-3 p-3 mb-1">
              <div className="w-10 h-10 rounded-full bg-navy-600 flex items-center justify-center font-bold text-white text-sm shrink-0">
                {initial}
              </div>
              <div className="min-w-0">
                <div className="flex items-center gap-1.5">
                  <span className="text-sm font-semibold text-foreground truncate">{displayName}</span>
                  {isAdmin && (
                    <span className="text-[10px] font-bold uppercase px-1.5 py-0.5 rounded bg-emerald-500/15 text-emerald-600 dark:text-emerald-400 border border-emerald-500/25">
                      Admin
                    </span>
                  )}
                </div>
                <span className="text-xs text-muted-foreground truncate block">{displayEmail}</span>
              </div>
            </div>

            <div className="h-px bg-border/60 mx-1 mb-1" />

            {/* Navigation items */}
            <div className="space-y-0.5">
              <button
                type="button"
                onClick={() => navigate('/profile')}
                className="w-full flex items-center gap-3 px-3 py-2.5 rounded-xl text-sm font-medium text-foreground hover:bg-secondary/70 transition-colors cursor-pointer text-left"
              >
                <User className="w-4 h-4 text-muted-foreground shrink-0" />
                <div>
                  <div className="font-medium">Your Profile</div>
                  <div className="text-xs text-muted-foreground">Personal details & resume</div>
                </div>
              </button>

              <button
                type="button"
                onClick={() => navigate('/history')}
                className="w-full flex items-center gap-3 px-3 py-2.5 rounded-xl text-sm font-medium text-foreground hover:bg-secondary/70 transition-colors cursor-pointer text-left"
              >
                <Briefcase className="w-4 h-4 text-muted-foreground shrink-0" />
                <div>
                  <div className="font-medium">Your Career</div>
                  <div className="text-xs text-muted-foreground">Applications & saved roles</div>
                </div>
              </button>
            </div>

            <div className="h-px bg-border/60 mx-1 my-1.5" />

            {/* Theme selector */}
            <div className="px-3 py-2">
              <div className="flex items-center justify-between mb-2">
                <span className="text-xs font-medium text-muted-foreground">Theme</span>
                <span className="text-xs capitalize text-muted-foreground">{theme || 'system'}</span>
              </div>
              <div className="grid grid-cols-3 gap-1">
                {(['light', 'dark', 'system'] as const).map((t) => {
                  const icons = { light: Sun, dark: Moon, system: Monitor };
                  const Icon = icons[t];
                  return (
                    <button
                      key={t}
                      type="button"
                      onClick={() => handleThemeChange(t)}
                      className={`py-1.5 rounded-lg text-xs font-medium flex items-center justify-center gap-1.5 transition-all border cursor-pointer ${
                        theme === t
                          ? 'bg-navy-600 text-white border-navy-600'
                          : 'bg-background text-muted-foreground border-border hover:text-foreground hover:bg-secondary/70'
                      }`}
                    >
                      <Icon className="w-3.5 h-3.5" />
                      <span className="capitalize">{t}</span>
                    </button>
                  );
                })}
              </div>
            </div>

            <div className="h-px bg-border/60 mx-1 my-1.5" />

            {/* Sign out */}
            <button
              type="button"
              onClick={handleLogout}
              className="w-full flex items-center gap-3 px-3 py-2.5 rounded-xl text-sm font-medium text-rose-500 hover:bg-rose-500/10 transition-colors cursor-pointer"
            >
              <LogOut className="w-4 h-4 shrink-0" />
              <span>Sign Out</span>
            </button>
          </motion.div>
        )}
      </AnimatePresence>
    </div>
  );
}
