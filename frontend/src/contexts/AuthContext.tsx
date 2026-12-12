import {
  createContext,
  useCallback,
  useContext,
  useEffect,
  useMemo,
  useState,
  type ReactNode,
} from 'react';

import { setInMemoryAccessToken } from '@/services/apiClient';
import { authApi, type AuthUser } from '@/services/platformService';

interface AuthContextValue {
  user: AuthUser | null;
  accessToken: string | null;
  isAuthenticated: boolean;
  isAdmin: boolean;
  isInitializing: boolean;
  login: (identifier: string, password: string) => Promise<void>;
  register: (payload: {
    username: string;
    email: string;
    password: string;
    full_name?: string;
  }) => Promise<void>;
  logout: (allSessions?: boolean) => Promise<void>;
  refreshAuth: () => Promise<boolean>;
  setUser: (user: AuthUser) => void;
}

const AuthContext = createContext<AuthContextValue | null>(null);

export function AuthProvider({ children }: { children: ReactNode }) {
  const [user, setUser] = useState<AuthUser | null>(null);
  const [accessToken, setAccessToken] = useState<string | null>(null);
  const [isInitializing, setIsInitializing] = useState(true);

  const applyTokenState = useCallback(
    (token: string | null, nextUser: AuthUser | null) => {
      setInMemoryAccessToken(token);
      setAccessToken(token);
      setUser(nextUser);
    },
    []
  );

  const refreshAuth = useCallback(async (): Promise<boolean> => {
    try {
      const res = await authApi.refresh();
      applyTokenState(res.access_token, res.user);
      return true;
    } catch {
      applyTokenState(null, null);
      return false;
    }
  }, [applyTokenState]);

  useEffect(() => {
    let active = true;
    // Restore session silently only if HttpOnly refresh + CSRF cookies exist
    const hasCsrfCookie =
      typeof document !== 'undefined' &&
      document.cookie.includes('nextrace_csrf_token=');

    if (!hasCsrfCookie) {
      setIsInitializing(false);
      return undefined;
    }

    authApi
      .refresh()
      .then((res) => {
        if (active) {
          applyTokenState(res.access_token, res.user);
        }
      })
      .catch(() => {
        if (active) {
          applyTokenState(null, null);
        }
      })
      .finally(() => {
        if (active) {
          setIsInitializing(false);
        }
      });

    return () => {
      active = false;
    };
  }, [applyTokenState]);

  const login = useCallback(
    async (identifier: string, password: string) => {
      const res = await authApi.login({ identifier, password });
      applyTokenState(res.access_token, res.user);
    },
    [applyTokenState]
  );

  const register = useCallback(
    async (payload: {
      username: string;
      email: string;
      password: string;
      full_name?: string;
    }) => {
      await authApi.register(payload);
    },
    []
  );

  const logout = useCallback(
    async (allSessions = false) => {
      try {
        await authApi.logout(allSessions);
      } finally {
        applyTokenState(null, null);
      }
    },
    [applyTokenState]
  );

  const value = useMemo<AuthContextValue>(
    () => ({
      user,
      accessToken,
      isAuthenticated: Boolean(user && accessToken),
      isAdmin: Boolean(user?.roles.includes('ADMIN')),
      isInitializing,
      login,
      register,
      logout,
      refreshAuth,
      setUser,
    }),
    [
      accessToken,
      isInitializing,
      login,
      logout,
      refreshAuth,
      register,
      user,
    ]
  );

  return <AuthContext.Provider value={value}>{children}</AuthContext.Provider>;
}

export function useAuth(): AuthContextValue {
  const ctx = useContext(AuthContext);
  if (!ctx) {
    throw new Error('useAuth must be used inside AuthProvider.');
  }
  return ctx;
}

