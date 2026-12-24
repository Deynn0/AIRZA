import React, { createContext, useCallback, useContext, useEffect, useState } from 'react';
import { authApi } from '../api/authApi';
import { ApiError, AUTH_TOKEN_STORAGE_KEY } from '../api/client';
import type { UserResponse } from '../types/api';

const AUTH_USER_STORAGE_KEY = 'airza_auth_user';

function readStoredUser(): UserResponse | null {
  try {
    const token = localStorage.getItem(AUTH_TOKEN_STORAGE_KEY);
    if (!token) return null;
    const raw = localStorage.getItem(AUTH_USER_STORAGE_KEY);
    if (!raw) return null;
    return JSON.parse(raw) as UserResponse;
  } catch {
    return null;
  }
}

function persistStoredUser(user: UserResponse | null): void {
  try {
    if (user) {
      localStorage.setItem(AUTH_USER_STORAGE_KEY, JSON.stringify(user));
    } else {
      localStorage.removeItem(AUTH_USER_STORAGE_KEY);
    }
  } catch {
    // ignore storage errors
  }
}

interface AuthContextValue {
  user: UserResponse | null;
  loading: boolean;
  sessionExpiredNotice: boolean;
  login: (email: string, password: string) => Promise<void>;
  register: (fullName: string, email: string, password: string) => Promise<void>;
  logout: () => Promise<void>;
  refreshUser: () => Promise<void>;
  clearExpiredNotice: () => void;
}

const AuthContext = createContext<AuthContextValue | null>(null);

export const AuthProvider: React.FC<{ children: React.ReactNode }> = ({ children }) => {
  const [user, setUser] = useState<UserResponse | null>(() => readStoredUser());
  const [loading, setLoading] = useState<boolean>(() =>
    Boolean(localStorage.getItem(AUTH_TOKEN_STORAGE_KEY) && !readStoredUser())
  );
  const [sessionExpiredNotice, setSessionExpiredNotice] = useState(false);

  const refreshUser = useCallback(async () => {
    const token = localStorage.getItem(AUTH_TOKEN_STORAGE_KEY);
    if (!token) {
      persistStoredUser(null);
      setUser(null);
      setLoading(false);
      return;
    }
    if (!readStoredUser()) {
      setLoading(true);
    }
    try {
      const me = await authApi.getMe();
      persistStoredUser(me);
      setUser(me);
      setSessionExpiredNotice(false);
    } catch (err) {
      if (err instanceof ApiError && err.status === 401) {
        localStorage.removeItem(AUTH_TOKEN_STORAGE_KEY);
        persistStoredUser(null);
        setUser(null);
      }
    } finally {
      setLoading(false);
    }
  }, []);

  useEffect(() => {
    void refreshUser();

    const onExpired = () => {
      persistStoredUser(null);
      setUser(null);
      setSessionExpiredNotice(true);
    };

    const onStorage = (e: StorageEvent) => {
      if (e.key === AUTH_TOKEN_STORAGE_KEY) {
        if (!e.newValue) {
          persistStoredUser(null);
          setUser(null);
        } else {
          void refreshUser();
        }
      }
    };

    window.addEventListener('airza:auth-expired', onExpired);
    window.addEventListener('storage', onStorage);
    return () => {
      window.removeEventListener('airza:auth-expired', onExpired);
      window.removeEventListener('storage', onStorage);
    };
  }, [refreshUser]);

  const login = async (email: string, password: string) => {
    const token = await authApi.login({ email, password });
    localStorage.setItem(AUTH_TOKEN_STORAGE_KEY, token.access_token);
    const me = await authApi.getMe();
    persistStoredUser(me);
    setUser(me);
    setSessionExpiredNotice(false);
  };

  const register = async (fullName: string, email: string, password: string) => {
    await authApi.register({ full_name: fullName, email, password });
    await login(email, password);
  };

  const logout = async () => {
    try {
      if (localStorage.getItem(AUTH_TOKEN_STORAGE_KEY)) {
        await authApi.logout();
      }
    } catch {
      // Clear local session even if server logout request fails
    } finally {
      localStorage.removeItem(AUTH_TOKEN_STORAGE_KEY);
      persistStoredUser(null);
      setUser(null);
      setSessionExpiredNotice(false);
    }
  };

  return (
    <AuthContext.Provider
      value={{
        user,
        loading,
        sessionExpiredNotice,
        login,
        register,
        logout,
        refreshUser,
        clearExpiredNotice: () => setSessionExpiredNotice(false),
      }}
    >
      {children}
    </AuthContext.Provider>
  );
};

export function useAuth() {
  const ctx = useContext(AuthContext);
  if (!ctx) throw new Error('useAuth must be used inside AuthProvider');
  return ctx;
}
