import React, { useCallback, useEffect, useState } from 'react';
import { AlertTriangle, CheckCircle2, Cpu, Database, Download, Radar } from 'lucide-react';
import { anomalyApi } from '../api/anomalyApi';
import { KpiCard } from '../components/common/KpiCard';
import { EmptyState, ErrorState, LoadingSkeleton } from '../components/common/StateViews';
import { useLocationContext } from '../context/LocationContext';
import type {
  AnomalyDetectResult,
  AnomalyHistoryRecord,
  MlModelStatusResponse,
} from '../types/api';
import { formatTimestamp } from '../utils/severity';

function isoDaysAgo(days: number): string {
  return new Date(Date.now() - days * 86400 * 1000).toISOString().slice(0, 10);
}

export const AnomalyDetectionPage: React.FC = () => {
  const { location } = useLocationContext();

  const [modelStatus, setModelStatus] = useState<MlModelStatusResponse | null>(null);
  const [scanResult, setScanResult] = useState<AnomalyDetectResult | null>(null);
  const [history, setHistory] = useState<AnomalyHistoryRecord[]>([]);
  const [verificationFilter, setVerificationFilter] = useState<'all' | 'pending' | 'verified' | 'rejected'>('pending');
  const [evidenceInput, setEvidenceInput] = useState('CPCB station cross-check / operator review');

  const [loading, setLoading] = useState(true);
  const [scanning, setScanning] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [actionMsg, setActionMsg] = useState<string | null>(null);

  const loadInitial = useCallback(
    async (signal?: AbortSignal) => {
      setLoading(true);
      setError(null);
      try {
        const [statusRes, histRes] = await Promise.all([
          anomalyApi.getModelStatus(
            {
              city: location.city ?? location.name,
              latitude: location.latitude,
              longitude: location.longitude,
            },
            signal
          ),
          anomalyApi.getHistory(
            {
              verification_status: verificationFilter === 'all' ? undefined : verificationFilter,
              city: location.city ?? location.name,
              limit: 30,
            },
            signal
          ),
        ]);
        if (!signal?.aborted) {
          setModelStatus(statusRes);
          setHistory(histRes.data ?? []);
        }
      } catch (err) {
        if ((err as Error)?.name !== 'AbortError' && !signal?.aborted) {
          setError(err instanceof Error ? err.message : 'Unable to load ML anomaly intelligence.');
        }
      } finally {
        if (!signal?.aborted) setLoading(false);
      }
    },
    [location.city, location.name, location.latitude, location.longitude, verificationFilter]
  );

  useEffect(() => {
    const ctrl = new AbortController();
    void loadInitial(ctrl.signal);
    return () => ctrl.abort();
  }, [loadInitial]);

  const handleLiveScan = async () => {
    setScanning(true);
    setError(null);
    setActionMsg(null);
    try {
      const res = await anomalyApi.detectLive({
        latitude: location.latitude,
        longitude: location.longitude,
        hours: 24,
        city: location.city ?? location.name,
      });
      setScanResult(res.data);
      setActionMsg('Completed live Isolation Forest scan (/api/v1/anomalies/live).');
      await loadInitial();
    } catch (err) {
      setError(err instanceof Error ? err.message : 'Live anomaly scan failed.');
    } finally {
      setScanning(false);
    }
  };

  const handleDbScan = async () => {
    setScanning(true);
    setError(null);
    setActionMsg(null);
    try {
      const res = await anomalyApi.detectHistoricalDb({
        latitude: location.latitude,
        longitude: location.longitude,
        city: location.city ?? location.name,
        start_date: isoDaysAgo(7),
        end_date: isoDaysAgo(0),
        data_type: 'ground_station',
        persist: true,
      });
      setScanResult(res.data);
      setActionMsg('Completed PostgreSQL historical DB anomaly scan.');
      await loadInitial();
    } catch (err) {
      setError(err instanceof Error ? err.message : 'Historical DB scan failed.');
    } finally {
      setScanning(false);
    }
  };

  const handleVerify = async (
    id: number,
    status: 'verified' | 'rejected',
    label: 'verified_pollution_event' | 'verified_sensor_malfunction' | 'normal'
  ) => {
    setActionMsg(null);
    try {
      await anomalyApi.verifyAnomaly(id, {
        verification_status: status,
        verification_label: label,
        verification_evidence: evidenceInput.trim() || 'Manual review',
        verified_by: 'airza-operator',
      });
      setActionMsg(`Updated anomaly #${id} to ${label.replace(/_/g, ' ')}.`);
      await loadInitial();
    } catch (err) {
      setError(err instanceof Error ? err.message : 'Verification update failed.');
    }
  };

  const handleExport = async () => {
    try {
      const slug = (location.city ?? location.name).toLowerCase().replace(/[^a-z0-9]+/g, '_');
      const res = await anomalyApi.exportVerified({
        city_slug: slug,
        city_name: location.city ?? location.name,
      });
      setActionMsg(`Exported ${res.exported_count} verified record(s) to evaluation CSV.`);
    } catch (err) {
      setError(err instanceof Error ? err.message : 'Export failed.');
    }
  };

  const model = modelStatus?.anomaly_model;
  const app = modelStatus?.applicability_assessment;
  const limitations = model?.evaluation_metrics?.limitations ?? [];

  if (loading && !modelStatus) {
    return (
      <div className="page-stack">
        <LoadingSkeleton rows={4} height={90} />
      </div>
    );
  }

  return (
    <div className="page-stack">
      <div className="page-header">
        <div>
          <span className="page-eyebrow">ML Anomaly Intelligence · /api/v1/anomalies &amp; /ml</span>
          <h1>Anomaly Detection — {location.name}</h1>
          <p>
            Powered by backend Isolation Forest ({model?.version ?? 'anomaly_iforest.joblib'}). No synthetic anomalies are generated locally.
          </p>
        </div>

        <div className="header-actions">
          <button
            type="button"
            className="btn btn-secondary"
            onClick={() => void handleDbScan()}
            disabled={scanning}
          >
            <Database size={14} />
            <span>Scan DB History (7d)</span>
          </button>
          <button
            type="button"
            className="btn btn-primary"
            onClick={() => void handleLiveScan()}
            disabled={scanning}
          >
            <Radar size={14} />
            <span>{scanning ? 'Scanning...' : 'Run Live ML Scan'}</span>
          </button>
        </div>
      </div>

      {/* Model Limitations & Domain Applicability Disclaimer */}
      <div className="notice-banner" role="status">
        <AlertTriangle size={16} />
        <div>
          <strong>
            Model Applicability: {app?.applicability_status?.replace(/_/g, ' ') ?? 'Unknown'} ·
            Evaluation: {model?.evaluation_metrics?.verified_evaluation_status?.replace(/_/g, ' ') ?? 'pending'}
          </strong>
          <ul>
            {app?.warnings?.map((w) => <li key={w}>{w}</li>)}
            {limitations.map((l) => <li key={l}>{l}</li>)}
          </ul>
        </div>
      </div>

      {error && <ErrorState message={error} onRetry={() => void loadInitial()} />}
      {actionMsg && <div className="inline-alert inline-alert--success">{actionMsg}</div>}

      <div className="kpi-grid">
        <KpiCard
          label="Training Geography"
          value={model?.training_geography ?? 'Ahmedabad, Gujarat'}
          subtitle={`Status: ${model?.model_status ?? 'unknown'}`}
          icon={<Cpu size={16} />}
        />
        <KpiCard
          label="Distance from Training Domain"
          value={app?.distance_from_training_center_km != null ? `${Math.round(app.distance_from_training_center_km)} km` : '—'}
          subtitle={app?.geography_validated ? 'Inside validated domain' : 'Outside Ahmedabad training domain'}
        />
        <KpiCard
          label="Latest Scan Result"
          value={scanResult ? scanResult.current_status.risk_level : 'Not Run'}
          subtitle={
            scanResult
              ? `Score: ${scanResult.current_status.anomaly_score.toFixed(3)} · ${scanResult.anomaly_count} flagged hour(s)`
              : 'Click "Run Live ML Scan" or "Scan DB History"'
          }
        />
        <KpiCard
          label="Stored PostgreSQL Anomalies"
          value={history.length}
          subtitle={`Filter: ${verificationFilter}`}
        />
      </div>

      {/* Latest Scan Output */}
      {scanResult && (
        <div className="surface-card">
          <div className="card-header-row">
            <div>
              <h3>Scan Result Breakdown</h3>
              <p className="card-sub">{scanResult.current_status.summary}</p>
            </div>
            <span className="mono-badge">
              Physical Flags: {scanResult.physical_consistency_checks?.flags_count ?? 0}
            </span>
          </div>

          <div className="chip-wrap" style={{ marginTop: 12 }}>
            {scanResult.current_status.drivers.map((d) => (
              <span key={d} className="info-chip">
                {d}
              </span>
            ))}
          </div>

          {scanResult.hourly_results.length > 0 && (
            <div className="table-wrap" style={{ marginTop: 16 }}>
              <table className="data-table">
                <thead>
                  <tr>
                    <th>Timestamp</th>
                    <th>Risk Level</th>
                    <th>Score</th>
                    <th>PM2.5</th>
                    <th>PM10</th>
                    <th>Drivers</th>
                  </tr>
                </thead>
                <tbody>
                  {scanResult.hourly_results.slice(0, 12).map((h, i) => (
                    <tr key={i}>
                      <td className="mono-cell">{h.timestamp || h.time || '—'}</td>
                      <td>
                        <span
                          className={`status-pill ${
                            h.is_anomaly ? 'status-pill--error' : h.risk_level === 'Watch' ? 'status-pill--warn' : 'status-pill--live'
                          }`}
                        >
                          {h.risk_level}
                        </span>
                      </td>
                      <td className="mono-cell">{h.anomaly_score.toFixed(4)}</td>
                      <td className="mono-cell">{h.pm25 ?? '—'}</td>
                      <td className="mono-cell">{h.pm10 ?? '—'}</td>
                      <td>{h.drivers.join('; ')}</td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
          )}
        </div>
      )}

      {/* Historical Anomaly Log & Human Verification Workflow */}
      <div className="surface-card">
        <div className="card-header-row">
          <div>
            <h3>PostgreSQL Anomaly Log &amp; Human Verification</h3>
            <p className="card-sub">
              Flagged records remain <code>pending</code> until an operator verifies or rejects them with evidence.
            </p>
          </div>
          <div className="header-actions">
            <select
              value={verificationFilter}
              onChange={(e) =>
                setVerificationFilter(e.target.value as 'all' | 'pending' | 'verified' | 'rejected')
              }
              aria-label="Filter verification status"
            >
              <option value="pending">Pending Review</option>
              <option value="verified">Verified</option>
              <option value="rejected">Rejected (False Positive)</option>
              <option value="all">All Records</option>
            </select>
            <button type="button" className="btn btn-secondary btn-sm" onClick={() => void handleExport()}>
              <Download size={13} /> Export Verified CSV
            </button>
          </div>
        </div>

        <div className="evidence-input-row">
          <label htmlFor="anomaly-evidence">Verification Evidence:</label>
          <input
            id="anomaly-evidence"
            type="text"
            value={evidenceInput}
            onChange={(e) => setEvidenceInput(e.target.value)}
            placeholder="Required reference / evidence for verified or rejected decisions..."
          />
        </div>

        {history.length === 0 ? (
          <EmptyState
            title="No stored anomaly records"
            message={`No ${verificationFilter} anomalies found in PostgreSQL for ${location.city ?? location.name}.`}
          />
        ) : (
          <div className="table-wrap" style={{ marginTop: 12 }}>
            <table className="data-table">
              <thead>
                <tr>
                  <th>ID &amp; Time</th>
                  <th>Station</th>
                  <th>Category &amp; Score</th>
                  <th>Observed (PM2.5 / PM10)</th>
                  <th>Status</th>
                  <th>Actions</th>
                </tr>
              </thead>
              <tbody>
                {history.map((rec) => (
                  <tr key={rec.id}>
                    <td>
                      <strong className="mono-cell">#{rec.id}</strong>
                      <div className="card-sub">{formatTimestamp(rec.timestamp)}</div>
                    </td>
                    <td className="mono-cell">{rec.station_id}</td>
                    <td>
                      <div>{rec.anomaly_category.replace(/_/g, ' ')}</div>
                      <small className="mono-cell">Score: {rec.anomaly_score.toFixed(4)}</small>
                    </td>
                    <td className="mono-cell">
                      {rec.observed_pollutants.pm25 ?? '—'} / {rec.observed_pollutants.pm10 ?? '—'} µg/m³
                    </td>
                    <td>
                      <span
                        className={`status-pill ${
                          rec.verification_status === 'verified'
                            ? 'status-pill--live'
                            : rec.verification_status === 'rejected'
                              ? ''
                              : 'status-pill--warn'
                        }`}
                      >
                        {rec.verification_status === 'verified' && <CheckCircle2 size={11} />}{' '}
                        {rec.verification_status}
                      </span>
                    </td>
                    <td>
                      {rec.verification_status === 'pending' ? (
                        <div className="action-btn-group">
                          <button
                            type="button"
                            className="btn btn-primary btn-sm"
                            onClick={() =>
                              void handleVerify(rec.id, 'verified', 'verified_pollution_event')
                            }
                          >
                            Pollution Event
                          </button>
                          <button
                            type="button"
                            className="btn btn-secondary btn-sm"
                            onClick={() =>
                              void handleVerify(rec.id, 'verified', 'verified_sensor_malfunction')
                            }
                          >
                            Sensor Fault
                          </button>
                          <button
                            type="button"
                            className="btn btn-secondary btn-sm"
                            onClick={() => void handleVerify(rec.id, 'rejected', 'normal')}
                          >
                            False Positive
                          </button>
                        </div>
                      ) : (
                        <span className="card-sub">{rec.verification_label || 'Reviewed'}</span>
                      )}
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        )}
      </div>
    </div>
  );
};
