import React, { useMemo, useState } from 'react';
import type { HistoricalPollutantPoint } from '../../types/api';

interface HistoricalDailyChartProps {
  pollutant: string;
  dataTypeLabel: string;
  startDate: string;
  endDate: string;
  unit: string;
  points: HistoricalPollutantPoint[];
  height?: number;
}

type ChartTab = 'bars' | 'trend' | 'calendar';

interface CategoryInfo {
  label: string;
  rangeLabel: string;
  color: string;
}

const PM25_CATEGORIES: CategoryInfo[] = [
  { label: 'Good', rangeLabel: '0–30', color: '#c7eef0' },
  { label: 'Satisfactory', rangeLabel: '>30–60', color: '#a3d5f2' },
  { label: 'Moderate', rangeLabel: '>60–90', color: '#a9bcf0' },
  { label: 'Poor', rangeLabel: '>90–120', color: '#c3afec' },
  { label: 'Very poor', rangeLabel: '>120–250', color: '#e0b4e4' },
  { label: 'Severe', rangeLabel: '>250', color: '#f2b8cc' },
];

function getPm25Category(value: number): CategoryInfo {
  if (value <= 30) return PM25_CATEGORIES[0];
  if (value <= 60) return PM25_CATEGORIES[1];
  if (value <= 90) return PM25_CATEGORIES[2];
  if (value <= 120) return PM25_CATEGORIES[3];
  if (value <= 250) return PM25_CATEGORIES[4];
  return PM25_CATEGORIES[5];
}

const IST_DATE_FORMATTER = new Intl.DateTimeFormat('en-CA', {
  timeZone: 'Asia/Kolkata',
  year: 'numeric',
  month: '2-digit',
  day: '2-digit',
});

const SHORT_MONTHS = [
  'Jan',
  'Feb',
  'Mar',
  'Apr',
  'May',
  'Jun',
  'Jul',
  'Aug',
  'Sep',
  'Oct',
  'Nov',
  'Dec',
];

const WEEKDAYS_FULL = ['Sun', 'Mon', 'Tue', 'Wed', 'Thu', 'Fri', 'Sat'];
const CALENDAR_HEADERS = ['Mon', 'Tue', 'Wed', 'Thu', 'Fri', 'Sat', 'Sun'];

function toIstDateKey(date: Date): string {
  return IST_DATE_FORMATTER.format(date);
}

function parseDateKeyToUtcNoon(dateKey: string): Date {
  const [y, m, d] = dateKey.split('-').map(Number);
  return new Date(Date.UTC(y, (m || 1) - 1, d || 1, 12, 0, 0));
}

function addDaysToDateKey(dateKey: string, deltaDays: number): string {
  const dt = parseDateKeyToUtcNoon(dateKey);
  dt.setUTCDate(dt.getUTCDate() + deltaDays);
  return dt.toISOString().slice(0, 10);
}

function formatShortDate(dateKey: string): string {
  const [, m, d] = dateKey.split('-').map(Number);
  const monthName = SHORT_MONTHS[(m || 1) - 1] ?? '';
  return `${d} ${monthName}`;
}

function formatFullDate(dateKey: string): string {
  const dt = parseDateKeyToUtcNoon(dateKey);
  const weekday = WEEKDAYS_FULL[dt.getUTCDay()];
  const [y, m, d] = dateKey.split('-').map(Number);
  const monthName = SHORT_MONTHS[(m || 1) - 1] ?? '';
  return `${weekday}, ${d} ${monthName} ${y}`;
}

function getMondayIndex(dateKey: string): number {
  const dt = parseDateKeyToUtcNoon(dateKey);
  // Convert Sunday=0..Saturday=6 to Monday=0..Sunday=6
  return (dt.getUTCDay() + 6) % 7;
}

function formatVal(val: number): string {
  if (!Number.isFinite(val)) return '—';
  return val >= 100 ? val.toFixed(0) : val.toFixed(1);
}

interface DaySummary {
  dateKey: string;
  shortLabel: string;
  fullLabel: string;
  isToday: boolean;
  hasData: boolean;
  avg: number | null;
  min: number | null;
  max: number | null;
  readingCount: number;
  category: CategoryInfo | null;
}

export const HistoricalDailyChart: React.FC<HistoricalDailyChartProps> = ({
  pollutant,
  dataTypeLabel,
  startDate,
  endDate,
  unit,
  points,
  height = 280,
}) => {
  const [activeTab, setActiveTab] = useState<ChartTab>('bars');
  const [selectedDateKey, setSelectedDateKey] = useState<string | null>(null);

  const todayIst = useMemo(() => toIstDateKey(new Date()), []);

  const days = useMemo<DaySummary[]>(() => {
    const buckets = new Map<
      string,
      { weightedSum: number; weightTotal: number; min: number; max: number }
    >();

    for (const p of points) {
      if (!Number.isFinite(p.value)) continue;
      const ts = Date.parse(p.timestamp);
      if (!Number.isFinite(ts)) continue;

      const dateKey = toIstDateKey(new Date(ts));
      const count =
        Number.isFinite(p.sample_count) && p.sample_count > 0 ? p.sample_count : 1;
      const ptMin = Number.isFinite(p.min_value) ? Math.min(p.value, p.min_value) : p.value;
      const ptMax = Number.isFinite(p.max_value) ? Math.max(p.value, p.max_value) : p.value;

      const existing = buckets.get(dateKey);
      if (!existing) {
        buckets.set(dateKey, {
          weightedSum: p.value * count,
          weightTotal: count,
          min: ptMin,
          max: ptMax,
        });
      } else {
        existing.weightedSum += p.value * count;
        existing.weightTotal += count;
        existing.min = Math.min(existing.min, ptMin);
        existing.max = Math.max(existing.max, ptMax);
      }
    }

    const sortedBucketKeys = Array.from(buckets.keys()).sort();
    let rangeStart = startDate || sortedBucketKeys[0] || todayIst;
    let rangeEnd = endDate || sortedBucketKeys[sortedBucketKeys.length - 1] || todayIst;

    if (sortedBucketKeys.length > 0) {
      if (sortedBucketKeys[0] < rangeStart) rangeStart = sortedBucketKeys[0];
      if (sortedBucketKeys[sortedBucketKeys.length - 1] > rangeEnd) {
        rangeEnd = sortedBucketKeys[sortedBucketKeys.length - 1];
      }
    }
    if (rangeEnd < rangeStart) {
      rangeEnd = rangeStart;
    }

    const result: DaySummary[] = [];
    let cursor = rangeStart;
    let guard = 0;
    while (cursor <= rangeEnd && guard < 400) {
      const b = buckets.get(cursor);
      const hasData = Boolean(b && b.weightTotal > 0);
      const avg = hasData && b ? b.weightedSum / b.weightTotal : null;
      result.push({
        dateKey: cursor,
        shortLabel: formatShortDate(cursor),
        fullLabel: formatFullDate(cursor),
        isToday: cursor === todayIst,
        hasData,
        avg,
        min: hasData && b ? b.min : null,
        max: hasData && b ? b.max : null,
        readingCount: hasData && b ? b.weightTotal : 0,
        category: avg !== null ? getPm25Category(avg) : null,
      });
      cursor = addDaysToDateKey(cursor, 1);
      guard += 1;
    }

    return result;
  }, [points, startDate, endDate, todayIst]);

  const activeDay = useMemo(
    () => days.find((d) => d.dateKey === selectedDateKey) ?? null,
    [days, selectedDateKey]
  );

  // SVG dimensions
  const padLeft = 46;
  const padRight = 22;
  const padTop = 28;
  const padBottom = 42;
  const colWidth = 54;
  const svgWidth = Math.max(660, padLeft + padRight + days.length * colWidth);
  const plotHeight = height - padTop - padBottom;

  const yScale = useMemo(() => {
    const vals: number[] = [];
    for (const d of days) {
      if (d.avg !== null) vals.push(d.avg);
      if (activeTab === 'trend' && !d.isToday && d.max !== null) {
        vals.push(d.max);
      }
    }
    const rawMax = vals.length > 0 ? Math.max(...vals) : 60;
    const maxY = Math.max(30, Math.ceil((rawMax * 1.15) / 10) * 10);
    const yTicks = [
      0,
      Math.round(maxY * 0.25),
      Math.round(maxY * 0.5),
      Math.round(maxY * 0.75),
      maxY,
    ];
    const mapY = (val: number) => padTop + plotHeight - (val / maxY) * plotHeight;
    return { maxY, yTicks, mapY };
  }, [days, activeTab, padTop, plotHeight]);

  const getColCenterX = (index: number) => {
    const usableWidth = svgWidth - padLeft - padRight;
    const step = days.length > 0 ? usableWidth / days.length : usableWidth;
    return padLeft + step * (index + 0.5);
  };

  // Trend & range geometry
  const trendGeometry = useMemo(() => {
    if (activeTab !== 'trend') return null;

    const solidSegments: string[] = [];
    let dashedToToday: string | null = null;
    const bandPolygons: string[] = [];
    const singleDayBands: Array<{ x: number; yMin: number; yMax: number }> = [];

    let currentLineCmd = '';
    let bandRun: Array<{ x: number; yMin: number; yMax: number }> = [];

    const flushBand = () => {
      if (bandRun.length >= 2) {
        const upper = bandRun.map((pt, i) => `${i === 0 ? 'M' : 'L'} ${pt.x.toFixed(1)} ${pt.yMax.toFixed(1)}`);
        const lower = [...bandRun]
          .reverse()
          .map((pt) => `L ${pt.x.toFixed(1)} ${pt.yMin.toFixed(1)}`);
        bandPolygons.push(`${upper.join(' ')} ${lower.join(' ')} Z`);
      } else if (bandRun.length === 1) {
        singleDayBands.push(bandRun[0]);
      }
      bandRun = [];
    };

    days.forEach((day, idx) => {
      if (!day.hasData || day.avg === null) {
        if (currentLineCmd) {
          solidSegments.push(currentLineCmd);
          currentLineCmd = '';
        }
        flushBand();
        return;
      }

      const x = getColCenterX(idx);
      const yAvg = yScale.mapY(day.avg);

      if (day.isToday) {
        // Segment to today is dashed, with no band
        if (currentLineCmd) {
          solidSegments.push(currentLineCmd);
          currentLineCmd = '';
        }
        flushBand();
        const prev = idx > 0 ? days[idx - 1] : null;
        if (prev && prev.hasData && prev.avg !== null) {
          const prevX = getColCenterX(idx - 1);
          const prevY = yScale.mapY(prev.avg);
          dashedToToday = `M ${prevX.toFixed(1)} ${prevY.toFixed(1)} L ${x.toFixed(1)} ${yAvg.toFixed(1)}`;
        }
        return;
      }

      if (!currentLineCmd) {
        currentLineCmd = `M ${x.toFixed(1)} ${yAvg.toFixed(1)}`;
      } else {
        currentLineCmd += ` L ${x.toFixed(1)} ${yAvg.toFixed(1)}`;
      }

      if (day.min !== null && day.max !== null) {
        bandRun.push({
          x,
          yMin: yScale.mapY(day.min),
          yMax: yScale.mapY(day.max),
        });
      }
    });

    if (currentLineCmd) solidSegments.push(currentLineCmd);
    flushBand();

    return { solidSegments, dashedToToday, bandPolygons, singleDayBands };
  }, [activeTab, days, yScale, svgWidth]);

  // Calendar grid cells (Monday to Sunday)
  const calendarCells = useMemo(() => {
    if (activeTab !== 'calendar' || days.length === 0) return [];
    const leadingEmpty = getMondayIndex(days[0].dateKey);
    const trailingEmpty = (7 - ((leadingEmpty + days.length) % 7)) % 7;

    const cells: Array<{ type: 'empty'; key: string } | { type: 'day'; day: DaySummary }> = [];
    for (let i = 0; i < leadingEmpty; i += 1) {
      cells.push({ type: 'empty', key: `lead-${i}` });
    }
    for (const day of days) {
      cells.push({ type: 'day', day });
    }
    for (let i = 0; i < trailingEmpty; i += 1) {
      cells.push({ type: 'empty', key: `trail-${i}` });
    }
    return cells;
  }, [activeTab, days]);

  const handleSelectDay = (dateKey: string) => {
    setSelectedDateKey(dateKey);
  };

  const handleKeyDownDay = (e: React.KeyboardEvent, dateKey: string) => {
    if (e.key === 'Enter' || e.key === ' ') {
      e.preventDefault();
      setSelectedDateKey(dateKey);
    }
  };

  return (
    <div className="hist-chart-card">
      <div className="hist-chart-head">
        <div>
          <h3 className="hist-chart-title">
            {pollutant} Historical Trend ({dataTypeLabel})
          </h3>
          <p className="hist-chart-sub">
            {startDate} to {endDate} · IST (Asia/Kolkata) · Unit: {unit} · Missing days shown as gaps
          </p>
        </div>

        <div className="hist-tabs" role="tablist" aria-label="Historical chart views">
          <button
            type="button"
            role="tab"
            aria-selected={activeTab === 'bars'}
            className={activeTab === 'bars' ? 'is-active' : ''}
            onClick={() => setActiveTab('bars')}
          >
            Daily bars
          </button>
          <button
            type="button"
            role="tab"
            aria-selected={activeTab === 'trend'}
            className={activeTab === 'trend' ? 'is-active' : ''}
            onClick={() => setActiveTab('trend')}
          >
            Trend and range
          </button>
          <button
            type="button"
            role="tab"
            aria-selected={activeTab === 'calendar'}
            className={activeTab === 'calendar' ? 'is-active' : ''}
            onClick={() => setActiveTab('calendar')}
          >
            Calendar
          </button>
        </div>
      </div>

      {/* Category legend for bars & calendar, or series legend for trend */}
      {activeTab === 'trend' ? (
        <div className="hist-legend" aria-label="Trend legend">
          <span className="hist-legend__item">
            <i style={{ background: '#93d5ea', height: 3, borderRadius: 2 }} />
            Daily average
          </span>
          <span className="hist-legend__item">
            <i style={{ background: 'rgba(147, 213, 234, 0.25)', border: '1px solid rgba(147, 213, 234, 0.5)' }} />
            Min–max range
          </span>
          <span className="hist-legend__item">
            <i style={{ background: 'transparent', borderTop: '2px dashed #93d5ea', height: 0, borderRadius: 0 }} />
            Today (incomplete)
          </span>
        </div>
      ) : (
        <div className="hist-legend" aria-label="PM2.5 category legend">
          {PM25_CATEGORIES.map((cat) => (
            <span key={cat.label} className="hist-legend__item">
              <i style={{ background: cat.color }} />
              {cat.label} ({cat.rangeLabel} {unit})
            </span>
          ))}
        </div>
      )}

      {/* Main Chart Area with horizontal scrolling on small screens */}
      <div className="hist-scroll-wrap">
        {activeTab === 'bars' && (
          <svg
            width={svgWidth}
            height={height}
            viewBox={`0 0 ${svgWidth} ${height}`}
            className="hist-svg"
            role="img"
            aria-label={`${pollutant} daily average bar chart`}
          >
            {/* Y-axis grid & labels */}
            {yScale.yTicks.map((tick) => {
              const y = yScale.mapY(tick);
              return (
                <g key={tick}>
                  <line
                    x1={padLeft}
                    y1={y}
                    x2={svgWidth - padRight}
                    y2={y}
                    stroke="#232830"
                    strokeDasharray="3 4"
                  />
                  <text
                    x={padLeft - 8}
                    y={y + 4}
                    textAnchor="end"
                    fontSize="11"
                    fill="#9aa1ab"
                  >
                    {tick}
                  </text>
                </g>
              );
            })}

            {/* Baseline */}
            <line
              x1={padLeft}
              y1={padTop + plotHeight}
              x2={svgWidth - padRight}
              y2={padTop + plotHeight}
              stroke="#232830"
            />

            {/* Bars + Every Date Label */}
            {days.map((day, idx) => {
              const cx = getColCenterX(idx);
              const barWidth = Math.min(34, Math.max(20, (svgWidth - padLeft - padRight) / days.length - 12));
              const isActive = selectedDateKey === day.dateKey;
              const barHeight =
                day.hasData && day.avg !== null
                  ? Math.max(2, padTop + plotHeight - yScale.mapY(day.avg))
                  : 0;
              const barY = padTop + plotHeight - barHeight;

              return (
                <g
                  key={day.dateKey}
                  className="hist-interactive-node"
                  tabIndex={0}
                  role="button"
                  aria-label={`${day.fullLabel}: ${
                    day.hasData && day.avg !== null
                      ? `${formatVal(day.avg)} ${unit}, ${day.category?.label}`
                      : 'No data'
                  }${day.isToday ? ', incomplete today' : ''}`}
                  onMouseEnter={() => handleSelectDay(day.dateKey)}
                  onFocus={() => handleSelectDay(day.dateKey)}
                  onClick={() => handleSelectDay(day.dateKey)}
                  onKeyDown={(e) => handleKeyDownDay(e, day.dateKey)}
                >
                  {/* Full-column hit target for easy hover/tap */}
                  <rect
                    x={cx - colWidth / 2}
                    y={padTop}
                    width={colWidth}
                    height={plotHeight + 28}
                    fill={isActive ? 'rgba(60, 195, 224, 0.08)' : 'transparent'}
                    rx={4}
                  />

                  {day.hasData && day.avg !== null && day.category && (
                    <>
                      <rect
                        x={cx - barWidth / 2}
                        y={barY}
                        width={barWidth}
                        height={barHeight}
                        rx={4}
                        fill={day.category.color}
                        fillOpacity={day.isToday ? 0.72 : 1}
                        stroke={isActive ? '#3cc3e0' : day.isToday ? '#93d5ea' : 'none'}
                        strokeWidth={isActive ? 2 : day.isToday ? 1.5 : 0}
                        strokeDasharray={day.isToday && !isActive ? '4 3' : undefined}
                      />
                      <text
                        x={cx}
                        y={Math.max(13, barY - 6)}
                        textAnchor="middle"
                        fontSize="11"
                        fontWeight="600"
                        fill="#f1f3f5"
                      >
                        {formatVal(day.avg)}
                      </text>
                    </>
                  )}

                  {/* Date below EVERY bar */}
                  <text
                    x={cx}
                    y={height - 16}
                    textAnchor="middle"
                    fontSize="11"
                    fontWeight={isActive || day.isToday ? '700' : '500'}
                    fill={isActive ? '#3cc3e0' : day.isToday ? '#93d5ea' : '#9aa1ab'}
                  >
                    {day.shortLabel}
                  </text>
                  {day.isToday && (
                    <text
                      x={cx}
                      y={height - 4}
                      textAnchor="middle"
                      fontSize="9"
                      fill="#93d5ea"
                    >
                      today
                    </text>
                  )}
                </g>
              );
            })}
          </svg>
        )}

        {activeTab === 'trend' && trendGeometry && (
          <svg
            width={svgWidth}
            height={height}
            viewBox={`0 0 ${svgWidth} ${height}`}
            className="hist-svg"
            role="img"
            aria-label={`${pollutant} daily average trend and min-max range chart`}
          >
            {/* Y-axis grid & labels */}
            {yScale.yTicks.map((tick) => {
              const y = yScale.mapY(tick);
              return (
                <g key={tick}>
                  <line
                    x1={padLeft}
                    y1={y}
                    x2={svgWidth - padRight}
                    y2={y}
                    stroke="#232830"
                    strokeDasharray="3 4"
                  />
                  <text
                    x={padLeft - 8}
                    y={y + 4}
                    textAnchor="end"
                    fontSize="11"
                    fill="#9aa1ab"
                  >
                    {tick}
                  </text>
                </g>
              );
            })}

            {/* Baseline */}
            <line
              x1={padLeft}
              y1={padTop + plotHeight}
              x2={svgWidth - padRight}
              y2={padTop + plotHeight}
              stroke="#232830"
            />

            {/* Min-max shaded bands (excludes today) */}
            {trendGeometry.bandPolygons.map((d, idx) => (
              <path
                key={`band-${idx}`}
                d={d}
                fill="#93d5ea"
                fillOpacity={0.16}
                stroke="none"
              />
            ))}
            {trendGeometry.singleDayBands.map((b, idx) => (
              <line
                key={`single-band-${idx}`}
                x1={b.x}
                y1={b.yMax}
                x2={b.x}
                y2={b.yMin}
                stroke="#93d5ea"
                strokeOpacity={0.28}
                strokeWidth={8}
                strokeLinecap="round"
              />
            ))}

            {/* Solid trend segments */}
            {trendGeometry.solidSegments.map((d, idx) => (
              <path
                key={`seg-${idx}`}
                d={d}
                fill="none"
                stroke="#93d5ea"
                strokeWidth={2.5}
                strokeLinecap="round"
                strokeLinejoin="round"
              />
            ))}

            {/* Dashed segment to today */}
            {trendGeometry.dashedToToday && (
              <path
                d={trendGeometry.dashedToToday}
                fill="none"
                stroke="#93d5ea"
                strokeWidth={2.5}
                strokeDasharray="5 4"
                strokeLinecap="round"
              />
            )}

            {/* Interactive day columns, points & every x-axis date */}
            {days.map((day, idx) => {
              const cx = getColCenterX(idx);
              const isActive = selectedDateKey === day.dateKey;
              const yAvg = day.hasData && day.avg !== null ? yScale.mapY(day.avg) : null;

              return (
                <g
                  key={day.dateKey}
                  className="hist-interactive-node"
                  tabIndex={0}
                  role="button"
                  aria-label={`${day.fullLabel}: ${
                    day.hasData && day.avg !== null
                      ? `${formatVal(day.avg)} ${unit}, range ${formatVal(day.min ?? day.avg)} to ${formatVal(day.max ?? day.avg)}`
                      : 'No data'
                  }${day.isToday ? ', incomplete today' : ''}`}
                  onMouseEnter={() => handleSelectDay(day.dateKey)}
                  onFocus={() => handleSelectDay(day.dateKey)}
                  onClick={() => handleSelectDay(day.dateKey)}
                  onKeyDown={(e) => handleKeyDownDay(e, day.dateKey)}
                >
                  <rect
                    x={cx - colWidth / 2}
                    y={padTop}
                    width={colWidth}
                    height={plotHeight + 28}
                    fill={isActive ? 'rgba(60, 195, 224, 0.08)' : 'transparent'}
                    rx={4}
                  />

                  {isActive && (
                    <line
                      x1={cx}
                      y1={padTop}
                      x2={cx}
                      y2={padTop + plotHeight}
                      stroke="#3cc3e0"
                      strokeWidth={1}
                      strokeDasharray="3 3"
                    />
                  )}

                  {yAvg !== null && (
                    <circle
                      cx={cx}
                      cy={yAvg}
                      r={isActive ? 5.5 : 3.5}
                      fill={day.isToday ? '#101318' : isActive ? '#3cc3e0' : '#93d5ea'}
                      stroke={isActive ? '#f1f3f5' : '#93d5ea'}
                      strokeWidth={2}
                      strokeDasharray={day.isToday ? '2 2' : undefined}
                    />
                  )}

                  <text
                    x={cx}
                    y={height - 16}
                    textAnchor="middle"
                    fontSize="11"
                    fontWeight={isActive || day.isToday ? '700' : '500'}
                    fill={isActive ? '#3cc3e0' : day.isToday ? '#93d5ea' : '#9aa1ab'}
                  >
                    {day.shortLabel}
                  </text>
                  {day.isToday && (
                    <text
                      x={cx}
                      y={height - 4}
                      textAnchor="middle"
                      fontSize="9"
                      fill="#93d5ea"
                    >
                      today
                    </text>
                  )}
                </g>
              );
            })}
          </svg>
        )}

        {activeTab === 'calendar' && (
          <div className="hist-cal-grid" role="grid" aria-label={`${pollutant} daily calendar`}>
            {CALENDAR_HEADERS.map((wd) => (
              <div key={wd} className="hist-cal-weekday" role="columnheader">
                {wd}
              </div>
            ))}

            {calendarCells.map((cell) => {
              if (cell.type === 'empty') {
                return <div key={cell.key} className="hist-cal-cell hist-cal-cell--empty" aria-hidden="true" />;
              }
              const { day } = cell;
              const isActive = selectedDateKey === day.dateKey;
              const classes = [
                'hist-cal-cell',
                day.hasData ? 'has-data' : '',
                day.isToday ? 'is-today' : '',
                isActive ? 'is-active' : '',
              ]
                .filter(Boolean)
                .join(' ');

              return (
                <button
                  key={day.dateKey}
                  type="button"
                  className={classes}
                  style={
                    day.hasData && day.category
                      ? { backgroundColor: day.category.color }
                      : undefined
                  }
                  onMouseEnter={() => handleSelectDay(day.dateKey)}
                  onFocus={() => handleSelectDay(day.dateKey)}
                  onClick={() => handleSelectDay(day.dateKey)}
                >
                  <span className="hist-cal-date">{day.shortLabel}</span>
                  <strong className="hist-cal-val">
                    {day.hasData && day.avg !== null ? formatVal(day.avg) : '—'}
                  </strong>
                  {day.isToday && <span className="hist-cal-badge">Incomplete</span>}
                </button>
              );
            })}
          </div>
        )}
      </div>

      {/* Day Inspection Detail Bar */}
      <div className="hist-detail-bar" aria-live="polite">
        {!activeDay ? (
          <p className="hist-detail-hint">
            Hover, tap, or focus any day to view its date, average, category, range, and reading count.
          </p>
        ) : (
          <div className="hist-detail-items">
            <div>
              <span>Date</span>
              <strong>
                {activeDay.fullLabel}
                {activeDay.isToday ? ' (Incomplete)' : ''}
              </strong>
            </div>
            <div>
              <span>Average</span>
              <strong>
                {activeDay.hasData && activeDay.avg !== null
                  ? `${formatVal(activeDay.avg)} ${unit}`
                  : 'No data'}
              </strong>
            </div>
            <div>
              <span>Category</span>
              <strong className="hist-detail-cat">
                {activeDay.category ? (
                  <>
                    <i style={{ background: activeDay.category.color }} />
                    {activeDay.category.label}
                  </>
                ) : (
                  '—'
                )}
              </strong>
            </div>
            <div>
              <span>Range (min–max)</span>
              <strong>
                {activeDay.hasData && activeDay.min !== null && activeDay.max !== null
                  ? `${formatVal(activeDay.min)}–${formatVal(activeDay.max)} ${unit}`
                  : '—'}
              </strong>
            </div>
            <div>
              <span>Reading count</span>
              <strong>
                {activeDay.readingCount}{' '}
                {activeDay.readingCount === 1 ? 'reading' : 'readings'}
              </strong>
            </div>
          </div>
        )}
      </div>
    </div>
  );
};
