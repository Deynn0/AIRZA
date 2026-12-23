import { apiRequest } from './client';
import type {
  IndoorSimulateData,
  IndoorSimulateRequest,
  PurifierRecommendData,
  PurifierRecommendRequest,
} from '../types/api';

export const purifierApi = {
  simulateIndoor(payload: IndoorSimulateRequest, signal?: AbortSignal) {
    return apiRequest<{ success: boolean; engine: string; data: IndoorSimulateData }>(
      '/api/v1/indoor/simulate',
      {
        method: 'POST',
        body: payload,
        signal,
      }
    );
  },

  recommendPurifiers(payload: PurifierRecommendRequest, signal?: AbortSignal) {
    return apiRequest<{ success: boolean; engine: string; data: PurifierRecommendData }>(
      '/api/v1/purifier/recommend',
      {
        method: 'POST',
        body: payload,
        signal,
      }
    );
  },
};
