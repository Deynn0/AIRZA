import React, { useCallback, useEffect, useState } from 'react';
import { Award, TrendingDown, Wind } from 'lucide-react';
import { apiRequest } from '../api/client';
import { KpiCard } from '../components/common/KpiCard';
import { ErrorState, LoadingSkeleton } from '../components/common/StateViews';

interface PollutantImpactOut {
  pollutant: string;
  baseline_exposure: number;
  actual_exposure: number;
  exposure_reduced: number;
  reduction_percentage: number;
  impact_status: string;
}

interface CumulativeImpactOut {
  total_exposure_reduction: number;
  average_daily_reduction: number;
  days_tracked: number;
}

interface ImpactScoreOut {
  impact_score: number;
  category: string;
}

interface ImpactEvaluateResponse {
  pm25_impact: PollutantImpactOut;
  pm10_impact: PollutantImpactOut;
  cumulative_impact: CumulativeImpactOut;
  impact_score: ImpactScoreOut;
}

export const ImpactTrackerPage: React.FC = () => {
  const [baselinePm25, setBaselinePm25] = useState<number>(120);
  const [actualPm25, setActualPm25] = useState<number>(35);
  const [baselinePm10, setBaselinePm10] = useState<number>(180);
  const [actualPm10, setActualPm10] = useState<number>(60);
  const [trackedDays, setTrackedDays] = useState<number>(7);

  const [result, setResult] = useState<ImpactEvaluateResponse | null>(null);
  const [loading, setLoading] = useState<boolean>(false);
  const [error, setError] = useState<string | null>(null);

  const evaluateImpact = useCallback(async () => {
    setLoading(true);
    setError(null);
    const dailyReduction = Math.max(0, baselinePm25 - actualPm25);
    const dailyReductions = Array.from({ length: Math.max(1, trackedDays) }, () => dailyReduction);

    try {
      const res = await apiRequest<ImpactEvaluateResponse>('/api/v1/impact/evaluate', {
        method: 'POST',
        body: {
          baseline_pm25: baselinePm25,
          actual_pm25: actualPm25,
          baseline_pm10: baselinePm10,
          actual_pm10: actualPm10,
          daily_reductions: dailyReductions,
        },
      });
      setResult(res);
    } catch (err) {
      setError(err instanceof Error ? err.message : 'Failed to evaluate exposure impact.');
    } finally {
      setLoading(false);
    }
  }, [baselinePm25, actualPm25, baselinePm10, actualPm10, trackedDays]);

  useEffect(() => {
    void evaluateImpact();
  }, [evaluateImpact]);

  return (
    <div className="page-stack">
      <div className="page-header">
        <div>
          <h1>Personal Impact Tracker</h1>
          <p className="page-subtitle">
            Quantify daily and cumulative PM2.5/PM10 exposure reduction from purifiers, masks, and cleaner routes.
          </p>
        </div>
      </div>

      {error && <ErrorState message={error} onRetry={() => void evaluateImpact()} />}

      <div className="two-col-grid">
        <div className="surface-card">
          <h3>Baseline vs. Protected Exposure</h3>
          <div style={{ marginTop: 14, display: 'grid', gap: 12 }}>
            <label className="field-label">
              <span>Baseline Outdoor PM2.5 (µg/m³)</span>
              <input
                type="number"
                className="text-input"
                min={0}
                max={2000}
                value={baselinePm25}
                onChange={(e) => setBaselinePm25(Math.max(0, Number(e.target.value) || 0))}
              />
            </label>

            <label className="field-label">
              <span>Actual Protected PM2.5 (µg/m³)</span>
              <input
                type="number"
                className="text-input"
                min={0}
                max={2000}
                value={actualPm25}
                onChange={(e) => setActualPm25(Math.max(0, Number(e.target.value) || 0))}
              />
            </label>

            <label className="field-label">
              <span>Baseline Outdoor PM10 (µg/m³)</span>
              <input
                type="number"
                className="text-input"
                min={0}
                max={3000}
                value={baselinePm10}
                onChange={(e) => setBaselinePm10(Math.max(0, Number(e.target.value) || 0))}
              />
            </label>

            <label className="field-label">
              <span>Actual Protected PM10 (µg/m³)</span>
              <input
                type="number"
                className="text-input"
                min={0}
                max={3000}
                value={actualPm10}
                onChange={(e) => setActualPm10(Math.max(0, Number(e.target.value) || 0))}
              />
            </label>

            <label className="field-label">
              <span>Tracked Days: {trackedDays} days</span>
              <input
                type="range"
                min={1}
                max={30}
                value={trackedDays}
                onChange={(e) => setTrackedDays(Number(e.target.value))}
              />
            </label>
          </div>
        </div>

        <div className="surface-card">
          <h3>Impact Evaluation</h3>
          {loading && !result ? (
            <LoadingSkeleton rows={3} height={70} />
          ) : result ? (
            <div style={{ marginTop: 14, display: 'grid', gap: 14 }}>
              <div className="kpi-grid" style={{ gridTemplateColumns: 'repeat(2, minmax(0, 1fr))' }}>
                <KpiCard
                  label="Impact Score"
                  value={result.impact_score.impact_score}
                  unit="%"
                  subtitle={`Category: ${result.impact_score.category}`}
                  icon={<Award size={16} />}
                />
                <KpiCard
                  label="PM2.5 Reduction"
                  value={`${result.pm25_impact.reduction_percentage.toFixed(1)}%`}
                  subtitle={`${result.pm25_impact.exposure_reduced.toFixed(1)} µg/m³ avoided`}
                  icon={<TrendingDown size={16} />}
                />
                <KpiCard
                  label="Cumulative PM2.5 Avoided"
                  value={result.cumulative_impact.total_exposure_reduction.toFixed(1)}
                  unit="µg/m³"
                  subtitle={`Over ${result.cumulative_impact.days_tracked} days`}
                  icon={<Wind size={16} />}
                />
                <KpiCard
                  label="PM10 Reduction"
                  value={`${result.pm10_impact.reduction_percentage.toFixed(1)}%`}
                  subtitle={`${result.pm10_impact.exposure_reduced.toFixed(1)} µg/m³ avoided`}
                  icon={<TrendingDown size={16} />}
                />
              </div>
            </div>
          ) : null}
        </div>
      </div>
    </div>
  );
};
