import { apiRequest, buildUrl } from './client';
import type { DashboardAirQualityResponse } from '../types/api';

export const dashboardApi = {
  getUnifiedDashboard(
    params: {
      q?: string;
      location_id?: number;
      latitude?: number;
      longitude?: number;
      trend_days?: number;
      station_limit?: number;
      forecast_hours?: number;
    },
    signal?: AbortSignal
  ) {
    return apiRequest<DashboardAirQualityResponse>(
      buildUrl('/api/v1/dashboard/air-quality', {
        q: params.q,
        location_id: params.location_id,
        latitude: params.latitude,
        longitude: params.longitude,
        trend_days: params.trend_days ?? 7,
        station_limit: params.station_limit ?? 6,
        forecast_hours: params.forecast_hours ?? 24,
      }),
      { signal, timeoutMs: 25000 }
    );
  },
};
