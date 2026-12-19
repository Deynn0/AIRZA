import React from 'react';
import { X, Check } from 'lucide-react';

export type SensitivityProfileId = 'standard' | 'sensitive' | 'athlete' | 'senior';

export interface SensitivityProfile {
  id: SensitivityProfileId;
  label: string;
  safePm25Target: number;
  inhalationBoost: number;
  advisoryPrefix: string;
  detail: string;
}

export const SENSITIVITY_PROFILES: SensitivityProfile[] = [
  {
    id: 'standard',
    label: 'Standard Adult',
    safePm25Target: 60,
    inhalationBoost: 1,
    advisoryPrefix: 'Standard CPCB baseline.',
    detail: 'Balanced thresholds for everyday commuting and outdoor errands.',
  },
  {
    id: 'sensitive',
    label: 'Asthma / Sensitive',
    safePm25Target: 30,
    inhalationBoost: 1.05,
    advisoryPrefix: 'Heightened airway protection.',
    detail: 'Stricter PM2.5 threshold (≤ 30 µg/m³) with earlier mask & purifier alerts.',
  },
  {
    id: 'athlete',
    label: 'Outdoor Runner',
    safePm25Target: 40,
    inhalationBoost: 1.15,
    advisoryPrefix: 'High minute-ventilation mode.',
    detail: 'Models higher deep-lung deposition during aerobic outdoor training.',
  },
  {
    id: 'senior',
    label: 'Senior / Cardiac',
    safePm25Target: 35,
    inhalationBoost: 0.95,
    advisoryPrefix: 'Cardiopulmonary caution.',
    detail: 'Prioritizes morning low-NO2/PM2.5 windows and continuous indoor filtration.',
  },
];

interface ProfileModalProps {
  open: boolean;
  activeProfileId: SensitivityProfileId;
  onSelectProfile: (id: SensitivityProfileId) => void;
  onClose: () => void;
}

export const ProfileModal: React.FC<ProfileModalProps> = ({
  open,
  activeProfileId,
  onSelectProfile,
  onClose,
}) => {
  if (!open) return null;

  return (
    <div className="modal-backdrop" onClick={onClose} role="presentation">
      <div
        className="cmd-modal"
        onClick={(e) => e.stopPropagation()}
        role="dialog"
        aria-modal="true"
        aria-label="Respiratory Sensitivity Profile"
      >
        <div className="cmd-modal__top">
          <span className="cmd-modal__eyebrow">BREATHING PROFILE</span>
          <button
            type="button"
            className="cmd-modal__close"
            onClick={onClose}
            aria-label="Close profile modal"
          >
            <X size={16} />
          </button>
        </div>

        <h3 className="profile-modal__title">Personalize your exposure thresholds</h3>
        <p className="profile-modal__sub">
          Adjusts safe PM2.5 targets, indoor ventilation prompts, and inhaled dose
          calculations across AIRZA.
        </p>

        <div className="profile-options">
          {SENSITIVITY_PROFILES.map((profile) => {
            const active = profile.id === activeProfileId;
            return (
              <button
                key={profile.id}
                type="button"
                className={`profile-option ${active ? 'is-active' : ''}`}
                onClick={() => {
                  onSelectProfile(profile.id);
                  onClose();
                }}
              >
                <div className="profile-option__head">
                  <strong>{profile.label}</strong>
                  <span className="profile-target">Target ≤ {profile.safePm25Target} µg/m³</span>
                  {active && <Check size={15} className="profile-check" />}
                </div>
                <p>{profile.detail}</p>
              </button>
            );
          })}
        </div>
      </div>
    </div>
  );
};
