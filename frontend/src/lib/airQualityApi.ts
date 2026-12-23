import { calculateNaqi, type NAQIResult, type PollutantKey } from './naqi';

export interface HourlyPoint {
  time: string;
  label: string;
  hourIndex: number;
  pm25: number;
  pm10: number;
  aqi: number;
  no2?: number;
  o3?: number;
  coMg?: number;
  so2?: number;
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
  selectedSource?: string;
  stationName?: string;
  stationDistanceKm?: number | null;
  dataFreshness?: 'fresh' | 'stale' | 'fallback';
  dataQualityStatus?: string;
  naqiRequirementsMet?: boolean;
  additionalPollutants?: Record<string, { value: number; unit: string; observed_at?: string }>;
}

export interface NearbyStationItem {
  station_id: string;
  provider_station_id: string;
  station_name: string;
  provider: string;
  upstream_provider?: string | null;
  owner?: string | null;
  source_type: string;
  latitude: number;
  longitude: number;
  distance_km: number;
  city?: string | null;
  state?: string | null;
  is_monitor?: boolean | null;
  is_mobile?: boolean | null;
  available_pollutants: string[];
  sensors_count: number;
  reporting_pollutants: string[];
  latest_measurements: Record<
    string,
    { pollutant: string; value: number | null; unit: string; observed_at?: string | null }
  >;
  latest_measurement_at?: string | null;
  metadata_last_seen_at?: string | null;
  measurement_age_hours?: number | null;
  data_availability_status: string;
  is_reporting_usable_data: boolean;
  coverage_ratio: number;
}

export interface NearbyStationsResult {
  search_coordinates: { latitude: number; longitude: number };
  radius_km: number;
  total_stations: number;
  usable_stations_count: number;
  providers: Array<{
    provider: string;
    status: string;
    stations_within_radius: number;
    message: string;
  }>;
  stations: NearbyStationItem[];
  data_quality_notice: string;
}

export interface DataAvailabilityReport {
  location_id?: number | null;
  location_name?: string | null;
  data_type: 'ground_station' | 'gridded_modelled' | 'forecast';
  cache_policy: 'historical' | 'current' | 'forecast';
  cache_status: 'complete_hit' | 'partial_hit' | 'cache_miss' | 'stale';
  data_freshness: 'fresh' | 'stale' | 'missing';
  latest_observation_age_minutes?: number | null;
  available_date_ranges: Array<{ start: string; end: string }>;
  missing_date_ranges: Array<{ start: string; end: string }>;
  available_pollutants: string[];
  missing_pollutants: string[];
  record_counts: Record<string, number>;
  notes: string[];
}

export interface HistoricalSeriesPoint {
  timestamp: string;
  pollutant: string;
  value: number;
  unit: string;
  min_value: number;
  max_value: number;
  sample_count: number;
  provider: string;
  observation_category: string;
  station_id?: number | null;
  station_name?: string | null;
}

export interface HistoricalAirQualityResult {
  location_id?: number | null;
  location_name?: string | null;
  start_date: string;
  end_date: string;
  data_type: 'ground_station' | 'gridded_modelled';
  aggregation: 'raw' | 'hourly' | 'daily';
  cache_decision: string;
  is_stale_or_partial: boolean;
  warnings: string[];
  pagination: { page: number; page_size: number; total_records: number; total_pages: number };
  availability: Partial<DataAvailabilityReport>;
  data: HistoricalSeriesPoint[];
}

export interface WeatherHistoryPoint {
  timestamp: string;
  temperature_2m?: number | null;
  relative_humidity_2m?: number | null;
  wind_speed_10m?: number | null;
  wind_direction_10m?: number | null;
  precipitation?: number | null;
  wind_speed_unit: string;
  source: string;
}

export interface WeatherHistoryResult {
  data_source: string;
  is_stale_or_partial: boolean;
  warnings: string[];
  data: WeatherHistoryPoint[];
}

export interface MlModelStatusResult {
  anomaly_model: {
    model_name: string;
    version?: string | null;
    model_status: string;
    training_geography: string;
    features: string[];
  };
  applicability_assessment?: {
    is_applicable: boolean;
    applicability_status: string;
    geography_validated: boolean;
    distance_from_training_center_km?: number | null;
    warnings: string[];
  } | null;
}

export interface IngestionJobStatusResult {
  job_id: string;
  status: string;
  total_records_upserted: number;
  providers: Array<{
    provider: string;
    fetch_status: string;
    records_upserted: number;
    error_message?: string | null;
  }>;
  message: string;
}

export interface AnomalyStatus {
  is_anomaly: boolean;
  risk_level: 'Normal' | 'Watch' | 'Anomaly';
  anomaly_score: number;
  pm25: number;
  pm10: number;
  drivers: string[];
  summary: string;
}

export interface HourlyAnomalyPoint {
  index: number;
  time: string;
  pm25: number;
  pm10: number;
  aqi: number | null;
  is_anomaly: boolean;
  risk_level: 'Normal' | 'Watch' | 'Anomaly';
  anomaly_score: number;
  drivers: string[];
}

export interface AnomalyReport {
  engineSource: 'backend-iforest' | 'local-fallback';
  current_status: AnomalyStatus;
  anomaly_count: number;
  anomalous_hours: HourlyAnomalyPoint[];
  hourly_results: HourlyAnomalyPoint[];
  peak_anomaly: HourlyAnomalyPoint;
  model_info?: {
    algorithm: string;
    n_estimators: number;
    contamination: number;
    validation_metrics?: Record<string, number>;
  };
}

export interface IndoorSimulationRequest {
  outdoor_pm25: number;
  outdoor_pm10?: number;
  room_area_sqft: number;
  ceiling_height_ft: number;
  windows_open: boolean;
  windows_count: number;
  ventilation_type: 'natural' | 'mechanical' | 'mixed';
  purifier_cadr: number;
  occupants: number;
  cooking_inside: boolean;
  smoking_inside: boolean;
  safe_pm25_target: number;
  duration_minutes?: number;
}

export interface IndoorSimulationPoint {
  minute: number;
  pm25: number;
  pm10: number;
  aqi: number;
}

export interface IndoorSimulationResponse {
  engineSource: 'backend-engine' | 'local-fallback';
  room_volume_m3: number;
  ach_ventilation: number;
  ach_purifier: number;
  total_ach_pm25: number;
  penetration_factor: number;
  indoor_emission_pm25_ug_m3_hr: number;
  initial_pm25: number;
  final_pm25: number;
  final_pm10: number;
  final_aqi: number;
  steady_state_pm25: number;
  meets_target: boolean;
  time_to_safe_minutes: number | null;
  ventilation_verdict: string;
  guidance: string;
  timeline: IndoorSimulationPoint[];
}

export interface PurifierRecommendationItem {
  id: string;
  name: string;
  tier: 'budget' | 'mid' | 'premium';
  cadr_m3_hr: number;
  quiet_cadr_m3_hr: number;
  coverage_sqft: number;
  filter_stack: string;
  has_heavy_carbon: boolean;
  noise_db_range: string;
  max_noise_db: number;
  power_watts: number;
  price_band_inr: string;
  match_score: number;
  effective_ach: number;
  projected_60min_pm25: number;
  projected_60min_aqi: number;
  steady_state_pm25: number;
  time_to_safe_minutes: number | null;
  meets_target: boolean;
  recommended_schedule: string;
  reasons: string[];
}

export interface PurifierRecommendationResponse {
  engineSource: 'backend-engine' | 'local-fallback';
  sizing: {
    room_volume_m3: number;
    minimum_cadr_m3_hr: number;
    optimal_cadr_m3_hr: number;
    target_ach: number;
  };
  needs_activated_carbon: boolean;
  filter_requirements: string[];
  summary: string;
  baseline_no_purifier_pm25?: number;
  recommendations: PurifierRecommendationItem[];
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
    const factor = (1 - Math.cos(phase)) / 2;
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

export interface LocationSearchResult {
  name: string;
  display_name?: string | null;
  city?: string | null;
  district?: string | null;
  state?: string | null;
  country: string;
  country_code: string;
  latitude: number;
  longitude: number;
  location_type: string;
  provider: string;
  relevance_score: number;
}

function formatResolvedLocationName(item: LocationSearchResult): string {
  const name = item.name?.trim() ?? '';
  const city = item.city?.trim() ?? '';
  if (name && city && name.toLowerCase() !== city.toLowerCase()) {
    return `${name}, ${city}`;
  }
  return name || city || 'India';
}

export async function searchLocationSuggestions(
  query: string,
  limit = 5
): Promise<LocationSearchResult[]> {
  const trimmed = query.trim();
  if (trimmed.length < 2) return [];
  const res = await fetch(
    `/api/v1/location/search?q=${encodeURIComponent(trimmed)}&limit=${limit}&country_code=IN`
  );
  if (!res.ok) return [];
  const json = await res.json();
  return json.results ?? [];
}

export async function reverseGeocodeCoordinates(
  latitude: number,
  longitude: number
): Promise<{
  city: string;
  state: string;
  country: string;
  latitude: number;
  longitude: number;
}> {
  const res = await fetch(
    `/api/v1/location/reverse?latitude=${encodeURIComponent(String(latitude))}&longitude=${encodeURIComponent(String(longitude))}`
  );
  if (!res.ok) {
    throw new Error('Unable to resolve your current coordinates');
  }
  const json = await res.json();
  const loc: LocationSearchResult = json.location;
  return {
    city: formatResolvedLocationName(loc),
    state: loc.state ?? '',
    country: loc.country ?? 'India',
    latitude: loc.latitude,
    longitude: loc.longitude,
  };
}

export async function geocodeCity(query: string): Promise<{
  city: string;
  state: string;
  country: string;
  latitude: number;
  longitude: number;
}> {
  try {
    const controller = new AbortController();
    const timer = window.setTimeout(() => controller.abort(), 5000);
    const backendRes = await fetch(
      `/api/v1/location/search?q=${encodeURIComponent(query.trim())}&limit=1&country_code=IN`,
      { signal: controller.signal }
    );
    window.clearTimeout(timer);
    if (backendRes.ok) {
      const json = await backendRes.json();
      const first: LocationSearchResult | undefined = json.results?.[0];
      if (first) {
        return {
          city: formatResolvedLocationName(first),
          state: first.state ?? '',
          country: first.country ?? 'India',
          latitude: first.latitude,
          longitude: first.longitude,
        };
      }
    } else if (backendRes.status === 404) {
      throw new Error(`No location found for "${query}"`);
    }
  } catch (err) {
    if (err instanceof Error && err.message.startsWith('No location found')) {
      throw err;
    }
    // Fall back to direct Open-Meteo geocoding if backend is offline
  }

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

async function fetchBackendAirQuality(
  loc: {
    id: string;
    city: string;
    state: string;
    country?: string;
    latitude: number;
    longitude: number;
  },
  options?: { stationId?: string; signal?: AbortSignal }
): Promise<CityAirSnapshot | null> {
  try {
    const controller = new AbortController();
    const onExternalAbort = () => controller.abort();
    options?.signal?.addEventListener('abort', onExternalAbort, { once: true });
    const timer = window.setTimeout(() => controller.abort(), 9000);
    const stationQuery = options?.stationId
      ? `&station_id=${encodeURIComponent(options.stationId)}`
      : '';
    const [curRes, fcRes] = await Promise.all([
      fetch(
        `/api/v1/air-quality/current?latitude=${loc.latitude}&longitude=${loc.longitude}&city=${encodeURIComponent(loc.city)}${stationQuery}`,
        { signal: controller.signal }
      ),
      fetch(
        `/api/v1/forecast/?latitude=${loc.latitude}&longitude=${loc.longitude}&hours=24&city=${encodeURIComponent(loc.city)}`,
        { signal: controller.signal }
      ),
    ]);
    window.clearTimeout(timer);
    options?.signal?.removeEventListener('abort', onExternalAbort);

    if (!curRes.ok || !fcRes.ok) return null;
    const curJson = await curRes.json();
    const fcJson = await fcRes.json();

    const p = curJson.pollutants ?? {};
    const pollutants: Partial<Record<PollutantKey, number>> = {
      'PM2.5': typeof p.pm25 === 'number' ? Math.round(p.pm25) : undefined,
      PM10: typeof p.pm10 === 'number' ? Math.round(p.pm10) : undefined,
      NO2: typeof p.nitrogen_dioxide === 'number' ? Math.round(p.nitrogen_dioxide) : undefined,
      O3: typeof p.ozone === 'number' ? Math.round(p.ozone) : undefined,
      CO: typeof p.carbon_monoxide_mg === 'number' ? p.carbon_monoxide_mg : undefined,
      SO2: typeof p.sulphur_dioxide === 'number' ? Math.round(p.sulphur_dioxide) : undefined,
    };

    const naqi =
      curJson.naqi && typeof curJson.naqi.aqi === 'number'
        ? {
            aqi: curJson.naqi.aqi,
            category: curJson.naqi.category,
            dominantPollutant: curJson.naqi.dominant_pollutant,
            healthMessage: curJson.naqi.health_message,
            pollutantIndices: curJson.naqi.pollutant_indices ?? {},
          }
        : calculateNaqi(pollutants);
    const forecastList: Array<{
      time: string;
      pollutants: {
        pm25?: number;
        pm10?: number;
        nitrogen_dioxide?: number;
        ozone?: number;
        carbon_monoxide?: number;
        sulphur_dioxide?: number;
      };
      aqi?: number;
    }> = fcJson.data ?? [];

    const hourly: HourlyPoint[] = forecastList.slice(0, 24).map((item, idx) => {
      const hourNum = Number(item.time.slice(11, 13)) || idx;
      const pm25 = Math.round(item.pollutants?.pm25 ?? pollutants['PM2.5'] ?? 35);
      const pm10 = Math.round(item.pollutants?.pm10 ?? pollutants.PM10 ?? 65);
      return {
        time: item.time.slice(11, 16),
        label: formatHourLabel(hourNum),
        hourIndex: hourNum,
        pm25,
        pm10,
        aqi: item.aqi ?? calculateNaqi({ 'PM2.5': pm25, PM10: pm10 }).aqi,
        no2: item.pollutants?.nitrogen_dioxide,
        o3: item.pollutants?.ozone,
        coMg:
          typeof item.pollutants?.carbon_monoxide === 'number'
            ? Number((item.pollutants.carbon_monoxide / 1000).toFixed(2))
            : undefined,
        so2: item.pollutants?.sulphur_dioxide,
      };
    });

    if (hourly.length === 0) return null;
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
      source: curJson.data_freshness === 'stale' ? 'fallback' : 'live',
      updatedAt: curJson.time ? String(curJson.time).replace('T', ' ') : 'Live',
      selectedSource: curJson.selected_source ?? curJson.source,
      stationName: curJson.station_info?.station_name,
      stationDistanceKm: curJson.station_distance_km ?? null,
      dataFreshness: curJson.data_freshness === 'stale' ? 'stale' : 'fresh',
      dataQualityStatus: curJson.data_quality_status,
      naqiRequirementsMet: curJson.naqi_requirements_met ?? true,
      additionalPollutants: curJson.additional_pollutants ?? {},
    };
  } catch (err) {
    if ((err as Error)?.name === 'AbortError' && options?.signal?.aborted) {
      throw err;
    }
    return null;
  }
}

export async function fetchLiveAirQuality(
  loc: {
    id: string;
    city: string;
    state: string;
    country?: string;
    latitude: number;
    longitude: number;
  },
  options?: { stationId?: string; signal?: AbortSignal }
): Promise<CityAirSnapshot> {
  const viaBackend = await fetchBackendAirQuality(loc, options);
  if (viaBackend) return viaBackend;

  const url = new URL('https://air-quality-api.open-meteo.com/v1/air-quality');
  url.searchParams.set('latitude', String(loc.latitude));
  url.searchParams.set('longitude', String(loc.longitude));
  url.searchParams.set(
    'current',
    'pm2_5,pm10,nitrogen_dioxide,ozone,carbon_monoxide,sulphur_dioxide'
  );
  url.searchParams.set(
    'hourly',
    'pm2_5,pm10,nitrogen_dioxide,ozone,carbon_monoxide,sulphur_dioxide'
  );
  url.searchParams.set('forecast_days', '1');
  url.searchParams.set('timezone', 'auto');

  const res = await fetch(url.toString(), { signal: options?.signal });
  if (!res.ok) throw new Error('Air quality feed unavailable');
  const data = await res.json();
  const current = data.current;
  if (!current) throw new Error('Current readings missing');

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
  const no2Series: number[] = data.hourly?.nitrogen_dioxide ?? [];
  const o3Series: number[] = data.hourly?.ozone ?? [];
  const coSeries: number[] = data.hourly?.carbon_monoxide ?? [];
  const so2Series: number[] = data.hourly?.sulphur_dioxide ?? [];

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
      no2: typeof no2Series[idx] === 'number' ? no2Series[idx] : undefined,
      o3: typeof o3Series[idx] === 'number' ? o3Series[idx] : undefined,
      coMg:
        typeof coSeries[idx] === 'number'
          ? Number((coSeries[idx] / 1000).toFixed(2))
          : undefined,
      so2: typeof so2Series[idx] === 'number' ? so2Series[idx] : undefined,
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

function localAnomalyFallback(
  snapshot: CityAirSnapshot,
  overridePm25?: number
): AnomalyReport {
  const pm25Values = snapshot.hourly.map((h) => h.pm25);
  const mean = pm25Values.reduce((a, b) => a + b, 0) / Math.max(pm25Values.length, 1);
  const variance =
    pm25Values.reduce((a, b) => a + (b - mean) ** 2, 0) / Math.max(pm25Values.length, 1);
  const std = Math.max(Math.sqrt(variance), 10);

  const hourly_results: HourlyAnomalyPoint[] = snapshot.hourly.map((hr, idx) => {
    const prev = idx > 0 ? snapshot.hourly[idx - 1].pm25 : hr.pm25;
    const z = (hr.pm25 - mean) / std;
    const delta = hr.pm25 - prev;
    const isAnom = z > 1.85 || delta > 35 || hr.pm25 >= 180;
    const risk: 'Normal' | 'Watch' | 'Anomaly' = isAnom
      ? 'Anomaly'
      : z > 1.15 || hr.pm25 >= 110
        ? 'Watch'
        : 'Normal';
    return {
      index: idx,
      time: hr.time,
      pm25: hr.pm25,
      pm10: hr.pm10,
      aqi: hr.aqi,
      is_anomaly: isAnom,
      risk_level: risk,
      anomaly_score: Number((0.08 - Math.max(0, z) * 0.06).toFixed(4)),
      drivers: isAnom
        ? [`Elevated PM2.5 (${hr.pm25} µg/m³) relative to 24h curve`]
        : ['Within expected diurnal pollutant pattern'],
    };
  });

  const curPm25 = overridePm25 ?? (snapshot.pollutants['PM2.5'] ?? 45);
  const curZ = (curPm25 - mean) / std;
  const curAnom = curZ > 1.85 || curPm25 >= 180;
  const curRisk: 'Normal' | 'Watch' | 'Anomaly' = curAnom
    ? 'Anomaly'
    : curZ > 1.15 || curPm25 >= 110
      ? 'Watch'
      : 'Normal';

  return {
    engineSource: 'local-fallback',
    current_status: {
      is_anomaly: curAnom,
      risk_level: curRisk,
      anomaly_score: Number((0.08 - Math.max(0, curZ) * 0.06).toFixed(4)),
      pm25: curPm25,
      pm10: snapshot.pollutants.PM10 ?? Math.round(curPm25 * 1.75),
      drivers: curAnom
        ? [`Sharp PM2.5 spike (${curPm25} µg/m³ vs ${Math.round(mean)} µg/m³ 24h avg)`]
        : ['Current readings align with local 24h baseline'],
      summary: curAnom
        ? `Unusual PM2.5 spike detected (${curPm25} µg/m³).`
        : 'Current reading follows expected urban diurnal pattern.',
    },
    anomaly_count: hourly_results.filter((h) => h.is_anomaly).length,
    anomalous_hours: hourly_results.filter((h) => h.is_anomaly),
    hourly_results,
    peak_anomaly: hourly_results.reduce(
      (min, curr) => (curr.anomaly_score < min.anomaly_score ? curr : min),
      hourly_results[0]
    ),
  };
}

export async function detectAirAnomalies(
  snapshot: CityAirSnapshot,
  overrideCurrent?: { pm25: number; pm10: number; no2?: number; co_mg?: number }
): Promise<AnomalyReport> {
  try {
    const currentPayload = {
      time: snapshot.hourly[0]?.time ?? '12:00',
      pm25: overrideCurrent?.pm25 ?? (snapshot.pollutants['PM2.5'] ?? 45),
      pm10: overrideCurrent?.pm10 ?? (snapshot.pollutants.PM10 ?? 80),
      no2: overrideCurrent?.no2 ?? snapshot.pollutants.NO2,
      o3: snapshot.pollutants.O3,
      co_mg: overrideCurrent?.co_mg ?? snapshot.pollutants.CO,
      so2: snapshot.pollutants.SO2,
      aqi: snapshot.naqi.aqi,
    };

    const hourlyPayload = snapshot.hourly.map((hr) => ({
      time: hr.time,
      pm25: hr.pm25,
      pm10: hr.pm10,
      no2: hr.no2 ?? snapshot.pollutants.NO2,
      o3: hr.o3 ?? snapshot.pollutants.O3,
      co_mg: hr.coMg ?? snapshot.pollutants.CO,
      so2: hr.so2 ?? snapshot.pollutants.SO2,
      aqi: hr.aqi,
    }));

    const res = await fetch('/api/v1/anomalies/detect', {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({
        current: currentPayload,
        hourly: hourlyPayload,
      }),
    });
    if (!res.ok) throw new Error('Anomaly API error');
    const json = await res.json();
    return {
      engineSource: 'backend-iforest',
      ...json.data,
    };
  } catch {
    return localAnomalyFallback(snapshot, overrideCurrent?.pm25);
  }
}

export async function simulateIndoorAirApi(
  req: IndoorSimulationRequest
): Promise<IndoorSimulationResponse> {
  try {
    const res = await fetch('/api/v1/indoor/simulate', {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify(req),
    });
    if (!res.ok) throw new Error('Indoor API error');
    const json = await res.json();
    return {
      engineSource: 'backend-engine',
      ...json.data,
    };
  } catch {
    // Local deterministic fallback mirroring backend/app/engines/ventilation.py
    const roomVolumeM3 = Number((req.room_area_sqft * req.ceiling_height_ft * 0.0283168).toFixed(2));
    const achVent = req.windows_open ? 2.4 : 0.35;
    const penetration = req.windows_open ? 0.92 : 0.55;
    const achPurifier = Number((req.purifier_cadr / Math.max(roomVolumeM3, 12)).toFixed(2));
    const totalLoss = achVent + achPurifier + 0.25;
    const genPm25 =
      (req.occupants * 140 + (req.cooking_inside ? 2400 : 0) + (req.smoking_inside ? 5400 : 0)) /
      Math.max(roomVolumeM3, 12);
    const steady = (req.outdoor_pm25 * achVent * penetration + genPm25) / Math.max(totalLoss, 0.2);
    const start = Math.max(8, req.outdoor_pm25 * 0.78 + (req.cooking_inside ? 18 : 0));

    const timeline: IndoorSimulationPoint[] = [];
    for (let m = 0; m <= 60; m += 5) {
      const val = Number((steady + (start - steady) * Math.exp(-totalLoss * (m / 60))).toFixed(1));
      const pm10 = Number((val * 1.65).toFixed(1));
      timeline.push({
        minute: m,
        pm25: val,
        pm10,
        aqi: calculateNaqi({ 'PM2.5': Math.round(val), PM10: Math.round(pm10) }).aqi,
      });
    }
    const finalPt = timeline[timeline.length - 1];
    return {
      engineSource: 'local-fallback',
      room_volume_m3: roomVolumeM3,
      ach_ventilation: achVent,
      ach_purifier: achPurifier,
      total_ach_pm25: Number(totalLoss.toFixed(2)),
      penetration_factor: penetration,
      indoor_emission_pm25_ug_m3_hr: Number(genPm25.toFixed(1)),
      initial_pm25: Number(start.toFixed(1)),
      final_pm25: finalPt.pm25,
      final_pm10: finalPt.pm10,
      final_aqi: finalPt.aqi,
      steady_state_pm25: Number(steady.toFixed(1)),
      meets_target: finalPt.pm25 <= req.safe_pm25_target,
      time_to_safe_minutes: finalPt.pm25 <= req.safe_pm25_target ? 35 : null,
      ventilation_verdict: finalPt.pm25 <= req.safe_pm25_target ? 'Safe Room Air' : 'Needs Filtration',
      guidance:
        finalPt.pm25 <= req.safe_pm25_target
          ? `Indoor PM2.5 drops to ${finalPt.pm25} µg/m³ in 60 min.`
          : `Seal windows and increase purifier CADR to meet ${req.safe_pm25_target} µg/m³.`,
      timeline,
    };
  }
}

export async function recommendPurifiersApi(params: {
  outdoor_pm25: number;
  outdoor_pm10?: number;
  outdoor_no2?: number;
  room_area_sqft: number;
  ceiling_height_ft: number;
  windows_open: boolean;
  windows_count: number;
  ventilation_type: 'natural' | 'mechanical' | 'mixed';
  occupants: number;
  cooking_inside: boolean;
  smoking_inside: boolean;
  safe_pm25_target: number;
  budget_tier: 'any' | 'budget' | 'mid' | 'premium';
}): Promise<PurifierRecommendationResponse> {
  try {
    const res = await fetch('/api/v1/purifier/recommend', {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify(params),
    });
    if (!res.ok) throw new Error('Purifier recommendation API error');
    const json = await res.json();
    return {
      engineSource: 'backend-engine',
      ...json.data,
    };
  } catch {
    const vol = Number((params.room_area_sqft * params.ceiling_height_ft * 0.0283168).toFixed(2));
    const minCadr = Math.max(120, Math.ceil((vol * 3.8) / 10) * 10);
    const optCadr = Math.max(200, Math.ceil((vol * 5.0) / 10) * 10);
    const needsCarbon =
      params.cooking_inside || params.smoking_inside || (params.outdoor_no2 ?? 0) >= 50;

    return {
      engineSource: 'local-fallback',
      sizing: {
        room_volume_m3: vol,
        minimum_cadr_m3_hr: minCadr,
        optimal_cadr_m3_hr: optCadr,
        target_ach: 5.0,
      },
      needs_activated_carbon: needsCarbon,
      filter_requirements: [
        'True HEPA H13/H14 (captures ≥99.95% of PM2.5)',
        ...(needsCarbon ? ['Activated Carbon bed (cooking VOCs, smoke & NO2)'] : []),
      ],
      summary: `Recommended CADR: ${minCadr}–${optCadr} m³/h for your ${params.room_area_sqft} sq ft room.`,
      recommendations: [
        {
          id: 'balanced-home-pro',
          name: 'All-Round Home HEPA + VOC Carbon',
          tier: 'mid',
          cadr_m3_hr: 380,
          quiet_cadr_m3_hr: 165,
          coverage_sqft: 410,
          filter_stack: 'Washable Pre-filter + True HEPA H13 + Activated Carbon',
          has_heavy_carbon: true,
          noise_db_range: '23 – 52 dB',
          max_noise_db: 52,
          power_watts: 42,
          price_band_inr: '₹14,000 – ₹21,000',
          match_score: 91,
          effective_ach: Number((380 / Math.max(vol, 12)).toFixed(2)),
          projected_60min_pm25: Math.max(12, Math.round(params.outdoor_pm25 * 0.25)),
          projected_60min_aqi: 45,
          steady_state_pm25: Math.max(10, Math.round(params.outdoor_pm25 * 0.18)),
          time_to_safe_minutes: 25,
          meets_target: true,
          recommended_schedule: 'Run Turbo 25 min, then Night Quiet (165 m³/h)',
          reasons: ['Meets target CADR with True HEPA H13 + Activated Carbon'],
        },
      ],
    };
  }
}

export async function fetchNearbyStationsApi(
  latitude: number,
  longitude: number,
  radiusKm: number = 25,
  limit: number = 10,
  signal?: AbortSignal
): Promise<NearbyStationsResult> {
  const res = await fetch(
    `/api/v1/location/nearby-stations?latitude=${latitude}&longitude=${longitude}&radius_km=${radiusKm}&limit=${limit}&include_latest=true`,
    { signal }
  );
  if (!res.ok) throw new Error(`Station discovery failed (${res.status})`);
  return res.json();
}

export async function fetchDataAvailabilityApi(
  params: {
    latitude: number;
    longitude: number;
    start_date: string;
    end_date: string;
    pollutants?: string[];
    data_type?: 'ground_station' | 'gridded_modelled' | 'forecast';
  },
  signal?: AbortSignal
): Promise<DataAvailabilityReport> {
  const qs = new URLSearchParams({
    latitude: String(params.latitude),
    longitude: String(params.longitude),
    start_date: params.start_date,
    end_date: params.end_date,
    data_type: params.data_type ?? 'ground_station',
  });
  if (params.pollutants?.length) {
    qs.set('pollutants', params.pollutants.join(','));
  }
  const res = await fetch(`/api/v1/data-availability?${qs.toString()}`, { signal });
  if (!res.ok) throw new Error(`Data availability check failed (${res.status})`);
  return res.json();
}

export async function ensureDataAvailabilityApi(
  payload: {
    latitude: number;
    longitude: number;
    location_name?: string;
    state?: string;
    start_date: string;
    end_date: string;
    pollutants?: string[];
    data_type?: 'ground_station' | 'gridded_modelled';
    run_in_background?: boolean;
  },
  signal?: AbortSignal
): Promise<{
  cache_decision: string;
  is_stale_or_partial: boolean;
  triggered_job_ids: string[];
  provider_warnings: string[];
  availability: DataAvailabilityReport;
}> {
  const res = await fetch('/api/v1/data-availability/ensure', {
    method: 'POST',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify(payload),
    signal,
  });
  if (!res.ok) throw new Error(`Data ensure failed (${res.status})`);
  return res.json();
}

export async function fetchIngestionJobStatusApi(
  jobId: string,
  signal?: AbortSignal
): Promise<IngestionJobStatusResult> {
  const res = await fetch(`/api/v1/ingestion/${encodeURIComponent(jobId)}`, { signal });
  if (!res.ok) throw new Error(`Ingestion job lookup failed (${res.status})`);
  return res.json();
}

export async function fetchHistoricalAirQualityApi(
  params: {
    latitude: number;
    longitude: number;
    start_date: string;
    end_date: string;
    pollutants?: string[];
    data_type?: 'ground_station' | 'gridded_modelled';
    aggregation?: 'raw' | 'hourly' | 'daily';
    ensure_fresh?: boolean;
  },
  signal?: AbortSignal
): Promise<HistoricalAirQualityResult> {
  const qs = new URLSearchParams({
    latitude: String(params.latitude),
    longitude: String(params.longitude),
    start_date: params.start_date,
    end_date: params.end_date,
    data_type: params.data_type ?? 'ground_station',
    aggregation: params.aggregation ?? 'hourly',
    ensure_fresh: String(params.ensure_fresh ?? false),
  });
  if (params.pollutants?.length) {
    qs.set('pollutants', params.pollutants.join(','));
  }
  const res = await fetch(`/api/v1/air-quality/history?${qs.toString()}`, { signal });
  if (!res.ok) throw new Error(`Historical air quality failed (${res.status})`);
  return res.json();
}

export async function fetchHistoricalWeatherApi(
  params: {
    latitude: number;
    longitude: number;
    start_date: string;
    end_date: string;
    aggregation?: 'hourly' | 'daily';
    ensure_fresh?: boolean;
  },
  signal?: AbortSignal
): Promise<WeatherHistoryResult> {
  const qs = new URLSearchParams({
    latitude: String(params.latitude),
    longitude: String(params.longitude),
    start_date: params.start_date,
    end_date: params.end_date,
    aggregation: params.aggregation ?? 'daily',
    ensure_fresh: String(params.ensure_fresh ?? true),
  });
  const res = await fetch(`/api/v1/weather/history?${qs.toString()}`, { signal });
  if (!res.ok) throw new Error(`Historical weather failed (${res.status})`);
  return res.json();
}

export async function fetchMlModelStatusApi(
  params: {
    city?: string;
    latitude?: number;
    longitude?: number;
    pollutants?: string[];
  },
  signal?: AbortSignal
): Promise<MlModelStatusResult> {
  const qs = new URLSearchParams();
  if (params.city) qs.set('city', params.city);
  if (params.latitude !== undefined) qs.set('latitude', String(params.latitude));
  if (params.longitude !== undefined) qs.set('longitude', String(params.longitude));
  if (params.pollutants?.length) qs.set('pollutants', params.pollutants.join(','));
  const res = await fetch(`/api/v1/ml/model-status?${qs.toString()}`, { signal });
  if (!res.ok) throw new Error(`ML model status failed (${res.status})`);
  return res.json();
}
