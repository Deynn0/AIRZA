import React, { useCallback, useEffect, useState } from 'react';
import { Activity, Shield, Timer, Wind } from 'lucide-react';
import { airQualityApi } from '../api/airQualityApi';
import { apiRequest } from '../api/client';
import { KpiCard } from '../components/common/KpiCard';
import { ErrorState, LoadingSkeleton } from '../components/common/StateViews';
import { useLocationContext } from '../context/LocationContext';

type ActivityLevel =
  | 'resting'
  | 'light'
  | 'moderate'
  | 'vigorous'
  | 'walking'
  | 'exercising'
  | 'sports'
  | 'other';

interface PollutantExposureOut {
  pollutant: string;
  concentration: number;
  duration_minutes: number;
  concentration_time_exposure: number;
  inhaled_mass_mg: number | null;
}

interface ExposureCalculateResponse {
  success: boolean;
  engine: string;
  activity_level: string;
  effective_inhalation_rate_m3_per_hour: number;
  mask_efficiency: number;
  who_24h_pm25_guideline_ratio: number;
  exposure_band: string;
  pm25: PollutantExposureOut;
  pm10: PollutantExposureOut;
}

const ACTIVITY_OPTIONS: Array<{ value: ActivityLevel; label: string }> = [
  { value: 'resting', label: 'Resting (0.45 m³/h)' },
  { value: 'light', label: 'Light / Indoor (0.75 m³/h)' },
  { value: 'walking', label: 'Walking (1.20 m³/h)' },
  { value: 'moderate', label: 'Moderate Activity (1.50 m³/h)' },
  { value: 'exercising', label: 'Exercising (2.10 m³/h)' },
  { value: 'vigorous', label: 'Vigorous / Sports (2.70 m³/h)' },
];

export const PersonalExposurePage: React.FC = () => {
  const { location } = useLocationContext();

  const [pm25, setPm25] = useState<number>(65);
  const [pm10, setPm10] = useState<number>(110);
  const [durationMinutes, setDurationMinutes] = useState<number>(60);
  const [activityLevel, setActivityLevel] = useState<ActivityLevel>('walking');
  const [maskEfficiency, setMaskEfficiency] = useState<number>(0);

  const [result, setResult] = useState<ExposureCalculateResponse | null>(null);
  const [loading, setLoading] = useState<boolean>(false);
  const [error, setError] = useState<string | null>(null);

  useEffect(() => {
    let cancelled = false;
    airQualityApi
      .getCurrent({
        latitude: location.latitude,
        longitude: location.longitude,
        city: location.city ?? location.name,
      })
      .then((res) => {
        if (cancelled) return;
        if (typeof res.pollutants?.pm25 === 'number') {
          setPm25(Math.round(res.pollutants.pm25));
        }
        if (typeof res.pollutants?.pm10 === 'number') {
          setPm10(Math.round(res.pollutants.pm10));
        }
      })
      .catch(() => undefined);
    return () => {
      cancelled = true;
    };
  }, [location.latitude, location.longitude, location.city, location.name]);

  const calculateExposure = useCallback(async () => {
    setLoading(true);
    setError(null);
    try {
      const res = await apiRequest<ExposureCalculateResponse>('/api/v1/exposure/calculate', {
        method: 'POST',
        body: {
          pm25,
          pm10,
          duration_minutes: durationMinutes,
          activity_level: activityLevel,
          mask_efficiency: maskEfficiency,
        },
      });
      setResult(res);
    } catch (err) {
      setError(err instanceof Error ? err.message : 'Failed to calculate personal exposure.');
    } finally {
      setLoading(false);
    }
  }, [pm25, pm10, durationMinutes, activityLevel, maskEfficiency]);

  useEffect(() => {
    void calculateExposure();
  }, [calculateExposure]);

  return (
    <div className="page-stack">
      <div className="page-header">
        <div>
          <h1>Personal Exposure Analysis</h1>
          <p className="page-subtitle">
            Estimate inhaled PM2.5 &amp; PM10 dose using activity inhalation rate, duration, and mask filtration.
          </p>
        </div>
      </div>

      {error && <ErrorState message={error} onRetry={() => void calculateExposure()} />}

      <div className="two-col-grid">
        <div className="surface-card">
          <h3>Exposure Parameters</h3>
          <div className="form-grid" style={{ marginTop: 14, display: 'grid', gap: 14 }}>
            <label className="field-label">
              <span>Ambient PM2.5 (µg/m³)</span>
              <input
                type="number"
                className="text-input"
                min={0}
                max={2000}
                value={pm25}
                onChange={(e) => setPm25(Math.max(0, Number(e.target.value) || 0))}
              />
            </label>

            <label className="field-label">
              <span>Ambient PM10 (µg/m³)</span>
              <input
                type="number"
                className="text-input"
                min={0}
                max={3000}
                value={pm10}
                onChange={(e) => setPm10(Math.max(0, Number(e.target.value) || 0))}
              />
            </label>

            <label className="field-label">
              <span>Exposure Duration (minutes): {durationMinutes} min</span>
              <input
                type="range"
                min={5}
                max={480}
                step={5}
                value={durationMinutes}
                onChange={(e) => setDurationMinutes(Number(e.target.value))}
              />
            </label>

            <label className="field-label">
              <span>Activity Level</span>
              <select
                className="text-input"
                value={activityLevel}
                onChange={(e) => setActivityLevel(e.target.value as ActivityLevel)}
              >
                {ACTIVITY_OPTIONS.map((opt) => (
                  <option key={opt.value} value={opt.value}>
                    {opt.label}
                  </option>
                ))}
              </select>
            </label>

            <label className="field-label">
              <span>Mask Filtration Efficiency</span>
              <select
                className="text-input"
                value={maskEfficiency}
                onChange={(e) => setMaskEfficiency(Number(e.target.value))}
              >
                <option value={0}>No mask (0%)</option>
                <option value={0.5}>Cloth / Surgical mask (~50%)</option>
                <option value={0.8}>KN95 / FFP2 (~80%)</option>
                <option value={0.95}>Well-fitted N95 / FFP3 (95%)</option>
              </select>
            </label>
          </div>
        </div>

        <div className="surface-card">
          <h3>Calculated Dose Summary</h3>
          {loading && !result ? (
            <LoadingSkeleton rows={3} height={70} />
          ) : result ? (
            <div style={{ marginTop: 14, display: 'grid', gap: 14 }}>
              <div className="kpi-grid" style={{ gridTemplateColumns: 'repeat(2, minmax(0, 1fr))' }}>
                <KpiCard
                  label="Exposure Band"
                  value={result.exposure_band}
                  subtitle={`WHO 24h ratio: ${(result.who_24h_pm25_guideline_ratio * 100).toFixed(1)}%`}
                  icon={<Shield size={16} />}
                />
                <KpiCard
                  label="Inhalation Rate"
                  value={result.effective_inhalation_rate_m3_per_hour}
                  unit="m³/h"
                  subtitle={`Activity: ${result.activity_level}`}
                  icon={<Activity size={16} />}
                />
                <KpiCard
                  label="PM2.5 Inhaled Mass"
                  value={result.pm25.inhaled_mass_mg ?? '—'}
                  unit="mg"
                  subtitle={`Dose: ${result.pm25.concentration_time_exposure.toFixed(1)} µg·h/m³`}
                  icon={<Wind size={16} />}
                />
                <KpiCard
                  label="PM10 Inhaled Mass"
                  value={result.pm10.inhaled_mass_mg ?? '—'}
                  unit="mg"
                  subtitle={`Duration: ${result.pm10.duration_minutes} min`}
                  icon={<Timer size={16} />}
                />
              </div>
            </div>
          ) : null}
        </div>
      </div>
    </div>
  );
};
