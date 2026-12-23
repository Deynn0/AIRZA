import { apiRequest, buildUrl } from './client';
import type {
  AnomalyDetectResult,
  AnomalyHistoryRecord,
  MlModelStatusResponse,
} from '../types/api';

export const anomalyApi = {
  getModelStatus(
    params: {
      city?: string;
      latitude?: number;
      longitude?: number;
      location_id?: number;
      pollutants?: string[];
    },
    signal?: AbortSignal
  ) {
    return apiRequest<MlModelStatusResponse>(
      buildUrl('/api/v1/ml/model-status', {
        city: params.city,
        latitude: params.latitude,
        longitude: params.longitude,
        location_id: params.location_id,
        pollutants: params.pollutants?.join(','),
      }),
      { signal }
    );
  },

  detectLive(
    params: { latitude: number; longitude: number; hours?: number; city?: string },
    signal?: AbortSignal
  ) {
    return apiRequest<{ success: boolean; data: AnomalyDetectResult }>(
      buildUrl('/api/v1/anomalies/live', {
        latitude: params.latitude,
        longitude: params.longitude,
        hours: params.hours ?? 24,
        city: params.city,
      }),
      { signal, timeoutMs: 25000 }
    );
  },

  detectHistoricalDb(
    payload: {
      location_id?: number;
      latitude?: number;
      longitude?: number;
      city?: string;
      station_id?: number;
      start_date: string;
      end_date: string;
      data_type?: 'ground_station' | 'gridded_modelled';
      persist?: boolean;
    },
    signal?: AbortSignal
  ) {
    return apiRequest<{ success: boolean; data: AnomalyDetectResult }>('/api/v1/anomalies/detect', {
      method: 'POST',
      body: {
        use_historical_db: true,
        persist: payload.persist ?? true,
        location_id: payload.location_id,
        latitude: payload.latitude,
        longitude: payload.longitude,
        city: payload.city,
        station_id: payload.station_id,
        start_date: payload.start_date,
        end_date: payload.end_date,
        data_type: payload.data_type ?? 'ground_station',
      },
      signal,
      timeoutMs: 25000,
    });
  },

  getHistory(
    params: {
      verification_status?: 'pending' | 'verified' | 'rejected';
      city?: string;
      station_id?: string;
      anomaly_category?: string;
      limit?: number;
    },
    signal?: AbortSignal
  ) {
    return apiRequest<{ success: boolean; source: string; count: number; data: AnomalyHistoryRecord[] }>(
      buildUrl('/api/v1/anomalies/history', {
        verification_status: params.verification_status,
        city: params.city,
        station_id: params.station_id,
        anomaly_category: params.anomaly_category,
        limit: params.limit ?? 50,
      }),
      { signal }
    );
  },

  verifyAnomaly(
    anomalyId: number,
    payload: {
      verification_status: 'verified' | 'rejected' | 'pending';
      verification_label:
        | 'verified_pollution_event'
        | 'verified_sensor_malfunction'
        | 'normal'
        | 'unknown';
      verification_evidence?: string;
      verification_notes?: string;
      verified_by?: string;
    }
  ) {
    return apiRequest<{ success: boolean; anomaly: AnomalyHistoryRecord }>(
      `/api/v1/anomalies/${anomalyId}/verify`,
      {
        method: 'PATCH',
        body: payload,
      }
    );
  },

  exportVerified(params: { city_slug: string; city_name?: string }) {
    return apiRequest<{ success: boolean; exported_count: number }>(
      buildUrl('/api/v1/anomalies/export-verified', {
        city_slug: params.city_slug,
        city_name: params.city_name,
      }),
      { method: 'POST' }
    );
  },
};
