import { apiRequest, buildUrl } from './client';
import type {
  DataAvailabilityResponse,
  EnsureDataResponse,
  HistoricalAirQualityResponse,
  HistoricalWeatherResponse,
  IngestionJobResponse,
} from '../types/api';

export const historicalApi = {
  inspectAvailability(
    params: {
      location_id?: number;
      latitude?: number;
      longitude?: number;
      start_date: string;
      end_date: string;
      pollutants?: string[];
      preferred_source?: string;
      data_type?: 'ground_station' | 'gridded_modelled' | 'forecast';
      cache_policy?: 'historical' | 'current' | 'forecast';
    },
    signal?: AbortSignal
  ) {
    return apiRequest<DataAvailabilityResponse>(
      buildUrl('/api/v1/data-availability', {
        location_id: params.location_id,
        latitude: params.latitude,
        longitude: params.longitude,
        start_date: params.start_date,
        end_date: params.end_date,
        pollutants: params.pollutants?.join(','),
        preferred_source: params.preferred_source,
        data_type: params.data_type ?? 'ground_station',
        cache_policy: params.cache_policy ?? 'historical',
      }),
      { signal }
    );
  },

  ensureAvailability(
    payload: {
      location_id?: number;
      latitude?: number;
      longitude?: number;
      location_name?: string;
      city?: string;
      state?: string;
      start_date: string;
      end_date: string;
      pollutants?: string[];
      preferred_source?: string;
      data_type?: 'ground_station' | 'gridded_modelled';
      run_in_background?: boolean;
    },
    signal?: AbortSignal
  ) {
    return apiRequest<EnsureDataResponse>('/api/v1/data-availability/ensure', {
      method: 'POST',
      body: payload,
      signal,
      timeoutMs: 30000,
    });
  },

  getAirQualityHistory(
    params: {
      location_id?: number;
      latitude?: number;
      longitude?: number;
      start_date: string;
      end_date: string;
      pollutants?: string[];
      station_id?: number;
      preferred_source?: string;
      data_type?: 'ground_station' | 'gridded_modelled';
      aggregation?: 'raw' | 'hourly' | 'daily';
      ensure_fresh?: boolean;
      page?: number;
      page_size?: number;
    },
    signal?: AbortSignal
  ) {
    return apiRequest<HistoricalAirQualityResponse>(
      buildUrl('/api/v1/air-quality/history', {
        location_id: params.location_id,
        latitude: params.latitude,
        longitude: params.longitude,
        start_date: params.start_date,
        end_date: params.end_date,
        pollutants: params.pollutants?.join(','),
        station_id: params.station_id,
        preferred_source: params.preferred_source,
        data_type: params.data_type ?? 'ground_station',
        aggregation: params.aggregation ?? 'hourly',
        ensure_fresh: params.ensure_fresh ?? false,
        page: params.page ?? 1,
        page_size: params.page_size ?? 200,
      }),
      { signal, timeoutMs: 25000 }
    );
  },

  getWeatherHistory(
    params: {
      location_id?: number;
      latitude?: number;
      longitude?: number;
      start_date: string;
      end_date: string;
      aggregation?: 'hourly' | 'daily';
      ensure_fresh?: boolean;
      page?: number;
      page_size?: number;
    },
    signal?: AbortSignal
  ) {
    return apiRequest<HistoricalWeatherResponse>(
      buildUrl('/api/v1/weather/history', {
        location_id: params.location_id,
        latitude: params.latitude,
        longitude: params.longitude,
        start_date: params.start_date,
        end_date: params.end_date,
        aggregation: params.aggregation ?? 'daily',
        ensure_fresh: params.ensure_fresh ?? false,
        page: params.page ?? 1,
        page_size: params.page_size ?? 200,
      }),
      { signal, timeoutMs: 25000 }
    );
  },

  startIngestion(
    payload: {
      location_id?: number;
      latitude?: number;
      longitude?: number;
      location_name?: string;
      city?: string;
      state?: string;
      start_date: string;
      end_date: string;
      pollutants?: string[];
      sources?: string[];
      radius_km?: number;
      max_stations?: number;
      run_in_background?: boolean;
    },
    signal?: AbortSignal
  ) {
    return apiRequest<IngestionJobResponse>('/api/v1/ingestion/historical', {
      method: 'POST',
      body: payload,
      signal,
      timeoutMs: 30000,
    });
  },

  getIngestionJob(jobId: string, signal?: AbortSignal) {
    return apiRequest<IngestionJobResponse>(`/api/v1/ingestion/${encodeURIComponent(jobId)}`, {
      signal,
    });
  },

  resumeIngestionJob(jobId: string, runInBackground = false, signal?: AbortSignal) {
    return apiRequest<IngestionJobResponse>(
      buildUrl(`/api/v1/ingestion/jobs/${encodeURIComponent(jobId)}/resume`, {
        run_in_background: runInBackground,
      }),
      { method: 'POST', signal, timeoutMs: 30000 }
    );
  },
};
