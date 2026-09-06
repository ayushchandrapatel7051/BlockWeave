'use client';

import { useRef, useEffect, useState } from 'react';
import { Calendar, ChevronLeft, ChevronRight, TrendingUp } from 'lucide-react';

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
  const avgPerDay = (totalCases / activityData.filter(d => d.count > 0).length).toFixed(1);
  const maxDay = activityData.reduce((max, day) => day.count > max.count ? day : max, activityData[0]);

  return (
    <div style={{
      padding: '32px',
      background: 'var(--bg-0)',
      minHeight: '100vh',
    }}>
      <div style={{ maxWidth: '1200px', margin: '0 auto' }}>
        {/* Header */}
        <div style={{ marginBottom: '32px' }}>
          <h1 style={{ fontSize: '28px', fontWeight: '600', color: 'var(--ink-0)', marginBottom: '8px' }}>
            Case Activity Calendar
          </h1>
          <p style={{ fontSize: '13px', color: 'var(--ink-3)' }}>
            Daily investigation activity over the past year
          </p>
        </div>

        {/* Stats */}
        <div style={{ display: 'grid', gridTemplateColumns: 'repeat(4, 1fr)', gap: '16px', marginBottom: '32px' }}>
          <div className="panel" style={{ padding: '20px', border: '1px solid var(--line)' }}>
            <div style={{ fontSize: '11px', fontWeight: '600', color: 'var(--ink-3)', marginBottom: '8px', letterSpacing: '0.05em' }}>
              TOTAL CASES
            </div>
            <div style={{ fontSize: '32px', fontWeight: '700', color: 'var(--accent)' }}>
              {totalCases}
            </div>
            <div style={{ fontSize: '11px', color: 'var(--ink-3)', marginTop: '4px' }}>
              in {year}
            </div>
          </div>

          <div className="panel" style={{ padding: '20px', border: '1px solid var(--line)' }}>
            <div style={{ fontSize: '11px', fontWeight: '600', color: 'var(--ink-3)', marginBottom: '8px', letterSpacing: '0.05em' }}>
              AVG PER DAY
            </div>
            <div style={{ fontSize: '32px', fontWeight: '700', color: 'var(--good)' }}>
              {avgPerDay}
            </div>
            <div style={{ fontSize: '11px', color: 'var(--ink-3)', marginTop: '4px' }}>
              active days
            </div>
          </div>

          <div className="panel" style={{ padding: '20px', border: '1px solid var(--line)' }}>
            <div style={{ fontSize: '11px', fontWeight: '600', color: 'var(--ink-3)', marginBottom: '8px', letterSpacing: '0.05em' }}>
              BUSIEST DAY
            </div>
            <div style={{ fontSize: '32px', fontWeight: '700', color: 'var(--warn)' }}>
              {maxDay?.count || 0}
            </div>
            <div style={{ fontSize: '11px', color: 'var(--ink-3)', marginTop: '4px' }}>
              {maxDay?.date ? new Date(maxDay.date).toLocaleDateString('en-US', { month: 'short', day: 'numeric' }) : '-'}
            </div>
          </div>

          <div className="panel" style={{ padding: '20px', border: '1px solid var(--line)' }}>
            <div style={{ fontSize: '11px', fontWeight: '600', color: 'var(--ink-3)', marginBottom: '8px', letterSpacing: '0.05em' }}>
              ACTIVE DAYS
            </div>
            <div style={{ fontSize: '32px', fontWeight: '700', color: 'var(--info)' }}>
              {activityData.filter(d => d.count > 0).length}
            </div>
            <div style={{ fontSize: '11px', color: 'var(--ink-3)', marginTop: '4px' }}>
              of {activityData.length} days
            </div>
          </div>
        </div>

        {/* Calendar */}
        <div className="panel" style={{ padding: '32px', border: '1px solid var(--line)' }}>
          <div style={{ display: 'flex', alignItems: 'center', justifyContent: 'space-between', marginBottom: '24px' }}>
            <h2 style={{ fontSize: '18px', fontWeight: '600', color: 'var(--ink-0)' }}>
              {year} Activity
            </h2>
            <div style={{ display: 'flex', gap: '8px' }}>
              <button
                className="icon-button"
                onClick={() => setYear(year - 1)}
                style={{ width: '32px', height: '32px' }}
              >
                <ChevronLeft size={16} />
              </button>
              <button
                className="icon-button"
                onClick={() => setYear(year + 1)}
                style={{ width: '32px', height: '32px' }}
              >
                <ChevronRight size={16} />
              </button>
            </div>
          </div>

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
            <div style={{ display: 'flex', gap: '3px', flexWrap: 'wrap', maxWidth: '100%' }}>
              {weeks.map((week, weekIndex) => (
                <div key={weekIndex} style={{ display: 'flex', flexDirection: 'column', gap: '3px' }}>
                  {week.map((day, dayIndex) => (
                    <div
                      key={`${weekIndex}-${dayIndex}`}
                      style={{
                        width: '11px',
                        height: '11px',
                        backgroundColor: day.date ? getColorForLevel(day.level) : 'transparent',
                        border: day.date ? '1px solid rgba(0,0,0,0.3)' : 'none',
                        borderRadius: '2px',
                        cursor: day.date ? 'pointer' : 'default',
                        transition: 'all 0.15s',
                      }}
                      onMouseEnter={() => day.date && setHoveredDay(day)}
                      onMouseLeave={() => setHoveredDay(null)}
                      onClick={() => day.date && setSelectedDate(day.date)}
                      onMouseOver={(e) => {
                        if (day.date) {
                          e.currentTarget.style.transform = 'scale(1.3)';
                          e.currentTarget.style.zIndex = '10';
                        }
                      }}
                      onMouseOut={(e) => {
                        if (day.date) {
                          e.currentTarget.style.transform = 'scale(1)';
                          e.currentTarget.style.zIndex = '1';
                        }
                      }}
                    />
                  ))}
                </div>
              ))}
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

          {/* Tooltip */}
          {hoveredDay && (
            <div style={{
              position: 'fixed',
              pointerEvents: 'none',
              padding: '8px 12px',
              background: 'rgba(15, 19, 23, 0.95)',
              border: '1px solid var(--line)',
              borderRadius: '6px',
              fontSize: '12px',
              color: 'var(--ink-0)',
              zIndex: 1000,
              transform: 'translate(-50%, -100%)',
              marginTop: '-10px',
              left: '50%',
              top: '50%',
            }}>
              <div style={{ fontWeight: '600', marginBottom: '4px' }}>
                {new Date(hoveredDay.date).toLocaleDateString('en-US', {
                  weekday: 'short',
                  month: 'short',
                  day: 'numeric',
                  year: 'numeric'
                })}
              </div>
              <div style={{ color: 'var(--ink-2)' }}>
                {hoveredDay.count} {hoveredDay.count === 1 ? 'case' : 'cases'}
              </div>
            </div>
          )}
        </div>
      </div>
    </div>
  );
}
