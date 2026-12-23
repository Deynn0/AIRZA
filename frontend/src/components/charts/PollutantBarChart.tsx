import React from 'react';

export interface BarDatum {
  label: string;
  value: number;
  unit: string;
  color?: string;
  subLabel?: string;
}

interface PollutantBarChartProps {
  title: string;
  subtitle?: string;
  items: BarDatum[];
}

export const PollutantBarChart: React.FC<PollutantBarChartProps> = ({
  title,
  subtitle,
  items,
}) => {
  const maxVal = Math.max(10, ...items.map((i) => i.value));

  return (
    <div className="chart-card">
      <div className="chart-card__head">
        <div>
          <h4 className="chart-card__title">{title}</h4>
          {subtitle && <p className="chart-card__sub">{subtitle}</p>}
        </div>
      </div>

      <div className="bar-chart-list">
        {items.map((item) => {
          const pct = Math.min(100, Math.round((item.value / maxVal) * 100));
          return (
            <div key={item.label} className="bar-chart-row">
              <div className="bar-chart-row__meta">
                <strong>{item.label}</strong>
                {item.subLabel && <span>{item.subLabel}</span>}
              </div>
              <div className="bar-chart-row__track">
                <div
                  className="bar-chart-row__fill"
                  style={{
                    width: `${Math.max(4, pct)}%`,
                    backgroundColor: item.color ?? 'var(--emerald-500)',
                  }}
                />
              </div>
              <div className="bar-chart-row__val">
                {item.value} <small>{item.unit}</small>
              </div>
            </div>
          );
        })}
      </div>
    </div>
  );
};
