import { calculateNaqi, type NAQIResult, type PollutantKey } from './naqi';

export interface HourlyPoint {
  time: string;
  label: string;
  hourIndex: number;
  pm25: number;
  pm10: number;
  aqi: number;
}

export interface CityAirSnapshot {
  id: string;
  city: string;
  state: string;
  country: string;
  latitude: number;
  longitude: number;
  pollutants: Partial<Record<PollutantKey, number>>;
  naqi: NAQIResult;
  hourly: HourlyPoint[];
  bestWindow: {
    timeLabel: string;
    pm25: number;
    aqi: number;
    index: number;
  };
  summary: string;
  source: 'live' | 'fallback';
  updatedAt: string;
}

export const PRESET_CITIES: Array<{
  id: string;
  city: string;
  state: string;
  latitude: number;
  longitude: number;
}> = [
  { id: 'delhi', city: 'New Delhi', state: 'Delhi', latitude: 28.6139, longitude: 77.209 },
  { id: 'mumbai', city: 'Mumbai', state: 'Maharashtra', latitude: 19.076, longitude: 72.8777 },
  { id: 'bengaluru', city: 'Bengaluru', state: 'Karnataka', latitude: 12.9716, longitude: 77.5946 },
];

// Realistic fallback data when offline or rate-limited
const FALLBACK_DATA: Record<string, Omit<CityAirSnapshot, 'naqi' | 'bestWindow'>> = {
  delhi: {
    id: 'delhi',
    city: 'New Delhi',
    state: 'Delhi',
    country: 'India',
    latitude: 28.6139,
    longitude: 77.209,
    pollutants: {
      'PM2.5': 118,
      PM10: 196,
      NO2: 58,
      O3: 44,
      CO: 1.4,
      SO2: 19,
    },
    hourly: buildSyntheticCurve(118, 196, 68, 14),
    summary:
      'New Delhi, Delhi. Afternoon dispersion opens a cleaner outdoor window before evening inversion.',
    source: 'fallback',
    updatedAt: 'Cached baseline',
  },
  mumbai: {
    id: 'mumbai',
    city: 'Mumbai',
    state: 'Maharashtra',
    country: 'India',
    latitude: 19.076,
    longitude: 72.8777,
    pollutants: {
      'PM2.5': 52,
      PM10: 94,
      NO2: 36,
      O3: 54,
      CO: 0.9,
      SO2: 14,
    },
    hourly: buildSyntheticCurve(52, 94, 34, 6),
    summary:
      'Mumbai, Maharashtra. Coastal sea breeze keeps morning particulate levels moderate along the bay.',
    source: 'fallback',
    updatedAt: 'Cached baseline',
  },
  bengaluru: {
    id: 'bengaluru',
    city: 'Bengaluru',
    state: 'Karnataka',
    country: 'India',
    latitude: 12.9716,
    longitude: 77.5946,
    pollutants: {
      'PM2.5': 34,
      PM10: 62,
      NO2: 28,
      O3: 46,
      CO: 0.7,
      SO2: 10,
    },
    hourly: buildSyntheticCurve(34, 62, 22, 6),
    summary:
      'Bengaluru, Karnataka. Mild morning air keeps PM2.5 low near dawn. Ideal for outdoor training.',
    source: 'fallback',
    updatedAt: 'Cached baseline',
  },
};

function buildSyntheticCurve(
  basePm25: number,
  basePm10: number,
  lowPm25: number,
  lowHour: number
): HourlyPoint[] {
  const hours: HourlyPoint[] = [];
  for (let i = 0; i < 24; i += 1) {
    const phase = ((i - lowHour) / 24) * Math.PI * 2;
    const factor = (1 - Math.cos(phase)) / 2; // 0 at lowHour, 1 opposite
    const pm25 = Math.round(lowPm25 + (basePm25 - lowPm25) * (0.35 + 0.9 * factor));
    const pm10 = Math.round(pm25 * (basePm10 / Math.max(basePm25, 1)));
    const aqi = calculateNaqi({ 'PM2.5': pm25, PM10: pm10 }).aqi;
    hours.push({
      time: `${String(i).padStart(2, '0')}:00`,
      label: formatHourLabel(i),
      hourIndex: i,
      pm25,
      pm10,
      aqi,
    });
  }
  return hours;
}

function formatHourLabel(hour24: number): string {
  if (hour24 === 0) return '12:00 am';
  if (hour24 === 12) return '12:00 pm';
  if (hour24 < 12) return `${hour24}:00 am`;
  return `${hour24 - 12}:00 pm`;
}

function computeBestWindow(hourly: HourlyPoint[]): CityAirSnapshot['bestWindow'] {
  if (hourly.length === 0) {
    return { timeLabel: '6:00 am', pm25: 35, aqi: 58, index: 6 };
  }
  let bestIdx = 0;
  for (let i = 1; i < hourly.length; i += 1) {
    if (hourly[i].pm25 < hourly[bestIdx].pm25) {
      bestIdx = i;
    }
  }
  const best = hourly[bestIdx];
  return {
    timeLabel: best.label,
    pm25: best.pm25,
    aqi: best.aqi,
    index: bestIdx,
  };
}

function composeSummary(city: string, state: string, aqi: number, bestTime: string): string {
  const place = state ? `${city}, ${state}` : city;
  if (aqi <= 50) {
    return `${place}. Clean atmospheric dispersion across the day; cleanest air peaks near ${bestTime}.`;
  }
  if (aqi <= 100) {
    return `${place}. Satisfactory breathing conditions; lowest particulate load expected around ${bestTime}.`;
  }
  if (aqi <= 200) {
    return `${place}. Moderate particulate buildup during rush hours; target ${bestTime} for outdoor activity.`;
  }
  return `${place}. Elevated pollution load; prioritize indoor filtration and schedule brief errands near ${bestTime}.`;
}

export function getFallbackSnapshot(cityId: string): CityAirSnapshot {
  const raw = FALLBACK_DATA[cityId] ?? FALLBACK_DATA.bengaluru;
  const naqi = calculateNaqi(raw.pollutants);
  const bestWindow = computeBestWindow(raw.hourly);
  return {
    ...raw,
    naqi,
    bestWindow,
  };
}

export async function geocodeCity(query: string): Promise<{
  city: string;
  state: string;
  country: string;
  latitude: number;
  longitude: number;
}> {
  const url = new URL('https://geocoding-api.open-meteo.com/v1/search');
  url.searchParams.set('name', query.trim());
  url.searchParams.set('count', '8');
  url.searchParams.set('language', 'en');
  url.searchParams.set('format', 'json');
  url.searchParams.set('countryCode', 'IN');

  const res = await fetch(url.toString());
  if (!res.ok) throw new Error('Geocoding service unavailable');
  const data = await res.json();
  const results = data.results ?? [];

  if (results.length === 0) {
    // Retry globally if not found under IN
    url.searchParams.delete('countryCode');
    const globalRes = await fetch(url.toString());
    if (!globalRes.ok) throw new Error('City lookup failed');
    const globalData = await globalRes.json();
    const globalResults = globalData.results ?? [];
    if (globalResults.length === 0) {
      throw new Error(`No location found for "${query}"`);
    }
    const chosen = globalResults[0];
    return {
      city: chosen.name,
      state: chosen.admin1 ?? '',
      country: chosen.country ?? '',
      latitude: chosen.latitude,
      longitude: chosen.longitude,
    };
  }

  const exact = results.find(
    (item: { name: string }) => item.name.toLowerCase() === query.trim().toLowerCase()
  );
  const selected = exact ?? results[0];
  return {
    city: selected.name,
    state: selected.admin1 ?? '',
    country: selected.country ?? 'India',
    latitude: selected.latitude,
    longitude: selected.longitude,
  };
}

export async function fetchLiveAirQuality(loc: {
  id: string;
  city: string;
  state: string;
  country?: string;
  latitude: number;
  longitude: number;
}): Promise<CityAirSnapshot> {
  const url = new URL('https://air-quality-api.open-meteo.com/v1/air-quality');
  url.searchParams.set('latitude', String(loc.latitude));
  url.searchParams.set('longitude', String(loc.longitude));
  url.searchParams.set(
    'current',
    'pm2_5,pm10,nitrogen_dioxide,ozone,carbon_monoxide,sulphur_dioxide'
  );
  url.searchParams.set('hourly', 'pm2_5,pm10');
  url.searchParams.set('forecast_days', '1');
  url.searchParams.set('timezone', 'auto');

  const res = await fetch(url.toString());
  if (!res.ok) throw new Error('Air quality feed unavailable');
  const data = await res.json();
  const current = data.current;
  if (!current) throw new Error('Current readings missing');

  // Open-Meteo carbon_monoxide is in µg/m³; Indian NAQI CO is in mg/m³
  const coMg =
    typeof current.carbon_monoxide === 'number'
      ? Number((current.carbon_monoxide / 1000).toFixed(2))
      : undefined;

  const pollutants: Partial<Record<PollutantKey, number>> = {
    'PM2.5': typeof current.pm2_5 === 'number' ? Math.round(current.pm2_5) : undefined,
    PM10: typeof current.pm10 === 'number' ? Math.round(current.pm10) : undefined,
    NO2:
      typeof current.nitrogen_dioxide === 'number'
        ? Math.round(current.nitrogen_dioxide)
        : undefined,
    O3: typeof current.ozone === 'number' ? Math.round(current.ozone) : undefined,
    CO: coMg,
    SO2:
      typeof current.sulphur_dioxide === 'number'
        ? Math.round(current.sulphur_dioxide)
        : undefined,
  };

  const naqi = calculateNaqi(pollutants);

  const times: string[] = data.hourly?.time ?? [];
  const pm25Series: number[] = data.hourly?.pm2_5 ?? [];
  const pm10Series: number[] = data.hourly?.pm10 ?? [];

  const hourly: HourlyPoint[] = times.slice(0, 24).map((iso, idx) => {
    const hourNum = Number(iso.slice(11, 13)) || idx;
    const pm25 = Math.round(pm25Series[idx] ?? pollutants['PM2.5'] ?? 35);
    const pm10 = Math.round(pm10Series[idx] ?? pollutants.PM10 ?? 65);
    return {
      time: iso.slice(11, 16),
      label: formatHourLabel(hourNum),
      hourIndex: hourNum,
      pm25,
      pm10,
      aqi: calculateNaqi({ 'PM2.5': pm25, PM10: pm10 }).aqi,
    };
  });

  const bestWindow = computeBestWindow(hourly);

  return {
    id: loc.id,
    city: loc.city,
    state: loc.state,
    country: loc.country ?? 'India',
    latitude: loc.latitude,
    longitude: loc.longitude,
    pollutants,
    naqi,
    hourly,
    bestWindow,
    summary: composeSummary(loc.city, loc.state, naqi.aqi, bestWindow.timeLabel),
    source: 'live',
    updatedAt: current.time ? current.time.replace('T', ' ') : 'Live',
  };
}
