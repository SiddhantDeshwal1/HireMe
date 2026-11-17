'use client';

import React, { createContext, useContext, useEffect, useSyncExternalStore } from 'react';
import { AuthUser, Currency, UserPreferences, UserProfile } from '@/types/job';

export const DEFAULT_PREFERENCES: UserPreferences = {
  targetRoles: [
    'Frontend Engineer',
    'Full Stack Developer',
    'Software Engineer',
    'Backend Engineer',
    'Platform / DevOps Engineer',
    'AI / ML Engineer',
  ],
  experienceLevels: ['entry', 'mid', 'senior'],
  workSetups: ['remote', 'hybrid', 'on-site'],
  jobTypes: ['full-time', 'internship', 'contract'],
  preferredLocations: ['Worldwide', 'United States', 'India', 'Europe', 'Remote'],
  minSalary: 0,
  currency: 'USD',
  primaryTechStack: [
    'TypeScript',
    'React',
    'Next.js',
    'Node.js',
    'Python',
    'Go',
    'Tailwind CSS',
    'PostgreSQL',
  ],
  remoteOnly: false,
  maxPostingAgeDays: 30,
  strictMatching: false,
};

const INITIAL_PROFILE: UserProfile = {
  id: 'usr_default_hireme',
  email: 'admin@hireme.dev',
  name: 'Admin User',
  avatarUrl: null,
  onboardingCompleted: true,
  preferences: DEFAULT_PREFERENCES,
  savedJobIds: [],
  reportedJobIds: [],
  createdAt: '2026-10-01T00:00:00.000Z',
  updatedAt: '2026-10-01T00:00:00.000Z',
};

const STORAGE_KEY = 'hireme_user_profile_v2';
const AUTH_KEY = 'hireme_auth_user_v2';

let cachedProfile: UserProfile = INITIAL_PROFILE;
let cachedAuthUser: AuthUser | null = null;
let cachedIsAuthModalOpen = false;
let isHydratedState = false;

const listeners = new Set<() => void>();

function emitChange() {
  for (const listener of listeners) {
    listener();
  }
}

function getStoredProfileSnapshot(): UserProfile {
  return cachedProfile;
}

function getServerSnapshot(): UserProfile {
  return INITIAL_PROFILE;
}

function getStoredUserSnapshot(): AuthUser | null {
  return cachedAuthUser;
}

function getServerUserSnapshot(): AuthUser | null {
  return null;
}

function getStoredModalSnapshot(): boolean {
  return cachedIsAuthModalOpen;
}

function getServerModalSnapshot(): boolean {
  return false;
}

function getHydratedSnapshot(): boolean {
  return isHydratedState;
}

function getServerHydratedSnapshot(): boolean {
  return false;
}

function subscribe(callback: () => void) {
  listeners.add(callback);
  return () => {
    listeners.delete(callback);
  };
}

interface PreferencesContextType {
  profile: UserProfile;
  currentUser: AuthUser | null;
  currency: Currency;
  isAuthModalOpen: boolean;
  isHydrated: boolean;
  setCurrency: (c: Currency | string) => void;
  openAuthModal: () => void;
  closeAuthModal: () => void;
  login: (user: AuthUser) => void;
  logout: () => void;
  updatePreferences: (newPrefs: Partial<UserPreferences>) => void;
  completeOnboarding: (prefs: UserPreferences) => void;
  toggleSaveJob: (jobId: string) => boolean;
  isJobSaved: (jobId: string) => boolean;
  reportJobDead: (jobId: string, reason: string, notes?: string) => Promise<boolean>;
  isJobReported: (jobId: string) => boolean;
  resetPreferences: () => void;
}

const PreferencesContext = createContext<PreferencesContextType | undefined>(undefined);

export function PreferencesProvider({ children }: { children: React.ReactNode }) {
  const profile = useSyncExternalStore(
    subscribe,
    getStoredProfileSnapshot,
    getServerSnapshot
  );

  const currentUser = useSyncExternalStore(
    subscribe,
    getStoredUserSnapshot,
    getServerUserSnapshot
  );

  const isAuthModalOpen = useSyncExternalStore(
    subscribe,
    getStoredModalSnapshot,
    getServerModalSnapshot
  );

  const isHydrated = useSyncExternalStore(
    subscribe,
    getHydratedSnapshot,
    getServerHydratedSnapshot
  );

  useEffect(() => {
    if (isHydratedState) return;

    try {
      const stored = localStorage.getItem(STORAGE_KEY);
      if (stored) {
        const parsed = JSON.parse(stored);
        cachedProfile = {
          ...INITIAL_PROFILE,
          ...parsed,
          preferences: {
            ...INITIAL_PROFILE.preferences,
            ...(parsed.preferences || {}),
          },
        };
      }
    } catch (e) {
      console.error('Failed to load profile from localStorage', e);
    }

    try {
      const storedAuth = localStorage.getItem(AUTH_KEY);
      if (storedAuth) {
        cachedAuthUser = JSON.parse(storedAuth);
      }
      cachedIsAuthModalOpen = false;
    } catch {
      cachedIsAuthModalOpen = false;
    }

    isHydratedState = true;
    emitChange();
  }, []);

  const saveToStorage = (updated: UserProfile) => {
    cachedProfile = updated;
    try {
      localStorage.setItem(STORAGE_KEY, JSON.stringify(updated));
    } catch (e) {
      console.error('Failed to persist profile', e);
    }
    emitChange();
  };

  const login = (user: AuthUser) => {
    cachedAuthUser = user;
    cachedIsAuthModalOpen = false;
    try {
      localStorage.setItem(AUTH_KEY, JSON.stringify(user));
    } catch (e) {
      console.error('Failed to persist auth', e);
    }

    // Sync profile name and email with authenticated user
    const updated = {
      ...cachedProfile,
      name: user.name,
      email: user.email,
      onboardingCompleted: user.onboardingCompleted,
    };
    saveToStorage(updated);
  };

  const logout = () => {
    cachedAuthUser = null;
    cachedIsAuthModalOpen = true;
    try {
      localStorage.removeItem(AUTH_KEY);
    } catch (e) {
      console.error('Failed to clear auth', e);
    }
    emitChange();
  };

  const setCurrency = (c: Currency | string) => {
    updatePreferences({ currency: (c?.toString().toUpperCase() || 'USD') as Currency });
  };

  const updatePreferences = (newPrefs: Partial<UserPreferences>) => {
    const updated: UserProfile = {
      ...cachedProfile,
      preferences: {
        ...cachedProfile.preferences,
        ...newPrefs,
      },
      updatedAt: new Date().toISOString(),
    };
    saveToStorage(updated);
  };

  const completeOnboarding = (prefs: UserPreferences) => {
    const updated: UserProfile = {
      ...cachedProfile,
      onboardingCompleted: true,
      preferences: prefs,
      updatedAt: new Date().toISOString(),
    };
    if (cachedAuthUser) {
      cachedAuthUser = { ...cachedAuthUser, onboardingCompleted: true };
      try {
        localStorage.setItem(AUTH_KEY, JSON.stringify(cachedAuthUser));
      } catch (e) {
        console.error('Failed to persist auth', e);
      }
    }
    saveToStorage(updated);
  };

  const toggleSaveJob = (jobId: string): boolean => {
    const alreadySaved = cachedProfile.savedJobIds.includes(jobId);
    const newSaved = alreadySaved
      ? cachedProfile.savedJobIds.filter((id) => id !== jobId)
      : [...cachedProfile.savedJobIds, jobId];

    const updated: UserProfile = {
      ...cachedProfile,
      savedJobIds: newSaved,
      updatedAt: new Date().toISOString(),
    };
    saveToStorage(updated);
    return !alreadySaved;
  };

  const isJobSaved = (jobId: string) => {
    return profile.savedJobIds.includes(jobId);
  };

  const reportJobDead = async (jobId: string): Promise<boolean> => {
    if (cachedProfile.reportedJobIds.includes(jobId)) {
      return true;
    }
    const updated: UserProfile = {
      ...cachedProfile,
      reportedJobIds: [...cachedProfile.reportedJobIds, jobId],
      updatedAt: new Date().toISOString(),
    };
    saveToStorage(updated);
    return true;
  };

  const isJobReported = (jobId: string) => {
    return profile.reportedJobIds.includes(jobId);
  };

  const resetPreferences = () => {
    const resetProfile: UserProfile = {
      ...cachedProfile,
      preferences: DEFAULT_PREFERENCES,
      updatedAt: new Date().toISOString(),
    };
    saveToStorage(resetProfile);
  };

  return (
    <PreferencesContext.Provider
      value={{
        profile,
        currentUser,
        currency: profile.preferences.currency || 'USD',
        isAuthModalOpen,
        isHydrated,
        setCurrency,
        openAuthModal: () => {
          cachedIsAuthModalOpen = true;
          emitChange();
        },
        closeAuthModal: () => {
          cachedIsAuthModalOpen = false;
          emitChange();
        },
        login,
        logout,
        updatePreferences,
        completeOnboarding,
        toggleSaveJob,
        isJobSaved,
        reportJobDead,
        isJobReported,
        resetPreferences,
      }}
    >
      {children}
    </PreferencesContext.Provider>
  );
}

export function usePreferences() {
  const context = useContext(PreferencesContext);
  if (!context) {
    throw new Error('usePreferences must be used within a PreferencesProvider');
  }
  return context;
}
