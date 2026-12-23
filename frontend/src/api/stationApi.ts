import { apiRequest, buildUrl } from './client';
import type { NearbyStationsResponse } from '../types/api';

export const stationApi = {
  getNearby(
    params: {
      latitude: number;
      longitude: number;
      radius_km?: number;
      limit?: number;
      include_latest?: boolean;
    },
    signal?: AbortSignal
  ) {
    return apiRequest<NearbyStationsResponse>(
      buildUrl('/api/v1/location/nearby-stations', {
        latitude: params.latitude,
        longitude: params.longitude,
        radius_km: params.radius_km ?? 25,
        limit: params.limit ?? 15,
        include_latest: params.include_latest ?? true,
      }),
      { signal, timeoutMs: 25000 }
    );
  },
};
