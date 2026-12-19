/**
 * Personal pollution exposure & impact reduction engines.
 * Mirrors backend/app/engines/exposure.py and backend/app/engines/impact.py.
 */

export interface ExposureResult {
  pollutant: string;
  concentration: number;
  durationMinutes: number;
  concentrationTimeExposure: number; // µg·h/m³
  inhaledMassMg: number | null; // mg
}

export interface ImpactResult {
  pollutant: string;
  baselineExposure: number;
  actualExposure: number;
  exposureReduced: number;
  reductionPercentage: number;
  impactStatus: 'Positive' | 'Negative' | 'No Change';
  impactCategory: string;
}

export interface ActivityPreset {
  id: string;
  label: string;
  inhalationRate: number; // m³/h
  detail: string;
}

export const ACTIVITY_PRESETS: ActivityPreset[] = [
  {
    id: 'resting',
    label: 'Resting / Indoors',
    inhalationRate: 0.45,
    detail: '0.45 m³/h breathing volume',
  },
  {
    id: 'walking',
    label: 'Brisk Walk / Commute',
    inhalationRate: 1.2,
    detail: '1.20 m³/h breathing volume',
  },
  {
    id: 'running',
    label: 'Outdoor Run / Cycling',
    inhalationRate: 2.5,
    detail: '2.50 m³/h breathing volume',
  },
];

export function calculateExposure(
  pollutant: string,
  concentration: number,
  durationMinutes: number,
  inhalationRateM3PerHour: number | null = null
): ExposureResult {
  const safeConc = Math.max(0, concentration);
  const safeMins = Math.max(0, durationMinutes);
  const durationHours = safeMins / 60;
  const exposure = safeConc * durationHours;

  const inhaledMass =
    inhalationRateM3PerHour !== null && inhalationRateM3PerHour >= 0
      ? (safeConc * inhalationRateM3PerHour * durationHours) / 1000
      : null;

  return {
    pollutant,
    concentration: safeConc,
    durationMinutes: safeMins,
    concentrationTimeExposure: Number(exposure.toFixed(2)),
    inhaledMassMg: inhaledMass !== null ? Number(inhaledMass.toFixed(4)) : null,
  };
}

export function calculateExposureReduction(
  pollutant: string,
  baselineExposure: number,
  actualExposure: number
): ImpactResult {
  const base = Math.max(0, baselineExposure);
  const actual = Math.max(0, actualExposure);
  const exposureReduced = base - actual;
  const reductionPercentage = base > 0 ? (exposureReduced / base) * 100 : 0;

  let impactStatus: ImpactResult['impactStatus'] = 'No Change';
  if (exposureReduced > 0) impactStatus = 'Positive';
  else if (exposureReduced < 0) impactStatus = 'Negative';

  let impactCategory = 'No Improvement';
  if (reductionPercentage >= 30) impactCategory = 'Excellent';
  else if (reductionPercentage >= 15) impactCategory = 'Good';
  else if (reductionPercentage > 0) impactCategory = 'Moderate';
  else if (reductionPercentage < 0) impactCategory = 'Exposure Increased';

  return {
    pollutant,
    baselineExposure: Number(base.toFixed(2)),
    actualExposure: Number(actual.toFixed(2)),
    exposureReduced: Number(exposureReduced.toFixed(2)),
    reductionPercentage: Number(reductionPercentage.toFixed(1)),
    impactStatus,
    impactCategory,
  };
}
