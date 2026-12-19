import React, { useMemo, useState } from 'react';
import {
  Plus,
  Check,
  ShieldCheck,
  Footprints,
  Bike,
  Car,
  Sparkles,
  Clock,
  Wind,
  ArrowRight,
} from 'lucide-react';
import type { CityAirSnapshot } from '../lib/airQualityApi';
import {
  calculateExposure,
  calculateExposureReduction,
} from '../lib/exposure';
import { useAnimatedNumber } from '../hooks/useAnimatedNumber';
import type { SensitivityProfile } from './ProfileModal';

export interface LoggedSession {
  id: string;
  city: string;
  activityLabel: string;
  durationMinutes: number;
  pm25: number;
  exposureUgH: number;
  inhaledMassMg: number;
  reducedExposureUgH: number;
  reductionPct: number;
  createdAt: string;
}

interface ExposureImpactSectionProps {
  snapshot: CityAirSnapshot;
  profile: SensitivityProfile;
  pinnedHourIdx: number | null;
  onSaveSession: (entry: LoggedSession) => void;
}

interface ActivityOption {
  id: string;
  label: string;
  hint: string;
  inhalationRate: number;
}

const ACTIVITIES: ActivityOption[] = [
  {
    id: 'resting',
    label: 'Relaxing / Sitting',
    hint: 'Light breathing',
    inhalationRate: 0.45,
  },
  {
    id: 'walking',
    label: 'Walking / Errands',
    hint: 'Normal pace',
    inhalationRate: 1.2,
  },
  {
    id: 'running',
    label: 'Running / Workout',
    hint: 'Deep breathing',
    inhalationRate: 2.5,
  },
];

const COMMUTE_MODES = [
  { id: 'walk', label: 'Outdoors / Foot', factor: 1.0, icon: Footprints },
  { id: 'cycle', label: 'Bike / Scooter', factor: 1.25, icon: Bike },
  { id: 'cab', label: 'AC Car / Metro', factor: 0.55, icon: Car },
];

const DURATION_CHIPS = [15, 30, 60, 120];

export const ExposureImpactSection: React.FC<ExposureImpactSectionProps> = ({
  snapshot,
  profile,
  pinnedHourIdx,
  onSaveSession,
}) => {
  const [activityId, setActivityId] = useState<string>('walking');
  const [commuteId, setCommuteId] = useState<string>('walk');
  const [durationMinutes, setDurationMinutes] = useState<number>(60);
  const [selectedMitigations, setSelectedMitigations] = useState<string[]>(['window']);
  const [justSaved, setJustSaved] = useState(false);

  const selectedHour =
    pinnedHourIdx !== null && snapshot.hourly[pinnedHourIdx]
      ? snapshot.hourly[pinnedHourIdx]
      : null;

  const basePm25 = selectedHour
    ? selectedHour.pm25
    : snapshot.pollutants['PM2.5'] ?? 45;

  const commute = COMMUTE_MODES.find((c) => c.id === commuteId) ?? COMMUTE_MODES[0];
  const effectivePm25 = Math.round(basePm25 * commute.factor);

  const activity = ACTIVITIES.find((a) => a.id === activityId) ?? ACTIVITIES[1];
  const adjustedInhalation = Number(
    (activity.inhalationRate * profile.inhalationBoost).toFixed(2)
  );

  const baseline = useMemo(
    () => calculateExposure('PM2.5', effectivePm25, durationMinutes, adjustedInhalation),
    [effectivePm25, durationMinutes, adjustedInhalation]
  );

  const windowSavingsPct = useMemo(() => {
    if (effectivePm25 <= 0) return 32;
    const ratio = Math.min(0.95, Math.max(0.45, snapshot.bestWindow.pm25 / effectivePm25));
    return Math.round((1 - ratio) * 100);
  }, [effectivePm25, snapshot.bestWindow.pm25]);

  const mitigations = useMemo(
    () => [
      {
        id: 'window',
        label: `Go around ${snapshot.bestWindow.timeLabel}`,
        badge: `-${windowSavingsPct}%`,
        detail: `Cleanest air window (${snapshot.bestWindow.pm25} µg/m³)`,
        multiplier: Math.max(0.45, 1 - windowSavingsPct / 100),
      },
      {
        id: 'n95',
        label: 'Wear an N95 mask',
        badge: '-80%',
        detail: 'Blocks fine dust on busy streets',
        multiplier: 0.2,
      },
      {
        id: 'hepa',
        label: 'Use indoor HEPA purifier',
        badge: '-70%',
        detail: 'Cleans indoor air before & after trips',
        multiplier: 0.3,
      },
      {
        id: 'route',
        label: 'Take quieter side streets',
        badge: '-25%',
        detail: 'Avoids heavy traffic exhaust plumes',
        multiplier: 0.75,
      },
    ],
    [snapshot.bestWindow.timeLabel, snapshot.bestWindow.pm25, windowSavingsPct]
  );

  const combinedFactor = useMemo(() => {
    if (selectedMitigations.length === 0) return 1;
    const factor = selectedMitigations.reduce((acc, id) => {
      const opt = mitigations.find((m) => m.id === id);
      return opt ? acc * opt.multiplier : acc;
    }, 1);
    return Math.max(0.08, factor);
  }, [selectedMitigations, mitigations]);

  const protectedExposureUgH = baseline.concentrationTimeExposure * combinedFactor;
  const impact = useMemo(
    () =>
      calculateExposureReduction(
        'PM2.5',
        baseline.concentrationTimeExposure,
        protectedExposureUgH
      ),
    [baseline.concentrationTimeExposure, protectedExposureUgH]
  );

  // Express inhaled fine dust in micrograms (µg) so small doses are easy to read
  const baselineInhaledUg = (baseline.inhaledMassMg ?? 0) * 1000;
  const protectedInhaledUg = baselineInhaledUg * combinedFactor;
  const blockedInhaledUg = Math.max(0, baselineInhaledUg - protectedInhaledUg);

  const animBaseUg = useAnimatedNumber(baselineInhaledUg, 360);
  const animProtUg = useAnimatedNumber(protectedInhaledUg, 360);
  const animBlockedUg = useAnimatedNumber(blockedInhaledUg, 360);
  const animReduction = useAnimatedNumber(impact.reductionPercentage, 360);

  // Daily safe breathing budget based on profile's safe PM2.5 target over 24h
  const dailySafeLimitUg = profile.safePm25Target * 0.65 * 24;
  const baseLimitPct = Math.min(100, Math.round((baselineInhaledUg / dailySafeLimitUg) * 100));
  const protLimitPct = Math.min(100, Math.round((protectedInhaledUg / dailySafeLimitUg) * 100));

  const strainLevel =
    protLimitPct <= 25
      ? { label: 'Light & Safe', tone: 'is-good' }
      : protLimitPct <= 60
        ? { label: 'Moderate Load', tone: 'is-mid' }
        : { label: 'Heavy Load', tone: 'is-high' };

  const toggleMitigation = (id: string) => {
    setSelectedMitigations((prev) =>
      prev.includes(id) ? prev.filter((item) => item !== id) : [...prev, id]
    );
  };

  const handleSave = () => {
    onSaveSession({
      id: `${Date.now()}`,
      city: snapshot.city,
      activityLabel: `${activity.label} · ${commute.label}`,
      durationMinutes,
      pm25: effectivePm25,
      exposureUgH: baseline.concentrationTimeExposure,
      inhaledMassMg: Number((protectedInhaledUg / 1000).toFixed(4)),
      reducedExposureUgH: impact.actualExposure,
      reductionPct: impact.reductionPercentage,
      createdAt: new Date().toLocaleTimeString([], { hour: '2-digit', minute: '2-digit' }),
    });
    setJustSaved(true);
    setTimeout(() => setJustSaved(false), 1800);
  };

  return (
    <section id="exposure" className="section-parchment">
      <div className="container">
        <div className="planner-header">
          <div>
            <p className="eyebrow-line">PERSONAL TRIP &amp; BREATHING PLANNER</p>
            <h2 className="section-title">
              Plan your time outside.
              <br />
              <span className="text-blush">See how small shifts protect your lungs.</span>
            </h2>
          </div>

          <div className="planner-context-pill">
            <Wind size={15} />
            <span>
              Using <strong>{snapshot.city}</strong>{' '}
              {selectedHour ? `(${selectedHour.label})` : 'live air'}:{' '}
              <strong>{effectivePm25} µg/m³</strong> PM2.5
            </span>
          </div>
        </div>

        <div className="planner-layout">
          {/* LEFT: Step 1 & Step 2 Controls */}
          <div className="planner-controls-col">
            <div className="planner-glass-card">
              <div className="step-heading">
                <span className="step-num">1</span>
                <div>
                  <h3>Describe your outing</h3>
                  <p>Pick your activity, travel style, and duration</p>
                </div>
              </div>

              <div className="planner-group">
                <span className="planner-label">What are you doing?</span>
                <div className="choice-grid-3">
                  {ACTIVITIES.map((act) => (
                    <button
                      key={act.id}
                      type="button"
                      className={`choice-tile ${activityId === act.id ? 'is-active' : ''}`}
                      onClick={() => setActivityId(act.id)}
                    >
                      <strong>{act.label}</strong>
                      <span>{act.hint}</span>
                    </button>
                  ))}
                </div>
              </div>

              <div className="planner-group">
                <span className="planner-label">Where are you breathing?</span>
                <div className="choice-grid-3">
                  {COMMUTE_MODES.map((mode) => {
                    const Icon = mode.icon;
                    return (
                      <button
                        key={mode.id}
                        type="button"
                        className={`choice-tile choice-tile--inline ${commuteId === mode.id ? 'is-active' : ''}`}
                        onClick={() => setCommuteId(mode.id)}
                      >
                        <Icon size={15} />
                        <strong>{mode.label}</strong>
                      </button>
                    );
                  })}
                </div>
              </div>

              <div className="planner-group">
                <div className="duration-top">
                  <span className="planner-label">
                    <Clock size={13} /> How long?
                  </span>
                  <div className="duration-quick">
                    {DURATION_CHIPS.map((mins) => (
                      <button
                        key={mins}
                        type="button"
                        className={`dur-chip ${durationMinutes === mins ? 'is-active' : ''}`}
                        onClick={() => setDurationMinutes(mins)}
                      >
                        {mins >= 60 ? `${mins / 60}h` : `${mins}m`}
                      </button>
                    ))}
                  </div>
                </div>
                <input
                  id="duration-slider"
                  type="range"
                  min={15}
                  max={240}
                  step={15}
                  value={durationMinutes}
                  onChange={(e) => setDurationMinutes(Number(e.target.value))}
                  className="slate-slider"
                  aria-label="Duration in minutes"
                />
                <div className="duration-caption">
                  <span>15 min</span>
                  <strong>{durationMinutes} minutes</strong>
                  <span>4 hours</span>
                </div>
              </div>
            </div>

            <div className="planner-glass-card">
              <div className="step-heading">
                <span className="step-num">2</span>
                <div>
                  <h3>Try protective shifts</h3>
                  <p>Toggle habits to preview how much fine dust they block</p>
                </div>
              </div>

              <div className="shift-grid">
                {mitigations.map((opt) => {
                  const checked = selectedMitigations.includes(opt.id);
                  return (
                    <button
                      key={opt.id}
                      type="button"
                      className={`shift-card ${checked ? 'is-selected' : ''}`}
                      onClick={() => toggleMitigation(opt.id)}
                    >
                      <div className="shift-card__top">
                        <span className="shift-check">{checked && <Check size={12} />}</span>
                        <span className="shift-badge">{opt.badge}</span>
                      </div>
                      <strong className="shift-title">{opt.label}</strong>
                      <span className="shift-detail">{opt.detail}</span>
                    </button>
                  );
                })}
              </div>
            </div>
          </div>

          {/* RIGHT: Clear Visual Before vs After Outcome */}
          <div id="impact" className="outcome-card">
            <div className="outcome-card__top">
              <div className="outcome-eyebrow">
                <Sparkles size={14} />
                <span>YOUR BREATHING FORECAST</span>
              </div>
              <span className={`strain-pill ${strainLevel.tone}`}>
                <ShieldCheck size={13} />
                <span>{strainLevel.label}</span>
              </span>
            </div>

            <div className="outcome-hero-stat">
              <div className="outcome-big-pct">
                {animReduction.toFixed(0)}
                <span>%</span>
              </div>
              <div className="outcome-hero-copy">
                <strong>Less fine dust inhaled</strong>
                <p>
                  {selectedMitigations.length === 0
                    ? 'Select one or more shifts on the left to see how much pollution you avoid.'
                    : `Your choices keep ${Math.round(animBlockedUg)} µg of PM2.5 particles out of your lungs during this ${durationMinutes}-minute trip.`}
                </p>
              </div>
            </div>

            {/* Intuitive Before -> After Comparison */}
            <div className="before-after-grid">
              <div className="ba-box ba-box--before">
                <span className="ba-label">WITHOUT SHIFTS</span>
                <div className="ba-val">
                  {Math.round(animBaseUg)} <small>µg dust</small>
                </div>
                <div className="ba-bar-track">
                  <div
                    className="ba-bar-fill ba-bar-fill--before"
                    style={{ width: `${Math.max(8, baseLimitPct)}%` }}
                  />
                </div>
                <span className="ba-foot">{baseLimitPct}% of daily safe limit</span>
              </div>

              <div className="ba-arrow" aria-hidden="true">
                <ArrowRight size={18} />
              </div>

              <div className="ba-box ba-box--after">
                <span className="ba-label">WITH YOUR SHIFTS</span>
                <div className="ba-val">
                  {Math.round(animProtUg)} <small>µg dust</small>
                </div>
                <div className="ba-bar-track">
                  <div
                    className="ba-bar-fill ba-bar-fill--after"
                    style={{ width: `${Math.max(5, protLimitPct)}%` }}
                  />
                </div>
                <span className="ba-foot">{protLimitPct}% of daily safe limit</span>
              </div>
            </div>

            {/* Plain-English Summary Strip */}
            <div className="outcome-summary-strip">
              <div>
                <span>AIR QUALITY TARGET</span>
                <strong>{profile.label} (≤ {profile.safePm25Target} µg/m³)</strong>
              </div>
              <div>
                <span>EXPOSURE DOSE</span>
                <strong>
                  {impact.actualExposure} µg·h/m³{' '}
                  <small>(down from {impact.baselineExposure})</small>
                </strong>
              </div>
            </div>

            <button type="button" className="save-session-btn" onClick={handleSave}>
              {justSaved ? (
                <>
                  <Check size={16} />
                  <span>Saved to daily log</span>
                </>
              ) : (
                <>
                  <Plus size={16} />
                  <span>Save this trip to my daily log</span>
                </>
              )}
            </button>
          </div>
        </div>
      </div>
    </section>
  );
};
