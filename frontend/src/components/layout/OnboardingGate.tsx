'use client';

import { useEffect } from 'react';
import { usePathname, useRouter } from 'next/navigation';
import { usePreferences } from '@/context/PreferencesContext';

export function OnboardingGate() {
  const { isHydrated, currentUser, profile } = usePreferences();
  const pathname = usePathname();
  const router = useRouter();

  useEffect(() => {
    if (
      isHydrated &&
      currentUser &&
      !currentUser.onboardingCompleted &&
      !profile.onboardingCompleted &&
      pathname !== '/onboarding'
    ) {
      router.replace('/onboarding?step=1');
    }
  }, [isHydrated, currentUser, profile.onboardingCompleted, pathname, router]);

  return null;
}
