// Strict TypeScript contracts matching FastAPI Pydantic v2 schemas in backend/app/schemas/

export type NaqiCategory =
  | 'Good'
  | 'Satisfactory'
  | 'Moderate'
  | 'Poor'
  | 'Very Poor'
  | 'Severe';

export interface UserResponse {
  id: number;
  email: string;
  full_name: string;
  is_active: boolean;
}

export interface TokenResponse {
  access_token: string;
  token_type: string;
}

export interface LocationCandidate {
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

export interface LocationSearchResponse {
  success: boolean;
  query: string;
  cached: boolean;
  count: number;
  results: LocationCandidate[];
}

export interface ReverseGeocodeResponse {
  success: boolean;
  cached: boolean;
  location: LocationCandidate;
}

export interface StationLatestReading {
  pollutant: string;
  value: number | null;
  unit: string;
  observed_at?: string | null;
  sensor_id?: string | null;
}

export interface MonitoringStation {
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
  locality?: string | null;
  is_monitor?: boolean | null;
  is_mobile?: boolean | null;
  available_pollutants: string[];
  sensors_count: number;
  reporting_pollutants: string[];
  latest_measurements: Record<string, StationLatestReading>;
  latest_measurement_at?: string | null;
  metadata_last_seen_at?: string | null;
  measurement_age_hours?: number | null;
  data_availability_status: string;
  is_reporting_usable_data: boolean;
  coverage_ratio: number;
  aqi_methodology_note: string;
}

export interface ProviderDiscoveryStatus {
  provider: string;
  status: string;
  stations_found: number;
  stations_within_radius: number;
  skipped_missing_coordinates: number;
  message: string;
}

export interface NearbyStationsResponse {
  success: boolean;
  search_coordinates: { latitude: number; longitude: number };
  radius_km: number;
  limit: number;
  total_stations: number;
  usable_stations_count: number;
  providers: ProviderDiscoveryStatus[];
  stations: MonitoringStation[];
  data_quality_notice: string;
}

export interface PollutantsSnapshot {
  pm25?: number | null;
  pm10?: number | null;
  nitrogen_dioxide?: number | null;
  ozone?: number | null;
  carbon_monoxide?: number | null;
  carbon_monoxide_mg?: number | null;
  sulphur_dioxide?: number | null;
}

export interface NAQIBreakdown {
  aqi: number;
  category: NaqiCategory | string;
  dominant_pollutant: string;
  health_message: string;
  pollutant_indices: Record<string, number>;
}

export interface CurrentAirQualityResponse {
  success: boolean;
  source: string;
  selected_source: string;
  location: {
    location_id?: number | null;
    latitude: number;
    longitude: number;
    city?: string | null;
    state?: string | null;
    country?: string | null;
  };
  time?: string | null;
  pollutants: PollutantsSnapshot;
  additional_pollutants: Record<string, { value: number; unit: string; observed_at?: string | null }>;
  naqi?: NAQIBreakdown | null;
  naqi_requirements_met: boolean;
  station_distance_km?: number | null;
  station_info?: {
    station_id?: string;
    provider_station_id?: string;
    station_name?: string;
    provider?: string;
    upstream_provider?: string | null;
    owner?: string | null;
    measurement_age_hours?: number | null;
  } | null;
  data_freshness: string;
  data_quality_status: string;
}

export interface DateRangeSpan {
  start: string;
  end: string;
}

export interface PollutantCoverageItem {
  pollutant: string;
  record_count: number;
  missing_flagged_count: number;
  covered_days: number;
  expected_days: number;
  coverage_ratio: number;
  available_date_ranges: DateRangeSpan[];
  missing_date_ranges: DateRangeSpan[];
  earliest_observed_at?: string | null;
  latest_observed_at?: string | null;
  is_fresh: boolean;
}

export interface StationCoverageItem {
  station_id: number;
  provider: string;
  provider_station_id: string;
  station_name: string;
  monitor_type: string;
  record_count: number;
  pollutants: string[];
  earliest_observed_at?: string | null;
  latest_observed_at?: string | null;
}

export interface ProviderCoverageItem {
  provider: string;
  observation_category: string;
  record_count: number;
  pollutants: string[];
  earliest_observed_at?: string | null;
  latest_observed_at?: string | null;
  last_successful_ingestion_at?: string | null;
  latest_job_id?: string | null;
  latest_job_status?: string | null;
  last_error_message?: string | null;
}

export interface DataAvailabilityResponse {
  success: boolean;
  location_id?: number | null;
  location_name?: string | null;
  latitude?: number | null;
  longitude?: number | null;
  data_type: 'ground_station' | 'gridded_modelled' | 'forecast';
  cache_policy: 'historical' | 'current' | 'forecast';
  preferred_source?: string | null;
  requested_start_date: string;
  requested_end_date: string;
  requested_pollutants: string[];
  cache_status: 'complete_hit' | 'partial_hit' | 'cache_miss' | 'stale';
  data_freshness: 'fresh' | 'stale' | 'missing';
  freshness_threshold_minutes: number;
  latest_observation_age_minutes?: number | null;
  last_successful_ingestion_at?: string | null;
  available_date_ranges: DateRangeSpan[];
  missing_date_ranges: DateRangeSpan[];
  available_pollutants: string[];
  missing_pollutants: string[];
  record_counts: Record<string, number>;
  per_pollutant: PollutantCoverageItem[];
  station_coverage: StationCoverageItem[];
  provider_coverage: ProviderCoverageItem[];
  notes: string[];
}

export interface EnsureDataResponse {
  success: boolean;
  cache_decision: string;
  external_calls_made: boolean;
  is_stale_or_partial: boolean;
  triggered_job_ids: string[];
  provider_warnings: string[];
  availability: DataAvailabilityResponse;
  observations_count: number;
}

export interface ProviderIngestionReport {
  provider: string;
  dataset_kind: string;
  fetch_status: string;
  records_upserted: number;
  requested_start_at: string;
  requested_end_at: string;
  downloaded_start_at?: string | null;
  downloaded_end_at?: string | null;
  missing_date_ranges: Array<{ start: string; end: string }>;
  error_message?: string | null;
  last_successful_ingestion_at?: string | null;
}

export interface IngestionJobResponse {
  success: boolean;
  job_id: string;
  status: string;
  location_id: number;
  location_name: string;
  latitude: number;
  longitude: number;
  start_date: string;
  end_date: string;
  stations_discovered: number;
  total_records_upserted: number;
  providers: ProviderIngestionReport[];
  message: string;
}

export interface PaginationMeta {
  page: number;
  page_size: number;
  total_records: number;
  total_pages: number;
}

export interface HistoricalPollutantPoint {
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

export interface HistoricalAirQualityResponse {
  success: boolean;
  location_id?: number | null;
  location_name?: string | null;
  latitude?: number | null;
  longitude?: number | null;
  start_date: string;
  end_date: string;
  data_type: 'ground_station' | 'gridded_modelled';
  aggregation: 'raw' | 'hourly' | 'daily';
  cache_decision: string;
  is_stale_or_partial: boolean;
  warnings: string[];
  pagination: PaginationMeta;
  availability: Partial<DataAvailabilityResponse>;
  data: HistoricalPollutantPoint[];
}

export interface HistoricalWeatherPoint {
  timestamp: string;
  temperature_2m?: number | null;
  relative_humidity_2m?: number | null;
  wind_speed_10m?: number | null;
  wind_direction_10m?: number | null;
  surface_pressure?: number | null;
  precipitation?: number | null;
  wind_speed_unit: string;
  source: string;
}

export interface HistoricalWeatherResponse {
  success: boolean;
  location_id?: number | null;
  location_name?: string | null;
  start_date: string;
  end_date: string;
  aggregation: 'hourly' | 'daily';
  data_source: string;
  is_stale_or_partial: boolean;
  warnings: string[];
  pagination: PaginationMeta;
  data: HistoricalWeatherPoint[];
}

export interface ForecastItem {
  time: string;
  pollutants: {
    pm25?: number | null;
    pm10?: number | null;
    nitrogen_dioxide?: number | null;
    ozone?: number | null;
    carbon_monoxide?: number | null;
    sulphur_dioxide?: number | null;
  };
  aqi?: number | null;
  category?: string | null;
  dominant_pollutant?: string | null;
  health_message?: string | null;
}

export interface ForecastResponse {
  success: boolean;
  message: string;
  data_category: string;
  source: string;
  model_note: string;
  external_forecast_sufficiency: {
    is_sufficient: boolean;
    available_hours: number;
    pm25_coverage_ratio?: number;
    pm10_coverage_ratio?: number;
    reason?: string;
    notes?: string[];
  };
  location: {
    location_id?: number | null;
    latitude: number;
    longitude: number;
    city?: string | null;
  };
  forecast_hours: number;
  data: ForecastItem[];
}

export interface DashboardAirQualityResponse {
  success: boolean;
  selected_location: {
    location_id?: number | null;
    name?: string;
    display_name?: string | null;
    city?: string | null;
    district?: string | null;
    state?: string | null;
    country?: string | null;
    latitude: number;
    longitude: number;
    location_type?: string;
  };
  current_air_quality?: {
    source: string;
    selected_source: string;
    time?: string | null;
    pollutants: PollutantsSnapshot;
    additional_pollutants: Record<string, { value: number; unit: string; observed_at?: string | null }>;
    naqi?: NAQIBreakdown | null;
    naqi_requirements_met: boolean;
    station_distance_km?: number | null;
    data_freshness?: string;
    data_quality_status?: string;
  } | null;
  nearby_stations_summary: {
    total_stations: number;
    usable_stations_count: number;
    providers?: ProviderDiscoveryStatus[];
    stations: MonitoringStation[];
  };
  historical_trend_summary: {
    start_date: string;
    end_date: string;
    aggregation: string;
    points: HistoricalPollutantPoint[];
  };
  forecast_summary?: {
    data_category: string;
    source: string;
    forecast_hours: number;
    min_predicted_aqi?: number | null;
    max_predicted_aqi?: number | null;
    hourly: ForecastItem[];
  } | null;
  data_availability: Partial<DataAvailabilityResponse>;
  data_quality_notices: string[];
}

export interface MlModelStatusResponse {
  success: boolean;
  anomaly_model: {
    model_name: string;
    version?: string | null;
    model_status: string;
    training_geography: string;
    training_period?: {
      train_start?: string | null;
      train_end?: string | null;
      validation_end?: string | null;
      final_test_end?: string | null;
      split_policy?: string | null;
      trained_samples?: number | null;
    } | null;
    features: string[];
    feature_groups?: string[];
    evaluation_metrics?: {
      verified_evaluation_status?: string;
      verified_metrics?: Record<string, number> | null;
      unsupervised_holdout_summary?: Record<string, unknown> | null;
      limitations?: string[];
    };
    artifact_path?: string;
    applicable_locations?: string[];
  };
  forecast_strategy?: {
    primary_provider: string;
    local_ml_fallback_model: string;
    policy: string;
  };
  applicability_assessment?: {
    is_applicable: boolean;
    applicability_status: string;
    geography_validated: boolean;
    distance_from_training_center_km?: number | null;
    warnings: string[];
  } | null;
}

export interface AnomalyHourResult {
  index?: number;
  time?: string;
  timestamp?: string;
  pm25?: number | null;
  pm10?: number | null;
  aqi?: number | null;
  is_anomaly: boolean;
  risk_level: 'Normal' | 'Watch' | 'Anomaly' | string;
  anomaly_score: number;
  anomaly_category?: string;
  drivers: string[];
}

export interface AnomalyDetectResult {
  current_status: {
    is_anomaly: boolean;
    risk_level: string;
    anomaly_score: number;
    anomaly_category?: string;
    verification_status?: string;
    pm25?: number | null;
    pm10?: number | null;
    drivers: string[];
    summary: string;
  };
  anomaly_count: number;
  anomalous_hours: AnomalyHourResult[];
  hourly_results: AnomalyHourResult[];
  peak_anomaly?: AnomalyHourResult | null;
  model_info?: {
    algorithm: string;
    n_estimators: number;
    contamination: number;
  };
  physical_consistency_checks?: {
    flags_count: number;
    flags: Array<{
      timestamp?: string | null;
      station_id?: string | null;
      issues: string[];
    }>;
    note?: string;
  };
  model_applicability?: {
    is_applicable: boolean;
    applicability_status: string;
    geography_validated?: boolean;
    distance_from_training_center_km?: number | null;
    warnings?: string[];
  };
  stored_record_ids?: number[];
}

export interface AnomalyHistoryRecord {
  id: number;
  timestamp: string | null;
  location: {
    location?: string | null;
    city?: string | null;
    state?: string | null;
    latitude?: number | null;
    longitude?: number | null;
  };
  station_id: string;
  observed_pollutants: {
    pm25?: number | null;
    pm10?: number | null;
    no2?: number | null;
    o3?: number | null;
    co_mg?: number | null;
    so2?: number | null;
  };
  anomaly_score: number;
  score_threshold_used: number;
  risk_level: string;
  anomaly_category: string;
  detection_status: string;
  drivers: string[];
  is_confirmed_incident: boolean;
  verification_status: 'pending' | 'verified' | 'rejected';
  verification_label?: string | null;
  verification_notes?: string | null;
  verification_evidence?: string | null;
  verified_by?: string | null;
  verified_at?: string | null;
  detected_at?: string | null;
}

export interface IndoorSimulateRequest {
  outdoor_pm25: number;
  outdoor_pm10?: number | null;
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
  duration_minutes: number;
  step_minutes?: number;
  initial_indoor_pm25?: number | null;
}

export interface IndoorSimulateData {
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
  timeline: Array<{
    minute: number;
    pm25: number;
    pm10: number;
    aqi: number;
  }>;
}

export interface PurifierRecommendRequest {
  outdoor_pm25: number;
  outdoor_pm10?: number | null;
  outdoor_no2?: number | null;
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
  max_noise_db?: number | null;
  top_k?: number;
}

export interface PurifierRecommendationItem {
  id: string;
  name: string;
  tier: string;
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

export interface PurifierRecommendData {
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
