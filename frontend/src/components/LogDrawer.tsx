import React from 'react';
import { X, Trash2 } from 'lucide-react';
import type { LoggedSession } from './ExposureImpactSection';

interface LogDrawerProps {
  open: boolean;
  entries: LoggedSession[];
  onClose: () => void;
  onRemoveEntry: (id: string) => void;
  onClearAll: () => void;
}

export const LogDrawer: React.FC<LogDrawerProps> = ({
  open,
  entries,
  onClose,
  onRemoveEntry,
  onClearAll,
}) => {
  if (!open) return null;

  const totalInhaled = entries.reduce((sum, e) => sum + e.inhaledMassMg, 0);
  const totalSaved = entries.reduce(
    (sum, e) => sum + (e.exposureUgH - e.reducedExposureUgH),
    0
  );

  return (
    <div className="drawer-backdrop" onClick={onClose} role="presentation">
      <aside
        className="drawer-panel"
        onClick={(e) => e.stopPropagation()}
        aria-label="Daily exposure log"
      >
        <div className="drawer-header">
          <div>
            <p className="drawer-eyebrow">DAILY EXPOSURE LOG</p>
            <h3 className="drawer-title">Saved Sessions ({entries.length})</h3>
          </div>
          <button
            type="button"
            className="drawer-close"
            onClick={onClose}
            aria-label="Close drawer"
          >
            <X size={18} />
          </button>
        </div>

        <div className="drawer-summary">
          <div>
            <span className="drawer-stat-label">TOTAL INHALED PM2.5</span>
            <span className="drawer-stat-val">{totalInhaled.toFixed(3)} mg</span>
          </div>
          <div>
            <span className="drawer-stat-label">MITIGATED DOSE</span>
            <span className="drawer-stat-val">-{totalSaved.toFixed(1)} µg·h/m³</span>
          </div>
        </div>

        <div className="drawer-list">
          {entries.length === 0 ? (
            <div className="drawer-empty">
              No sessions logged yet. Use the Exposure &amp; Impact calculator below to
              record outdoor activity and track reduction.
            </div>
          ) : (
            entries.map((item) => (
              <div key={item.id} className="drawer-item">
                <div className="drawer-item__main">
                  <div className="drawer-item__top">
                    <strong>{item.city}</strong>
                    <span>{item.createdAt}</span>
                  </div>
                  <div className="drawer-item__sub">
                    {item.activityLabel} · {item.durationMinutes} min · PM2.5 {item.pm25}{' '}
                    µg/m³
                  </div>
                  <div className="drawer-item__metrics">
                    <span>Dose: {item.exposureUgH} µg·h/m³</span>
                    <span className="text-blush">Reduced: {item.reductionPct}%</span>
                  </div>
                </div>
                <button
                  type="button"
                  className="drawer-delete"
                  onClick={() => onRemoveEntry(item.id)}
                  aria-label="Remove entry"
                >
                  <Trash2 size={15} />
                </button>
              </div>
            ))
          )}
        </div>

        {entries.length > 0 && (
          <div className="drawer-footer">
            <button type="button" className="drawer-clear-btn" onClick={onClearAll}>
              Clear all entries
            </button>
          </div>
        )}
      </aside>
    </div>
  );
};
