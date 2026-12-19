import React from 'react';
import { NAQI_SCALE, type AqiCategory } from '../lib/naqi';

interface NaqiGuidanceSectionProps {
  currentCategory: AqiCategory;
  currentCity: string;
}

export const NaqiGuidanceSection: React.FC<NaqiGuidanceSectionProps> = ({
  currentCategory,
  currentCity,
}) => {
  return (
    <section id="clean-air" className="section-slate section-slate--bordered">
      <div className="container">
        <div className="scale-header">
          <p className="eyebrow-line">CPCB NATIONAL AQI REFERENCE</p>
          <h2 className="section-title">
            Six clarity tiers,{' '}
            <span className="text-blush">translated into daily action.</span>
          </h2>
        </div>

        <div className="scale-grid">
          {NAQI_SCALE.map((tier) => {
            const isCurrent = tier.category === currentCategory;
            return (
              <div
                key={tier.category}
                className={`scale-card ${isCurrent ? 'is-current' : ''}`}
              >
                <div className="scale-card__head">
                  <span
                    className="scale-dot"
                    style={{ backgroundColor: tier.accentColor }}
                  />
                  <span className="scale-range">{tier.range}</span>
                  {isCurrent && (
                    <span className="current-city-tag">{currentCity}</span>
                  )}
                </div>
                <h3 className="scale-title">{tier.category}</h3>
                <p className="scale-health">{tier.healthMessage}</p>
                <p className="scale-action">{tier.guidance}</p>
              </div>
            );
          })}
        </div>
      </div>
    </section>
  );
};
