import React, { createContext, useCallback, useContext, useEffect, useState } from 'react';
import { authApi } from '../api/authApi';
import { AUTH_TOKEN_STORAGE_KEY } from '../api/client';
import type { UserResponse } from '../types/api';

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
  const [user, setUser] = useState<UserResponse | null>(null);
  const [loading, setLoading] = useState<boolean>(() =>
    Boolean(localStorage.getItem(AUTH_TOKEN_STORAGE_KEY))
  );
  const [sessionExpiredNotice, setSessionExpiredNotice] = useState(false);

  const refreshUser = useCallback(async () => {
    const token = localStorage.getItem(AUTH_TOKEN_STORAGE_KEY);
    if (!token) {
      setUser(null);
      setLoading(false);
      return;
    }
    setLoading(true);
    try {
      const me = await authApi.getMe();
      setUser(me);
      setSessionExpiredNotice(false);
    } catch {
      localStorage.removeItem(AUTH_TOKEN_STORAGE_KEY);
      setUser(null);
    } finally {
      setLoading(false);
    }
  }, []);

  useEffect(() => {
    void refreshUser();
    const onExpired = () => {
      setUser(null);
      setSessionExpiredNotice(true);
    };
    window.addEventListener('airza:auth-expired', onExpired);
    return () => window.removeEventListener('airza:auth-expired', onExpired);
  }, [refreshUser]);

  const login = async (email: string, password: string) => {
    const token = await authApi.login({ email, password });
    localStorage.setItem(AUTH_TOKEN_STORAGE_KEY, token.access_token);
    const me = await authApi.getMe();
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
    } finally {
      localStorage.removeItem(AUTH_TOKEN_STORAGE_KEY);
      setUser(null);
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
