import { createContext, useCallback, useContext, useEffect, useMemo, useState, type ReactNode } from 'react';

import { ApiError, onSessionChange, restoreSession, setSession } from '@/api/client';
import { api } from '@/api/endpoints';
import type { Profile } from '@/api/types';
import { getDeviceInfo } from '@/device';
import { registerPushToken, unregisterPushToken } from '@/push';

type AuthStatus = 'loading' | 'signedOut' | 'signedIn';

type AuthContextValue = {
  status: AuthStatus;
  profile: Profile | null;
  signIn: (phone: string, password: string) => Promise<void>;
  signOut: () => Promise<void>;
  reloadProfile: () => Promise<Profile | null>;
};

const AuthContext = createContext<AuthContextValue | null>(null);

export function AuthProvider({ children }: { children: ReactNode }) {
  const [status, setStatus] = useState<AuthStatus>('loading');
  const [profile, setProfile] = useState<Profile | null>(null);

  useEffect(() => {
    const unsubscribe = onSessionChange((signedIn) => {
      if (!signedIn) {
        setProfile(null);
        setStatus('signedOut');
      }
    });
    let cancelled = false;
    (async () => {
      if (!(await restoreSession().catch(() => false))) {
        if (!cancelled) setStatus('signedOut');
        return;
      }
      try {
        const loaded = await api.me();
        if (!cancelled) {
          setProfile(loaded);
          setStatus('signedIn');
        }
      } catch (error) {
        if (cancelled) return;
        if (error instanceof ApiError && error.status === 401) {
          setStatus('signedOut');
        } else {
          setStatus('signedIn');
        }
      }
    })();
    return () => {
      cancelled = true;
      unsubscribe();
    };
  }, []);

  const profileId = profile?.id ?? null;

  useEffect(() => {
    if (status === 'signedIn' && profileId) {
      void registerPushToken();
    }
  }, [status, profileId]);

  const signIn = useCallback(async (phone: string, password: string) => {
    const tokens = await api.login(phone, password, await getDeviceInfo());
    await setSession(tokens);
    setProfile(await api.me().catch(() => null));
    setStatus('signedIn');
  }, []);

  const signOut = useCallback(async () => {
    await unregisterPushToken();
    await api.logout().catch(() => undefined);
    try {
      await setSession(null);
    } finally {
      setProfile(null);
      setStatus('signedOut');
    }
  }, []);

  const reloadProfile = useCallback(async () => {
    try {
      const loaded = await api.me();
      setProfile(loaded);
      return loaded;
    } catch {
      return null;
    }
  }, []);

  const value = useMemo(
    () => ({ status, profile, signIn, signOut, reloadProfile }),
    [status, profile, signIn, signOut, reloadProfile],
  );

  return <AuthContext.Provider value={value}>{children}</AuthContext.Provider>;
}

export function useAuth(): AuthContextValue {
  const context = useContext(AuthContext);
  if (!context) {
    throw new Error('useAuth must be used inside AuthProvider');
  }
  return context;
}
