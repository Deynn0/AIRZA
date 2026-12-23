import React from 'react';
import { UNAVAILABLE_FEATURES, type UnavailableFeatureSpec } from '../api/unavailableFeatures';
import { UnavailableFeatureCard } from '../components/common/StateViews';

export const UnavailableFeaturePage: React.FC<{
  featureId: UnavailableFeatureSpec['id'];
}> = ({ featureId }) => {
  const spec = UNAVAILABLE_FEATURES[featureId];
  return (
    <div className="page-stack">
      <div className="page-header">
        <div>
          <span className="page-eyebrow">Backend Integration Status</span>
          <h1>{spec.title}</h1>
          <p>{spec.subtitle}</p>
        </div>
      </div>
      <UnavailableFeatureCard spec={spec} />
    </div>
  );
};
