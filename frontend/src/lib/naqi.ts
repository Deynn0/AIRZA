/**
 * Indian National AQI (NAQI) calculation engine.
 * Mirrors backend/app/engines/naqi.py breakpoints and category thresholds.
 */

export type PollutantKey =
  | 'PM2.5'
  | 'PM10'
  | 'NO2'
  | 'SO2'
  | 'CO'
  | 'O3'
  | 'NH3'
  | 'Pb';

export type AqiCategory =
  | 'Good'
  | 'Satisfactory'
  | 'Moderate'
  | 'Poor'
  | 'Very Poor'
  | 'Severe';

export interface NAQIResult {
  aqi: number;
  category: AqiCategory;
  dominantPollutant: PollutantKey;
  healthMessage: string;
  pollutantIndices: Partial<Record<PollutantKey, number>>;
}

type Breakpoint = [number, number, number, number];

export const AQI_BREAKPOINTS: Record<PollutantKey, Breakpoint[]> = {
  'PM2.5': [
    [0, 30, 0, 50],
    [31, 60, 51, 100],
    [61, 90, 101, 200],
    [91, 120, 201, 300],
    [121, 250, 301, 400],
    [251, 500, 401, 500],
  ],
  PM10: [
    [0, 50, 0, 50],
    [51, 100, 51, 100],
    [101, 250, 101, 200],
    [251, 350, 201, 300],
    [351, 430, 301, 400],
    [431, 600, 401, 500],
  ],
  NO2: [
    [0, 40, 0, 50],
    [41, 80, 51, 100],
    [81, 180, 101, 200],
    [181, 280, 201, 300],
    [281, 400, 301, 400],
    [401, 1000, 401, 500],
  ],
  SO2: [
    [0, 40, 0, 50],
    [41, 80, 51, 100],
    [81, 380, 101, 200],
    [381, 800, 201, 300],
    [801, 1600, 301, 400],
    [1601, 2000, 401, 500],
  ],
  CO: [
    [0, 1.0, 0, 50],
    [1.1, 2.0, 51, 100],
    [2.1, 10, 101, 200],
    [10.1, 17, 201, 300],
    [17.1, 34, 301, 400],
    [34.1, 50, 401, 500],
  ],
  O3: [
    [0, 50, 0, 50],
    [51, 100, 51, 100],
    [101, 168, 101, 200],
    [169, 208, 201, 300],
    [209, 748, 301, 400],
    [749, 1000, 401, 500],
  ],
  NH3: [
    [0, 200, 0, 50],
    [201, 400, 51, 100],
    [401, 800, 101, 200],
    [801, 1200, 201, 300],
    [1201, 1800, 301, 400],
    [1801, 2400, 401, 500],
  ],
  Pb: [
    [0, 0.5, 0, 50],
    [0.51, 1.0, 51, 100],
    [1.01, 2.0, 101, 200],
    [2.01, 3.0, 201, 300],
    [3.01, 3.5, 301, 400],
    [3.51, 5.0, 401, 500],
  ],
};

export interface CategoryMeta {
  category: AqiCategory;
  range: string;
  healthMessage: string;
  accentColor: string;
  guidance: string;
}

export const NAQI_SCALE: CategoryMeta[] = [
  {
    category: 'Good',
    range: '0 – 50',
    healthMessage: 'Minimal impact.',
    accentColor: '#7EC4A7',
    guidance: 'Cross-ventilate rooms freely and schedule outdoor exercise anytime.',
  },
  {
    category: 'Satisfactory',
    range: '51 – 100',
    healthMessage: 'Minor breathing discomfort to sensitive people.',
    accentColor: '#A7D397',
    guidance: 'Great window for walks and cycling; sensitive groups monitor exertion.',
  },
  {
    category: 'Moderate',
    range: '101 – 200',
    healthMessage:
      'Breathing discomfort to people with lung, asthma and heart diseases.',
    accentColor: '#E8C587',
    guidance: 'Target morning or post-afternoon low-PM2.5 windows for outdoor runs.',
  },
  {
    category: 'Poor',
    range: '201 – 300',
    healthMessage: 'Breathing discomfort to most people on prolonged exposure.',
    accentColor: '#E5A287',
    guidance: 'Run HEPA purifier indoors; wear N95 for commutes along busy roads.',
  },
  {
    category: 'Very Poor',
    range: '301 – 400',
    healthMessage: 'Respiratory illness on prolonged exposure.',
    accentColor: '#DF8B93',
    guidance: 'Keep windows sealed during peak traffic; move training indoors.',
  },
  {
    category: 'Severe',
    range: '401 – 500',
    healthMessage: 'Respiratory effects even on healthy people.',
    accentColor: '#D46E7A',
    guidance: 'Avoid outdoor exertion; maintain continuous indoor air filtration.',
  },
];

export function getAqiCategory(aqi: number): CategoryMeta {
  if (aqi <= 50) return NAQI_SCALE[0];
  if (aqi <= 100) return NAQI_SCALE[1];
  if (aqi <= 200) return NAQI_SCALE[2];
  if (aqi <= 300) return NAQI_SCALE[3];
  if (aqi <= 400) return NAQI_SCALE[4];
  return NAQI_SCALE[5];
}

export function calculateSubIndex(
  pollutant: PollutantKey,
  concentration: number
): number | null {
  if (!Number.isFinite(concentration) || concentration < 0) return null;

  const breakpoints = AQI_BREAKPOINTS[pollutant];
  for (let i = 0; i < breakpoints.length; i += 1) {
    const [bpLow, bpHigh, iLow, iHigh] = breakpoints[i];
    // Handle decimal gaps cleanly (e.g. 30.4 -> clamp to nearest band boundary)
    const nextLow = i < breakpoints.length - 1 ? breakpoints[i + 1][0] : bpHigh;
    if (concentration >= bpLow && (concentration <= bpHigh || concentration < nextLow)) {
      const clamped = Math.min(concentration, bpHigh);
      const subIndex = ((iHigh - iLow) / (bpHigh - bpLow)) * (clamped - bpLow) + iLow;
      return Math.round(subIndex);
    }
  }

  // Above upper breakpoint: cap at 500
  const maxBp = breakpoints[breakpoints.length - 1][1];
  if (concentration > maxBp) return 500;
  return null;
}

export function calculateNaqi(
  pollutantData: Partial<Record<PollutantKey, number | null | undefined>>
): NAQIResult {
  const pollutantIndices: Partial<Record<PollutantKey, number>> = {};

  (Object.entries(pollutantData) as [PollutantKey, number | null | undefined][]).forEach(
    ([pollutant, concentration]) => {
      if (concentration == null) return;
      const subIndex = calculateSubIndex(pollutant, concentration);
      if (subIndex !== null) {
        pollutantIndices[pollutant] = subIndex;
      }
    }
  );

  const entries = Object.entries(pollutantIndices) as [PollutantKey, number][];
  if (entries.length === 0) {
    return {
      aqi: 0,
      category: 'Good',
      dominantPollutant: 'PM2.5',
      healthMessage: 'Minimal impact.',
      pollutantIndices: {},
    };
  }

  entries.sort((a, b) => b[1] - a[1]);
  const [dominantPollutant, overallAqi] = entries[0];
  const meta = getAqiCategory(overallAqi);

  return {
    aqi: overallAqi,
    category: meta.category,
    dominantPollutant,
    healthMessage: meta.healthMessage,
    pollutantIndices,
  };
}
