import {
  Activity, BarChart3, BookOpen, BriefcaseBusiness, Cpu, Eye, FileText, LayoutDashboard,
  MapPin, Network, Settings, Waypoints,
} from 'lucide-react';

export const overview = { label: 'Overview', href: '/', Icon: LayoutDashboard };
export const settings = { label: 'Settings', href: '/settings', Icon: Settings };

export const workspaceGroups = [
  {
    label: 'Investigations',
    items: [
      { label: 'Cases', href: '/cases', Icon: BriefcaseBusiness },
      { label: 'Graph', href: '/graph', Icon: Network },
      { label: 'Reports', href: '/reports', Icon: FileText },
    ],
  },
  {
    label: 'Monitoring',
    items: [
      { label: 'Watchlist', href: '/watchlist', Icon: Eye },
      { label: 'Feeds', href: '/feeds', Icon: Activity },
      { label: 'Map', href: '/map', Icon: MapPin },
    ],
  },
  {
    label: 'Data tools',
    items: [
      { label: 'Big Data & ML', href: '/bigdata', Icon: Cpu },
      { label: 'Analytics', href: '/analytics', Icon: BarChart3 },
      { label: 'Visualizations', href: '/visualizations', Icon: Waypoints },
      { label: 'Knowledge', href: '/knowledge', Icon: BookOpen },
    ],
  },
];

export function isWorkspacePath(pathname: string, href: string) {
  return pathname === href || (href !== '/' && pathname.startsWith(`${href}/`))
    || (href === '/graph' && pathname.startsWith('/analysis/'));
}
