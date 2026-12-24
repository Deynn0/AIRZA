import React, { useCallback, useEffect, useState } from 'react';
import { Home, Save, ShieldAlert, ShieldCheck, Wind } from 'lucide-react';
import { apiRequest } from '../api/client';
import { KpiCard } from '../components/common/KpiCard';
import { ErrorState, LoadingSkeleton } from '../components/common/StateViews';
import { useAuth } from '../context/AuthContext';
import { useLocationContext } from '../context/LocationContext';

interface HouseholdIntelligenceSummary {
  room_volume_m3: number;
  recommended_cadr_m3_h: number;
  cadr_deficit_m3_h: number;
  vulnerability_score: number;
  risk_tier: string;
  risk_factors: string[];
  recommendations: string[];
}

interface HouseholdProfile {
  household_name: string;
  city: string;
  room_area: number;
  ceiling_height: number;
  occupants: number;
  windows_count: number;
  ventilation_type: 'natural' | 'mechanical' | 'mixed';
  has_purifier: boolean;
  purifier_cadr: number | null;
  smoking_inside: boolean;
  cooking_inside: boolean;
}

interface HouseholdResponse {
  household: HouseholdProfile | null;
  intelligence: HouseholdIntelligenceSummary | null;
}

export const HouseholdIntelligencePage: React.FC = () => {
  const { user } = useAuth();
  const { location } = useLocationContext();

  const [form, setForm] = useState<HouseholdProfile>({
    household_name: 'Primary Residence',
    city: location.city ?? location.name ?? 'Delhi',
    room_area: 220,
    ceiling_height: 9,
    occupants: 2,
    windows_count: 2,
    ventilation_type: 'natural',
    has_purifier: true,
    purifier_cadr: 320,
    smoking_inside: false,
    cooking_inside: true,
  });

  const [intel, setIntel] = useState<HouseholdIntelligenceSummary | null>(null);
  const [loading, setLoading] = useState<boolean>(false);
  const [saving, setSaving] = useState<boolean>(false);
  const [saveMessage, setSaveMessage] = useState<string | null>(null);
  const [error, setError] = useState<string | null>(null);

  const analyzeHousehold = useCallback(async (payload: HouseholdProfile) => {
    setLoading(true);
    setError(null);
    try {
      const res = await apiRequest<HouseholdResponse>('/api/v1/household/analyze', {
        method: 'POST',
        body: payload,
      });
      setIntel(res.intelligence);
    } catch (err) {
      setError(err instanceof Error ? err.message : 'Unable to analyze household profile.');
    } finally {
      setLoading(false);
    }
  }, []);

  useEffect(() => {
    let cancelled = false;
    if (!user) {
      void analyzeHousehold(form);
      return;
    }

    setLoading(true);
    apiRequest<HouseholdResponse>('/api/v1/household', { auth: true })
      .then((res) => {
        if (cancelled) return;
        if (res.household) {
          setForm(res.household);
          setIntel(res.intelligence);
        } else {
          void analyzeHousehold(form);
        }
      })
      .catch(() => {
        if (!cancelled) void analyzeHousehold(form);
      })
      .finally(() => {
        if (!cancelled) setLoading(false);
      });

    return () => {
      cancelled = true;
    };
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [user]);

  const handleSave = async () => {
    if (!user) {
      await analyzeHousehold(form);
      return;
    }
    setSaving(true);
    setSaveMessage(null);
    setError(null);
    try {
      const res = await apiRequest<HouseholdResponse>('/api/v1/household', {
        method: 'PUT',
        auth: true,
        body: form,
      });
      setIntel(res.intelligence);
      setSaveMessage('Household profile saved.');
    } catch (err) {
      setError(err instanceof Error ? err.message : 'Failed to save household profile.');
    } finally {
      setSaving(false);
    }
  };

  return (
    <div className="page-stack">
      <div className="page-header">
        <div>
          <h1>Household Intelligence</h1>
          <p className="page-subtitle">
            Assess indoor air vulnerability, required HEPA CADR (4 ACH target), and mitigation priorities.
          </p>
        </div>
        <div className="header-actions">
          <button
            type="button"
            className="primary-btn"
            onClick={() => void handleSave()}
            disabled={saving || loading}
          >
            <Save size={15} /> {user ? (saving ? 'Saving...' : 'Save & Analyze') : 'Analyze Household'}
          </button>
        </div>
      </div>

      {error && <ErrorState message={error} onRetry={() => void analyzeHousehold(form)} />}
      {saveMessage && <div className="surface-card">{saveMessage}</div>}

      <div className="two-col-grid">
        <div className="surface-card">
          <h3>Household Configuration</h3>
          <div style={{ marginTop: 14, display: 'grid', gap: 12 }}>
            <label className="field-label">
              <span>Household Name</span>
              <input
                type="text"
                className="text-input"
                value={form.household_name}
                onChange={(e) => setForm((p) => ({ ...p, household_name: e.target.value }))}
              />
            </label>

            <div style={{ display: 'grid', gridTemplateColumns: '1fr 1fr', gap: 12 }}>
              <label className="field-label">
                <span>Room Area (sq ft)</span>
                <input
                  type="number"
                  className="text-input"
                  min={40}
                  max={5000}
                  value={form.room_area}
                  onChange={(e) => setForm((p) => ({ ...p, room_area: Number(e.target.value) || 40 }))}
                />
              </label>
              <label className="field-label">
                <span>Ceiling Height (ft)</span>
                <input
                  type="number"
                  className="text-input"
                  min={6}
                  max={25}
                  value={form.ceiling_height}
                  onChange={(e) => setForm((p) => ({ ...p, ceiling_height: Number(e.target.value) || 8 }))}
                />
              </label>
            </div>

            <div style={{ display: 'grid', gridTemplateColumns: '1fr 1fr', gap: 12 }}>
              <label className="field-label">
                <span>Occupants</span>
                <input
                  type="number"
                  className="text-input"
                  min={1}
                  max={30}
                  value={form.occupants}
                  onChange={(e) => setForm((p) => ({ ...p, occupants: Number(e.target.value) || 1 }))}
                />
              </label>
              <label className="field-label">
                <span>Purifier CADR (m³/h)</span>
                <input
                  type="number"
                  className="text-input"
                  min={0}
                  max={2000}
                  value={form.purifier_cadr ?? 0}
                  onChange={(e) => {
                    const cadr = Math.max(0, Number(e.target.value) || 0);
                    setForm((p) => ({ ...p, has_purifier: cadr > 0, purifier_cadr: cadr }));
                  }}
                />
              </label>
            </div>

            <label className="field-label">
              <span>Ventilation Type</span>
              <select
                className="text-input"
                value={form.ventilation_type}
                onChange={(e) =>
                  setForm((p) => ({
                    ...p,
                    ventilation_type: e.target.value as HouseholdProfile['ventilation_type'],
                  }))
                }
              >
                <option value="natural">Natural (Windows)</option>
                <option value="mechanical">Mechanical (HVAC / Exhaust)</option>
                <option value="mixed">Mixed</option>
              </select>
            </label>

            <div style={{ display: 'flex', gap: 18, flexWrap: 'wrap', paddingTop: 4 }}>
              <label style={{ display: 'flex', alignItems: 'center', gap: 8 }}>
                <input
                  type="checkbox"
                  checked={form.cooking_inside}
                  onChange={(e) => setForm((p) => ({ ...p, cooking_inside: e.target.checked }))}
                />
                <span>Indoor cooking</span>
              </label>
              <label style={{ display: 'flex', alignItems: 'center', gap: 8 }}>
                <input
                  type="checkbox"
                  checked={form.smoking_inside}
                  onChange={(e) => setForm((p) => ({ ...p, smoking_inside: e.target.checked }))}
                />
                <span>Indoor smoking</span>
              </label>
            </div>
          </div>
        </div>

        <div className="surface-card">
          <h3>Vulnerability &amp; CADR Assessment</h3>
          {loading && !intel ? (
            <LoadingSkeleton rows={3} height={70} />
          ) : intel ? (
            <div style={{ marginTop: 14, display: 'grid', gap: 14 }}>
              <div className="kpi-grid" style={{ gridTemplateColumns: 'repeat(2, minmax(0, 1fr))' }}>
                <KpiCard
                  label="Risk Tier"
                  value={intel.risk_tier}
                  subtitle={`Score: ${intel.vulnerability_score}/100`}
                  icon={intel.vulnerability_score >= 65 ? <ShieldAlert size={16} /> : <ShieldCheck size={16} />}
                />
                <KpiCard
                  label="Recommended CADR"
                  value={intel.recommended_cadr_m3_h}
                  unit="m³/h"
                  subtitle={`Deficit: ${intel.cadr_deficit_m3_h} m³/h`}
                  icon={<Wind size={16} />}
                />
                <KpiCard
                  label="Room Volume"
                  value={intel.room_volume_m3}
                  unit="m³"
                  subtitle="Target: 4 ACH"
                  icon={<Home size={16} />}
                />
              </div>

              {intel.risk_factors.length > 0 && (
                <div>
                  <h4>Identified Risk Factors</h4>
                  <ul style={{ marginTop: 6, paddingLeft: 18 }}>
                    {intel.risk_factors.map((rf, idx) => (
                      <li key={idx}>{rf}</li>
                    ))}
                  </ul>
                </div>
              )}

              <div>
                <h4>Recommendations</h4>
                <ul style={{ marginTop: 6, paddingLeft: 18 }}>
                  {intel.recommendations.map((rec, idx) => (
                    <li key={idx}>{rec}</li>
                  ))}
                </ul>
              </div>
            </div>
          ) : null}
        </div>
      </div>
    </div>
  );
};
