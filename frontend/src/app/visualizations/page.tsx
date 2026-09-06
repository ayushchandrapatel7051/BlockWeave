'use client';

import { useState } from 'react';
import { BarChart3, TrendingUp, Calendar, GitBranch, LayoutGrid, Activity } from 'lucide-react';
import Link from 'next/link';

export default function VisualizationsHub() {
  const visualizations = [
    {
      id: 'heatmap',
      title: 'Activity Heat Calendar',
      description: 'GitHub-style activity calendar showing daily case volume',
      icon: Calendar,
      color: 'var(--good)',
      stats: '365 days tracked',
      link: '/visualizations/heatmap',
    },
    {
      id: 'timeline',
      title: 'Transaction Timeline',
      description: 'Temporal visualization with zoom and scrubbing controls',
      icon: Activity,
      color: 'var(--info)',
      stats: '100+ transactions',
      link: '/visualizations/timeline',
    },
    {
      id: 'sankey',
      title: 'Money Flow Diagram',
      description: 'Sankey diagram showing fund movements between entities',
      icon: GitBranch,
      color: 'var(--warn)',
      stats: '10 links tracked',
      link: '/visualizations/sankey',
    },
    {
      id: 'treemap',
      title: 'Risk Distribution Treemap',
      description: 'Hierarchical visualization of entity value and risk',
      icon: LayoutGrid,
      color: 'var(--crit)',
      stats: '9 entities mapped',
      link: '/visualizations/treemap',
    },
  ];

  return (
    <main className="workspace" style={{ gridColumn: '2', gridRow: '2', display: 'flex', flexDirection: 'column' }}>
      <div style={{ padding: '32px', flex: 1, overflow: 'auto' }} className="custom-scrollbar">
        <div style={{ maxWidth: '1400px', margin: '0 auto' }}>
          {/* Header */}
          <div style={{ marginBottom: '32px' }}>
            <h1 style={{ fontSize: '32px', fontWeight: '600', color: 'var(--ink-0)', marginBottom: '8px' }}>
              Advanced Visualizations
            </h1>
            <p style={{ fontSize: '14px', color: 'var(--ink-3)' }}>
              Powerful interactive data visualization tools for blockchain intelligence analysis
            </p>
          </div>

          {/* Visualization Grid */}
          <div style={{ display: 'grid', gridTemplateColumns: 'repeat(2, 1fr)', gap: '24px' }}>
            {visualizations.map((viz) => (
              <Link key={viz.id} href={viz.link} style={{ textDecoration: 'none' }}>
                <div
                  className="panel"
                  style={{
                    padding: '32px',
                    border: '1px solid var(--line)',
                    borderRadius: '12px',
                    cursor: 'pointer',
                    transition: 'all 0.2s',
                    height: '100%',
                  }}
                  onMouseEnter={(e) => {
                    e.currentTarget.style.borderColor = viz.color;
                    e.currentTarget.style.transform = 'translateY(-4px)';
                    e.currentTarget.style.boxShadow = `0 8px 24px ${viz.color}20`;
                  }}
                  onMouseLeave={(e) => {
                    e.currentTarget.style.borderColor = 'var(--line)';
                    e.currentTarget.style.transform = 'translateY(0)';
                    e.currentTarget.style.boxShadow = 'none';
                  }}
                >
                  <div style={{
                    width: '56px',
                    height: '56px',
                    borderRadius: '12px',
                    background: `${viz.color}15`,
                    display: 'flex',
                    alignItems: 'center',
                    justifyContent: 'center',
                    marginBottom: '20px',
                  }}>
                    <viz.icon size={28} color={viz.color} />
                  </div>

                  <h3 style={{ fontSize: '18px', fontWeight: '600', color: 'var(--ink-0)', marginBottom: '8px' }}>
                    {viz.title}
                  </h3>

                  <p style={{ fontSize: '13px', color: 'var(--ink-3)', marginBottom: '16px', lineHeight: '1.6' }}>
                    {viz.description}
                  </p>

                  <div style={{
                    display: 'inline-block',
                    padding: '6px 12px',
                    background: 'var(--bg-3)',
                    borderRadius: '6px',
                    fontSize: '11px',
                    fontWeight: '600',
                    color: 'var(--ink-2)',
                  }}>
                    {viz.stats}
                  </div>
                </div>
              </Link>
            ))}
          </div>

          {/* Features List */}
          <div className="panel" style={{ padding: '32px', border: '1px solid var(--line)', marginTop: '32px' }}>
            <h2 style={{ fontSize: '20px', fontWeight: '600', color: 'var(--ink-0)', marginBottom: '24px' }}>
              Visualization Features
            </h2>

            <div style={{ display: 'grid', gridTemplateColumns: 'repeat(3, 1fr)', gap: '24px' }}>
              <div>
                <div style={{
                  width: '40px',
                  height: '40px',
                  borderRadius: '8px',
                  background: 'rgba(245, 165, 36, 0.15)',
                  display: 'flex',
                  alignItems: 'center',
                  justifyContent: 'center',
                  marginBottom: '12px',
                }}>
                  <TrendingUp size={20} color="var(--accent)" />
                </div>
                <h4 style={{ fontSize: '14px', fontWeight: '600', color: 'var(--ink-0)', marginBottom: '6px' }}>
                  Interactive Controls
                </h4>
                <p style={{ fontSize: '12px', color: 'var(--ink-3)', lineHeight: '1.6' }}>
                  Zoom, pan, and interact with all visualizations in real-time
                </p>
              </div>

              <div>
                <div style={{
                  width: '40px',
                  height: '40px',
                  borderRadius: '8px',
                  background: 'rgba(87, 199, 138, 0.15)',
                  display: 'flex',
                  alignItems: 'center',
                  justifyContent: 'center',
                  marginBottom: '12px',
                }}>
                  <BarChart3 size={20} color="var(--good)" />
                </div>
                <h4 style={{ fontSize: '14px', fontWeight: '600', color: 'var(--ink-0)', marginBottom: '6px' }}>
                  High-Performance Canvas
                </h4>
                <p style={{ fontSize: '12px', color: 'var(--ink-3)', lineHeight: '1.6' }}>
                  Smooth 60fps rendering using HTML5 Canvas API
                </p>
              </div>

              <div>
                <div style={{
                  width: '40px',
                  height: '40px',
                  borderRadius: '8px',
                  background: 'rgba(107, 163, 255, 0.15)',
                  display: 'flex',
                  alignItems: 'center',
                  justifyContent: 'center',
                  marginBottom: '12px',
                }}>
                  <Activity size={20} color="var(--info)" />
                </div>
                <h4 style={{ fontSize: '14px', fontWeight: '600', color: 'var(--ink-0)', marginBottom: '6px' }}>
                  Real-Time Updates
                </h4>
                <p style={{ fontSize: '12px', color: 'var(--ink-3)', lineHeight: '1.6' }}>
                  Live data updates with WebSocket support
                </p>
              </div>
            </div>
          </div>
        </div>
      </div>
    </main>
  );
}
