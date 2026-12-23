export interface SeverityTheme {
  label: string;
  color: string;
  bgSoft: string;
  border: string;
  level: 'good' | 'satisfactory' | 'moderate' | 'poor' | 'very-poor' | 'severe' | 'unknown';
}

export function getSeverityFromCategory(category?: string | null, aqi?: number | null): SeverityTheme {
  const cat = (category ?? '').trim().toLowerCase();

  if (cat === 'good' || (aqi != null && aqi <= 50 && !cat)) {
    return {
      label: 'Good',
      color: '#35C98A',
      bgSoft: 'rgba(53, 201, 138, 0.14)',
      border: 'rgba(53, 201, 138, 0.38)',
      level: 'good',
    };
  }
  if (cat === 'satisfactory' || (aqi != null && aqi <= 100 && !cat)) {
    return {
      label: 'Satisfactory',
      color: '#35C98A',
      bgSoft: 'rgba(53, 201, 138, 0.12)',
      border: 'rgba(53, 201, 138, 0.32)',
      level: 'satisfactory',
    };
  }
  if (cat === 'moderate' || (aqi != null && aqi <= 200 && !cat)) {
    return {
      label: 'Moderate',
      color: '#F6C453',
      bgSoft: 'rgba(246, 196, 83, 0.14)',
      border: 'rgba(246, 196, 83, 0.4)',
      level: 'moderate',
    };
  }
  if (cat === 'poor' || (aqi != null && aqi <= 300 && !cat)) {
    return {
      label: 'Poor',
      color: '#FF934D',
      bgSoft: 'rgba(255, 147, 77, 0.14)',
      border: 'rgba(255, 147, 77, 0.4)',
      level: 'poor',
    };
  }
  if (cat === 'very poor' || (aqi != null && aqi <= 400 && !cat)) {
    return {
      label: 'Very Poor',
      color: '#F05252',
      bgSoft: 'rgba(240, 82, 82, 0.14)',
      border: 'rgba(240, 82, 82, 0.4)',
      level: 'very-poor',
    };
  }
  if (cat === 'severe' || (aqi != null && aqi > 400 && !cat)) {
    return {
      label: 'Severe',
      color: '#A879E8',
      bgSoft: 'rgba(168, 121, 232, 0.16)',
      border: 'rgba(168, 121, 232, 0.42)',
      level: 'severe',
    };
  }

  return {
    label: category || 'Withheld',
    color: '#A7AFBD',
    bgSoft: 'rgba(255, 255, 255, 0.06)',
    border: 'rgba(255, 255, 255, 0.16)',
    level: 'unknown',
  };
}

export function formatTimestamp(ts?: string | null): string {
  if (!ts) return 'Unavailable';
  const parsed = new Date(ts);
  if (Number.isNaN(parsed.getTime())) return ts;
  return parsed.toLocaleString('en-IN', {
    day: '2-digit',
    month: 'short',
    year: 'numeric',
    hour: '2-digit',
    minute: '2-digit',
  });
}

export function formatShortTime(ts?: string | null): string {
  if (!ts) return '';
  if (ts.length >= 16 && ts.includes('T')) {
    return ts.slice(11, 16);
  }
  return ts;
}

export function sourceLabel(selectedSource?: string | null, rawSource?: string | null): string {
  if (selectedSource === 'ground_station') {
    return `Ground Monitoring Station (${rawSource || 'OpenAQ / CPCB'})`;
  }
  if (selectedSource === 'open_meteo_gridded') {
    return 'Gridded Model Estimate (Open-Meteo CAMS)';
  }
  if (selectedSource === 'cached_ground_station_fallback') {
    return `Cached Ground Station Fallback (${rawSource || 'PostgreSQL'})`;
  }
  return rawSource || selectedSource || 'Unknown Source';
}
