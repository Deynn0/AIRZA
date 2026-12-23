import { apiRequest, buildUrl } from './client';
import type { CurrentAirQualityResponse } from '../types/api';

export const airQualityApi = {
  getCurrent(
    params: {
      latitude?: number;
      longitude?: number;
      city?: string;
      country_code?: string;
      location_id?: number;
      station_id?: string;
    },
    signal?: AbortSignal
  ) {
    return apiRequest<CurrentAirQualityResponse>(
      buildUrl('/api/v1/air-quality/current', {
        latitude: params.latitude,
        longitude: params.longitude,
        city: params.city,
        country_code: params.country_code ?? 'IN',
        location_id: params.location_id,
        station_id: params.station_id,
      }),
      { signal, timeoutMs: 25000 }
    );
  },

  healthCheck(signal?: AbortSignal) {
    return apiRequest<{ status: string }>('/health', { signal, timeoutMs: 5000 });
  },
};
