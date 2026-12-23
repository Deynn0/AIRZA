import React from 'react';
import { AlertTriangle, Database, Info, RefreshCw } from 'lucide-react';
import type { UnavailableFeatureSpec } from '../../api/unavailableFeatures';

export const LoadingSkeleton: React.FC<{ rows?: number; height?: number }> = ({
  rows = 3,
  height = 72,
}) => (
  <div className="skeleton-stack" aria-busy="true" aria-label="Loading data">
    {Array.from({ length: rows }).map((_, i) => (
      <div key={i} className="skeleton-block" style={{ height }} />
    ))}
  </div>
);

export const ErrorState: React.FC<{
  title?: string;
  message: string;
  onRetry?: () => void;
}> = ({ title = 'Unable to load data', message, onRetry }) => (
  <div className="state-card state-card--error" role="alert">
    <AlertTriangle size={18} className="state-card__icon" />
    <div className="state-card__body">
      <strong>{title}</strong>
      <p>{message}</p>
    </div>
    {onRetry && (
      <button type="button" className="btn btn-secondary btn-sm" onClick={onRetry}>
        <RefreshCw size={13} />
        <span>Retry</span>
      </button>
    )}
  </div>
);

export const EmptyState: React.FC<{
  title: string;
  message: string;
  action?: React.ReactNode;
}> = ({ title, message, action }) => (
  <div className="state-card state-card--empty">
    <Database size={18} className="state-card__icon" />
    <div className="state-card__body">
      <strong>{title}</strong>
      <p>{message}</p>
    </div>
    {action}
  </div>
);

export const DataCategoryTag: React.FC<{
  kind: 'ground' | 'gridded' | 'forecast' | 'historical' | 'stale' | 'withheld';
  label?: string;
}> = ({ kind, label }) => {
  const defaults: Record<typeof kind, string> = {
    ground: 'Ground Station Observation',
    gridded: 'Gridded Model Estimate',
    forecast: 'Forecast Prediction',
    historical: 'PostgreSQL Historical',
    stale: 'Stale / Fallback',
    withheld: 'NAQI Withheld',
  };
  return <span className={`data-tag data-tag--${kind}`}>{label ?? defaults[kind]}</span>;
};

export const UnavailableFeatureCard: React.FC<{ spec: UnavailableFeatureSpec }> = ({ spec }) => (
  <div className="unavailable-card">
    <div className="unavailable-card__head">
      <Info size={20} />
      <div>
        <span className="unavailable-badge">Backend Endpoint Not Implemented</span>
        <h2>{spec.title}</h2>
      </div>
    </div>
    <p className="unavailable-card__desc">{spec.description}</p>
    <div className="unavailable-meta-grid">
      <div>
        <span className="meta-label">Expected Route</span>
        <code>{spec.expectedRoutePrefix}</code>
      </div>
      <div>
        <span className="meta-label">Endpoint File</span>
        <code>{spec.backendEndpointFile}</code>
      </div>
    </div>
    <div className="unavailable-modules">
      <span className="meta-label">Backend Module Status</span>
      <ul>
        {spec.relatedBackendModules.map((mod) => (
          <li key={mod}>
            <code>{mod}</code>
          </li>
        ))}
      </ul>
    </div>
  </div>
);
