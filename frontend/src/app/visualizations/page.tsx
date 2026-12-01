'use client';

import { ArrowUpRight, BarChart3, Calendar, GitBranch, LayoutGrid, Activity } from 'lucide-react';
import Link from 'next/link';
import { WorkspaceHeader } from '@/components/layout/WorkspaceHeader';

export default function VisualizationsHub() {
  const visualizations = [
    {
      id: 'heatmap',
      title: 'Activity Heat Calendar',
      description: 'Compare daily investigation activity across the year',
      icon: Calendar,
      stats: '365 days tracked',
      link: '/visualizations/heatmap',
    },
    {
      id: 'timeline',
      title: 'Transaction Timeline',
      description: 'Temporal visualization with zoom and scrubbing controls',
      icon: Activity,
      stats: '100+ transactions',
      link: '/visualizations/timeline',
    },
    {
      id: 'sankey',
      title: 'Money Flow Diagram',
      description: 'Sankey diagram showing fund movements between entities',
      icon: GitBranch,
      stats: '10 links tracked',
      link: '/visualizations/sankey',
    },
    {
      id: 'treemap',
      title: 'Risk Distribution Treemap',
      description: 'Hierarchical visualization of entity value and risk',
      icon: LayoutGrid,
      stats: '9 entities mapped',
      link: '/visualizations/treemap',
    },
  ];

  return (
    <main className="workspace-page custom-scrollbar">
      <div className="workspace-content">
        <WorkspaceHeader icon={BarChart3} title="Visualizations" description="Explore case activity, transaction timing, and fund flows." />
        <div className="workspace-grid">
          {visualizations.map(viz => (
            <Link key={viz.id} href={viz.link} className="panel visualization-card">
              <div className="flex items-start justify-between gap-2">
                <span className="workspace-heading-icon"><viz.icon size={19} /></span>
                <ArrowUpRight size={16} aria-hidden="true" className="text-ink-2" />
              </div>
              <div>
                <h2 className="text-balance text-base font-semibold">{viz.title}</h2>
                <p className="mt-1 text-pretty text-ink-1">{viz.description}</p>
              </div>
              <span className="mono mt-auto text-xs text-ink-2">{viz.stats}</span>
            </Link>
          ))}
        </div>
      </div>
    </main>
  );
}
