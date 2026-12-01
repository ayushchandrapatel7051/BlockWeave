import { Database, FlaskConical } from 'lucide-react';

export function formatDataTime(value: string) {
  return new Intl.DateTimeFormat('en', {
    dateStyle: 'medium',
    timeStyle: 'short',
    timeZone: 'UTC',
  }).format(new Date(value)) + ' UTC';
}

export function DataSource({
  source,
  updatedAt,
  timeLabel = 'Checked',
  detail,
  sample = false,
}: {
  source: string;
  updatedAt?: string | null;
  timeLabel?: string;
  detail?: string;
  sample?: boolean;
}) {
  const Icon = sample ? FlaskConical : Database;
  return (
    <div className="mb-4 flex flex-wrap items-center gap-x-4 gap-y-2 rounded-lg border border-line bg-bg-1 px-3 py-2 text-xs text-ink-1">
      <span className="flex items-center gap-2 font-semibold" style={{ color: sample ? 'var(--warn)' : 'var(--info)' }}>
        <Icon size={14} aria-hidden="true" /> {source}
      </span>
      {detail && <span>{detail}</span>}
      {updatedAt && <span className="mono">{timeLabel} <time dateTime={updatedAt}>{formatDataTime(updatedAt)}</time></span>}
    </div>
  );
}
