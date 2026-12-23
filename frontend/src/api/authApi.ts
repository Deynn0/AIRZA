import { apiRequest } from './client';
import type { TokenResponse, UserResponse } from '../types/api';

export const authApi = {
  register(payload: { email: string; full_name: string; password: string }) {
    return apiRequest<UserResponse>('/api/v1/auth/register', {
      method: 'POST',
      body: payload,
    });
  },

  login(payload: { email: string; password: string }) {
    return apiRequest<TokenResponse>('/api/v1/auth/login', {
      method: 'POST',
      body: payload,
    });
  },

  getMe(signal?: AbortSignal) {
    return apiRequest<UserResponse>('/api/v1/auth/me', {
      auth: true,
      signal,
    });
  },

  logout() {
    return apiRequest<{ message: string }>('/api/v1/auth/logout', {
      method: 'POST',
      auth: true,
    });
  },
};
