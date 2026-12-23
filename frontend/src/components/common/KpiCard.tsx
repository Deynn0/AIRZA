import React from 'react';

interface KpiCardProps {
  label: string;
  value: string | number;
  unit?: string;
  subtitle?: string;
  accentColor?: string;
  badge?: React.ReactNode;
  icon?: React.ReactNode;
}

export const KpiCard: React.FC<KpiCardProps> = ({
  label,
  value,
  unit,
  subtitle,
  accentColor,
  badge,
  icon,
}) => (
  <div className="kpi-card">
    <div className="kpi-card__top">
      <span className="kpi-card__label">{label}</span>
      {icon && <span className="kpi-card__icon">{icon}</span>}
    </div>
    <div className="kpi-card__value-row">
      <span className="kpi-card__value" style={accentColor ? { color: accentColor } : undefined}>
        {value}
      </span>
      {unit && <span className="kpi-card__unit">{unit}</span>}
      {badge}
    </div>
    {subtitle && <p className="kpi-card__sub">{subtitle}</p>}
  </div>
);
