'use client';

import Link from 'next/link';
import { Menu } from '@base-ui/react/menu';
import { LogOut, Monitor, Moon, Sun, User } from 'lucide-react';
import { useTheme } from 'next-themes';
import { usePreferences } from '@/context/PreferencesContext';
import { Button } from '@/components/ui/button';
import { ThemeToggle } from '@/components/layout/ThemeToggle';

const itemClass = 'flex w-full items-center gap-2 rounded-md px-3 py-2.5 text-sm text-foreground data-highlighted:bg-secondary data-highlighted:outline-none';

export function ProfileDropdown() {
  const { currentUser, logout, openAuthModal, isHydrated } = usePreferences();
  const { theme, setTheme } = useTheme();

  if (!currentUser) {
    return (
      <div className="flex items-center gap-1">
        <ThemeToggle />
        <Button variant="outline" className="h-10 px-4" onClick={openAuthModal} disabled={!isHydrated}>Sign in</Button>
      </div>
    );
  }

  const displayName = currentUser.name || currentUser.username;
  return (
    <Menu.Root>
      <Menu.Trigger aria-label="Account menu" className="flex size-10 items-center justify-center rounded-full border border-border bg-secondary text-sm font-semibold hover:bg-muted">
        {displayName.charAt(0).toUpperCase()}
      </Menu.Trigger>
      <Menu.Portal>
        <Menu.Positioner align="end" sideOffset={8} className="z-50">
          <Menu.Popup className="w-64 max-w-[calc(100vw-2rem)] rounded-lg border border-border bg-popover p-1.5 text-popover-foreground shadow-lg outline-none">
            <div className="px-3 py-3">
              <p className="truncate text-sm font-semibold">{displayName}</p>
              {currentUser.email && <p className="mt-0.5 truncate text-xs text-muted-foreground">{currentUser.email}</p>}
            </div>
            <Menu.Separator className="my-1 h-px bg-border" />
            <Menu.Item render={<Link href="/profile" />} className={itemClass}><User className="size-4" aria-hidden="true" />Profile</Menu.Item>
            <Menu.Item render={<Link href="/onboarding" />} className={itemClass}>Job preferences</Menu.Item>
            <Menu.Separator className="my-1 h-px bg-border" />
            <Menu.Group>
              <Menu.GroupLabel className="px-3 py-2 text-xs font-medium text-muted-foreground">Appearance</Menu.GroupLabel>
              <Menu.RadioGroup value={theme ?? 'system'} onValueChange={setTheme}>
                {([{ value: 'light', label: 'Light', icon: Sun }, { value: 'dark', label: 'Dark', icon: Moon }, { value: 'system', label: 'System', icon: Monitor }] as const).map(({ value, label, icon: Icon }) => (
                  <Menu.RadioItem key={value} value={value} closeOnClick={false} className={`${itemClass} justify-between`}>
                    <span className="flex items-center gap-2"><Icon className="size-4" aria-hidden="true" />{label}</span>
                    <Menu.RadioItemIndicator className="size-2 rounded-full bg-primary" />
                  </Menu.RadioItem>
                ))}
              </Menu.RadioGroup>
            </Menu.Group>
            <Menu.Separator className="my-1 h-px bg-border" />
            <Menu.Item onClick={logout} className={itemClass}><LogOut className="size-4" aria-hidden="true" />Sign out</Menu.Item>
          </Menu.Popup>
        </Menu.Positioner>
      </Menu.Portal>
    </Menu.Root>
  );
}
