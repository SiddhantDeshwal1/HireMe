'use client';

import React, { createContext, useContext, useEffect, useSyncExternalStore } from 'react';
import { AuthUser, Currency, UserPreferences, UserProfile } from '@/types/job';
import { clearAccessToken, restoreSession } from '@/lib/auth';
import {
  clearPendingApplication,
  completeOnboardingApi,
  fetchUserProfilePreferences,
  fetchUserSavedJobIds,
  removeUserJob,
  reportDeadLink,
  saveUserJob,
  saveUserProfilePreferences,
} from '@/lib/api';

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
  id: 'guest',
  email: '',
  name: '',
  avatarUrl: null,
  onboardingCompleted: false,
  preferences: DEFAULT_PREFERENCES,
  savedJobIds: [],
  reportedJobIds: [],
  createdAt: '2026-10-01T00:00:00.000Z',
  updatedAt: '2026-10-01T00:00:00.000Z',
};

const STORAGE_KEY = 'hireme_user_profile_v2';
const AUTH_KEY = 'hireme_auth_user_v2';

function profileStorageKey(user: AuthUser | null): string {
  return `${STORAGE_KEY}:${user?.username ?? 'guest'}`;
}

function loadProfile(user: AuthUser | null): UserProfile {
  const initial = {
    ...INITIAL_PROFILE,
    id: user?.id ?? 'guest',
    name: user?.name ?? '',
    email: user?.email ?? '',
    onboardingCompleted: user?.onboardingCompleted ?? false,
  };
  try {
    let stored = localStorage.getItem(profileStorageKey(user));
    // Migrate the old shared profile only when its identity matches this account.
    if (!stored && user) {
      const legacy = localStorage.getItem(STORAGE_KEY);
      if (legacy) {
        const parsed = JSON.parse(legacy);
        if (parsed.email === user.email && parsed.name === user.name) stored = legacy;
      }
    }
    if (!stored) return initial;
    const parsed = JSON.parse(stored);
    return {
      ...initial,
      preferences: { ...DEFAULT_PREFERENCES, ...parsed.preferences },
      savedJobIds: Array.isArray(parsed.savedJobIds) ? parsed.savedJobIds.filter((id: unknown) => typeof id === 'string') : [],
      reportedJobIds: Array.isArray(parsed.reportedJobIds) ? parsed.reportedJobIds.filter((id: unknown) => typeof id === 'string') : [],
      onboardingCompleted: Boolean(user?.onboardingCompleted || parsed.onboardingCompleted),
    };
  } catch {
    return initial;
  }
}

let cachedProfile: UserProfile = INITIAL_PROFILE;
let cachedAuthUser: AuthUser | null = null;
let cachedIsAuthModalOpen = false;
let isHydratedState = false;
let authRevision = 0;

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
  completeOnboarding: (prefs: UserPreferences) => Promise<void>;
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

  const syncUserAccountState = async (user: AuthUser, revision: number) => {
    try {
      const [remoteSavedIds, remotePrefs] = await Promise.all([
        fetchUserSavedJobIds().catch(() => null),
        fetchUserProfilePreferences().catch(() => null),
      ]);
      if (revision !== authRevision || cachedAuthUser?.username !== user.username) return;

      const localSaved = cachedProfile.savedJobIds;
      let mergedSaved = localSaved;
      if (Array.isArray(remoteSavedIds)) {
        const missingRemote = localSaved.filter(id => !remoteSavedIds.includes(id));
        if (missingRemote.length > 0) {
          void Promise.all(missingRemote.map(id => saveUserJob(id).catch(() => null)));
        }
        mergedSaved = Array.from(new Set([...remoteSavedIds, ...localSaved]));
      }

      const mergedPrefs = remotePrefs
        ? { ...DEFAULT_PREFERENCES, ...cachedProfile.preferences, ...remotePrefs }
        : cachedProfile.preferences;

      const nextProfile: UserProfile = {
        ...cachedProfile,
        preferences: mergedPrefs,
        savedJobIds: mergedSaved,
      };
      cachedProfile = nextProfile;
      try {
        localStorage.setItem(profileStorageKey(user), JSON.stringify(nextProfile));
      } catch {
        // Ignore storage write errors
      }
      emitChange();
    } catch {
      // Keep local cached state if background sync fails
    }
  };

  useEffect(() => {
    if (isHydratedState) return;
    let active = true;
    const revision = authRevision;
    async function hydrate() {
      // A cached identity alone is not proof of a signed-in session.
      const user = await restoreSession().catch(() => null);
      if (!active || revision !== authRevision) return;
      cachedAuthUser = user;
      cachedProfile = loadProfile(user);
      cachedIsAuthModalOpen = false;
      isHydratedState = true;
      emitChange();
      if (user) {
        void syncUserAccountState(user, revision);
      }
    }
    void hydrate();
    return () => { active = false; };
  }, []);

  const saveToStorage = (updated: UserProfile) => {
    cachedProfile = updated;
    try {
      localStorage.setItem(profileStorageKey(cachedAuthUser), JSON.stringify(updated));
    } catch (e) {
      console.error('Failed to persist profile', e);
    }
    emitChange();
  };

  const login = (user: AuthUser) => {
    authRevision++;
    const revision = authRevision;
    isHydratedState = true;
    cachedAuthUser = user;
    cachedIsAuthModalOpen = false;
    try {
      localStorage.setItem(AUTH_KEY, JSON.stringify(user));
    } catch (e) {
      console.error('Failed to persist auth', e);
    }

    // Sync profile name and email with authenticated user
    const storedProfile = loadProfile(user);
    const updated = {
      ...storedProfile,
      name: user.name,
      email: user.email,
      onboardingCompleted: user.onboardingCompleted || storedProfile.onboardingCompleted,
    };
    saveToStorage(updated);
    void syncUserAccountState(user, revision);
  };

  const logout = () => {
    authRevision++;
    isHydratedState = true;
    clearAccessToken();
    clearPendingApplication();
    cachedAuthUser = null;
    cachedProfile = loadProfile(null);
    cachedIsAuthModalOpen = false;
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
    if (cachedAuthUser) {
      void saveUserProfilePreferences(updated.preferences).catch(() => {});
    }
  };

  const completeOnboarding = async (prefs: UserPreferences) => {
    const activeUsername = cachedAuthUser?.username;
    if (cachedAuthUser) {
      try {
        await completeOnboardingApi(prefs);
      } catch (e) {
        console.warn('Failed to persist onboarding completion to backend:', e);
      }
    }
    if (activeUsername && cachedAuthUser?.username !== activeUsername) {
      return;
    }
    if (cachedAuthUser) {
      cachedAuthUser = { ...cachedAuthUser, onboardingCompleted: true };
      try {
        localStorage.setItem(AUTH_KEY, JSON.stringify(cachedAuthUser));
      } catch (e) {
        console.error('Failed to persist auth', e);
      }
    }
    const updated: UserProfile = {
      ...cachedProfile,
      onboardingCompleted: true,
      preferences: prefs,
      updatedAt: new Date().toISOString(),
    };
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
    if (cachedAuthUser) {
      const request = alreadySaved ? removeUserJob(jobId) : saveUserJob(jobId);
      void request.catch(() => {});
    }
    return !alreadySaved;
  };

  const isJobSaved = (jobId: string) => {
    return profile.savedJobIds.includes(jobId);
  };

  const reportJobDead = async (jobId: string, reason: string, notes?: string): Promise<boolean> => {
    if (cachedProfile.reportedJobIds.includes(jobId)) {
      return true;
    }
    const owner = cachedAuthUser?.username;
    await reportDeadLink(jobId, reason, notes);
    if (owner !== cachedAuthUser?.username) return true;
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
