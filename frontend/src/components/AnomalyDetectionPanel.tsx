import React from 'react';
import { Activity, AlertTriangle, CheckCircle2, Sparkles, RotateCcw } from 'lucide-react';
import type { AnomalyReport } from '../lib/airQualityApi';

interface AnomalyDetectionPanelProps {
  city: string;
  report: AnomalyReport | null;
  loading: boolean;
  spikeSimulated: boolean;
  onToggleSpike: () => void;
  applicabilityStatus?: string;
  applicabilityWarnings?: string[];
}

export const AnomalyDetectionPanel: React.FC<AnomalyDetectionPanelProps> = ({
  city,
  report,
  loading,
  spikeSimulated,
  onToggleSpike,
  applicabilityStatus,
  applicabilityWarnings,
}) => {
  const status = report?.current_status;
  const risk = status?.risk_level ?? 'Normal';

  const badgeClass =
    risk === 'Anomaly'
      ? 'is-anomaly'
      : risk === 'Watch'
        ? 'is-watch'
        : 'is-normal';

  const StatusIcon =
    risk === 'Anomaly'
      ? AlertTriangle
      : risk === 'Watch'
        ? Activity
        : CheckCircle2;

  return (
    <div className="anomaly-panel" aria-label="Isolation Forest anomaly detection">
      <div className="anomaly-panel__top">
        <div>
          <p className="eyebrow-line">
            ISOLATION FOREST ANOMALY DETECTION · {city.toUpperCase()}
          </p>
          <h3 className="anomaly-panel__title">
            {status?.is_anomaly
              ? 'Unusual pollution spike detected'
              : risk === 'Watch'
                ? 'Elevated watch pattern detected'
                : 'Normal diurnal air pattern'}
          </h3>
        </div>

        <div className="anomaly-panel__actions">
          <button
            type="button"
            className={`anomaly-test-btn ${spikeSimulated ? 'is-active' : ''}`}
            onClick={onToggleSpike}
            disabled={loading}
          >
            {spikeSimulated ? <RotateCcw size={13} /> : <Sparkles size={13} />}
            <span>{spikeSimulated ? 'Reset to Live' : 'Test Spike Anomaly'}</span>
          </button>

          <span className={`anomaly-badge ${badgeClass}`}>
            <StatusIcon size={13} />
            <span>{loading ? 'Scanning...' : risk}</span>
          </span>
        </div>
      </div>

      <div className="anomaly-metrics-row">
        <div className="anomaly-stat">
          <span className="anomaly-stat__label">IForest Score</span>
          <strong className="anomaly-stat__val">
            {status ? status.anomaly_score.toFixed(3) : '—'}
          </strong>
        </div>
        <div className="anomaly-stat">
          <span className="anomaly-stat__label">24h Anomalous Hours</span>
          <strong className="anomaly-stat__val">
            {report ? `${report.anomaly_count} / ${report.hourly_results.length}` : '—'}
          </strong>
        </div>
        <div className="anomaly-stat">
          <span className="anomaly-stat__label">Peak Risk Hour</span>
          <strong className="anomaly-stat__val">
            {report?.peak_anomaly
              ? `${report.peak_anomaly.time} (${report.peak_anomaly.pm25} µg/m³)`
              : '—'}
          </strong>
        </div>
        <div className="anomaly-stat">
          <span className="anomaly-stat__label">Model</span>
          <strong className="anomaly-stat__val">
            {report?.engineSource === 'backend-iforest'
              ? `${report.model_info?.algorithm ?? 'IsolationForest'} (${report.model_info?.n_estimators ?? 200} trees)`
              : 'Baseline Fallback'}
          </strong>
        </div>
      </div>

      {status && (
        <div className="anomaly-drivers">
          <span className="anomaly-drivers__summary">{status.summary}</span>
          <div className="anomaly-driver-chips">
            {status.drivers.map((driver) => (
              <span key={driver} className="anomaly-driver-chip">
                {driver}
              </span>
            ))}
          </div>
          {applicabilityStatus && (
            <p className="anomaly-applicability-note">
              Model Applicability: <strong>{applicabilityStatus.replace(/_/g, ' ')}</strong>
              {applicabilityWarnings && applicabilityWarnings.length > 0
                ? ` — ${applicabilityWarnings[0]}`
                : ''}
            </p>
          )}
        </div>
      )}
    </div>
  );
};
