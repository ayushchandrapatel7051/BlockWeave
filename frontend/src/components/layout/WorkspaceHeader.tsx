import type { ReactNode } from 'react';
import type { LucideIcon } from 'lucide-react';

export function WorkspaceHeader({
  icon: Icon,
  title,
  description,
  actions,
}: {
  icon: LucideIcon;
  title: string;
  description?: string;
  actions?: ReactNode;
}) {
  return (
    <header className="workspace-heading">
      <div className="workspace-heading-main">
        <span className="workspace-heading-icon">
          <Icon size={19} aria-hidden="true" />
        </span>
        <div>
          <h1 className="text-balance">{title}</h1>
          {description && <p className="text-pretty">{description}</p>}
        </div>
      </div>
      {actions && <div className="workspace-actions">{actions}</div>}
    </header>
  );
}

export function WorkspaceMetrics({
  metrics,
}: {
  metrics: {
    label: string;
    value: ReactNode;
    detail?: ReactNode;
    tone?: 'info' | 'crit' | 'good' | 'warn';
  }[];
}) {
  return (
    <dl className="workspace-metrics">
      {metrics.map(({ label, value, detail, tone }) => (
        <div className="workspace-metric" key={label}>
          <dt>{label}</dt>
          <dd className="mono" style={{ color: tone ? `var(--${tone})` : undefined }}>
            {value}
          </dd>
          {detail && <dd className="workspace-metric-detail">{detail}</dd>}
        </div>
      ))}
    </dl>
  );
}
