'use client';

import { useEffect, useState } from 'react';
import { Calendar, ChevronLeft, ChevronRight, ArrowLeft } from 'lucide-react';
import Link from 'next/link';
import { WorkspaceHeader, WorkspaceMetrics } from '@/components/layout/WorkspaceHeader';

type DayActivity = {
  date: string;
  count: number;
  level: 0 | 1 | 2 | 3 | 4;
};

export default function HeatCalendar() {
  const [selectedDate, setSelectedDate] = useState<string | null>(null);
  const [year, setYear] = useState(2026);
  const [hoveredDay, setHoveredDay] = useState<DayActivity | null>(null);

  // Generate sample data for the year
  const generateYearData = (): DayActivity[] => {
    const data: DayActivity[] = [];
    const startDate = new Date(year, 0, 1);
    const endDate = new Date(year, 11, 31);

    for (let d = new Date(startDate); d <= endDate; d.setDate(d.getDate() + 1)) {
      const count = Math.floor(Math.random() * 15);
      let level: 0 | 1 | 2 | 3 | 4 = 0;
      if (count > 0) level = 1;
      if (count > 3) level = 2;
      if (count > 7) level = 3;
      if (count > 10) level = 4;

      data.push({
        date: d.toISOString().split('T')[0],
        count,
        level,
      });
    }
    return data;
  };

  const [activityData, setActivityData] = useState<DayActivity[]>([]);

  useEffect(() => {
    setActivityData(generateYearData());
  }, [year]);

  const getColorForLevel = (level: number) => {
    switch (level) {
      case 0: return '#1c232a';
      case 1: return '#0e4429';
      case 2: return '#006d32';
      case 3: return '#26a641';
      case 4: return '#39d353';
      default: return '#1c232a';
    }
  };

  const months = ['Jan', 'Feb', 'Mar', 'Apr', 'May', 'Jun', 'Jul', 'Aug', 'Sep', 'Oct', 'Nov', 'Dec'];
  const weekDays = ['Sun', 'Mon', 'Tue', 'Wed', 'Thu', 'Fri', 'Sat'];

  // Group by weeks
  const weeks: DayActivity[][] = [];
  let currentWeek: DayActivity[] = [];

  const firstDay = new Date(activityData[0]?.date || `${year}-01-01`).getDay();
  for (let i = 0; i < firstDay; i++) {
    currentWeek.push({ date: '', count: 0, level: 0 });
  }

  activityData.forEach((day, index) => {
    currentWeek.push(day);
    if (currentWeek.length === 7) {
      weeks.push([...currentWeek]);
      currentWeek = [];
    }
  });

  if (currentWeek.length > 0) {
    while (currentWeek.length < 7) {
      currentWeek.push({ date: '', count: 0, level: 0 });
    }
    weeks.push(currentWeek);
  }

  const totalCases = activityData.reduce((sum, day) => sum + day.count, 0);
  const activeDays = activityData.filter(day => day.count > 0).length;
  const avgPerDay = activeDays ? (totalCases / activeDays).toFixed(1) : '—';
  const activeDay = hoveredDay ?? activityData.find(day => day.date === selectedDate);
  const maxDay = activityData.reduce((max, day) => day.count > max.count ? day : max, activityData[0]);

  return (
    <main className="workspace-page custom-scrollbar">
      <div className="workspace-content">
        <WorkspaceHeader
          icon={Calendar}
          title="Case Activity Calendar"
          description="Explore a sample year of daily investigation activity."
          actions={<Link href="/visualizations" className="btn-secondary"><ArrowLeft size={14} /> Visualizations</Link>}
        />

        <WorkspaceMetrics metrics={[
          { label: 'Total cases', value: totalCases, detail: String(year) },
          { label: 'Avg. per active day', value: avgPerDay },
          { label: 'Busiest day', value: maxDay?.count ?? '—', tone: 'warn', detail: maxDay?.date },
          { label: 'Active days', value: activeDays, detail: <>of {activityData.length} days</> },
        ]} />

        {/* Calendar */}
        <div className="panel p-4 sm:p-5">
          <div style={{ display: 'flex', alignItems: 'center', justifyContent: 'space-between', marginBottom: '24px' }}>
            <h2 style={{ fontSize: '18px', fontWeight: '600', color: 'var(--ink-0)' }}>
              {year} Activity
            </h2>
            <div style={{ display: 'flex', gap: '8px' }}>
              <button
                className="icon-button"
                aria-label="Previous year"
                onClick={() => setYear(year - 1)}
                style={{ width: '32px', height: '32px' }}
              >
                <ChevronLeft size={16} />
              </button>
              <button
                className="icon-button"
                aria-label="Next year"
                onClick={() => setYear(year + 1)}
                style={{ width: '32px', height: '32px' }}
              >
                <ChevronRight size={16} />
              </button>
            </div>
          </div>

          <div className="workspace-table-scroll pb-2">
            <div className="w-max">
              {/* Month labels */}
              <div style={{ display: 'flex', marginBottom: '8px', paddingLeft: '32px' }}>
                {months.map((month, i) => (
                  <div
                    key={month}
                    style={{
                      width: `${(weeks.length / 12) * 14}px`,
                      fontSize: '11px',
                      color: 'var(--ink-3)',
                      fontWeight: '500',
                    }}
                  >
                    {i % 2 === 0 ? month : ''}
                  </div>
                ))}
              </div>

              <div style={{ display: 'flex', gap: '3px' }}>
                {/* Week day labels */}
                <div style={{ display: 'flex', flexDirection: 'column', gap: '3px', marginRight: '8px' }}>
                  {weekDays.map((day, i) => (
                    <div
                      key={day}
                      style={{
                        height: '11px',
                        fontSize: '9px',
                        color: 'var(--ink-3)',
                        display: 'flex',
                        alignItems: 'center',
                        fontWeight: '500',
                      }}
                    >
                      {i % 2 === 1 ? day.slice(0, 3) : ''}
                    </div>
                  ))}
                </div>

                {/* Calendar grid */}
                <div style={{ display: 'flex', gap: '3px' }}>
                  {weeks.map((week, weekIndex) => (
                    <div key={weekIndex} style={{ display: 'flex', flexDirection: 'column', gap: '3px' }}>
                      {week.map((day, dayIndex) => (
                        <button
                          type="button"
                          disabled={!day.date}
                          aria-label={day.date ? day.date + ', ' + day.count + ' cases' : undefined}
                          aria-pressed={day.date ? selectedDate === day.date : undefined}
                          className="calendar-day"
                          key={`${weekIndex}-${dayIndex}`}
                          style={{
                            width: '11px',
                            height: '11px',
                            backgroundColor: day.date ? getColorForLevel(day.level) : 'transparent',
                            border: day.date ? '1px solid rgba(0,0,0,0.3)' : 'none',
                            borderRadius: '2px',
                            cursor: day.date ? 'pointer' : 'default',
                          }}
                          onMouseEnter={() => day.date && setHoveredDay(day)}
                          onMouseLeave={() => setHoveredDay(null)}
                          onClick={() => day.date && setSelectedDate(day.date)}
                        />
                      ))}
                    </div>
                  ))}
                </div>
              </div>
            </div>
          </div>

          {/* Legend */}
          <div style={{ display: 'flex', alignItems: 'center', gap: '12px', marginTop: '24px', fontSize: '11px', color: 'var(--ink-3)' }}>
            <span>Less</span>
            {[0, 1, 2, 3, 4].map(level => (
              <div
                key={level}
                style={{
                  width: '11px',
                  height: '11px',
                  backgroundColor: getColorForLevel(level),
                  border: '1px solid rgba(0,0,0,0.3)',
                  borderRadius: '2px',
                }}
              />
            ))}
            <span>More</span>
          </div>

          <div className="mono mt-4 border-t border-line pt-3 text-xs text-ink-1">
            {activeDay
              ? <>{activeDay.date} · {activeDay.count} {activeDay.count === 1 ? 'case' : 'cases'}</>
              : 'Select a day to see its case count.'}
          </div>
        </div>
      </div>
    </main>
  );
}
