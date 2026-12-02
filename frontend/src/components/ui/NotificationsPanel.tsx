'use client';

import { useState } from 'react';
import { X, AlertTriangle, Info, CheckCircle, Bell } from 'lucide-react';

export interface Notification {
  id: string;
  type: 'info' | 'warning' | 'critical' | 'success';
  title: string;
  message: string;
  timestamp: Date;
  read: boolean;
}

interface NotificationsPanelProps {
  isOpen: boolean;
  onClose: () => void;
}

export default function NotificationsPanel({ isOpen, onClose }: NotificationsPanelProps) {
  const [notifications, setNotifications] = useState<Notification[]>([
    {
      id: '1',
      type: 'critical',
      title: 'High-risk transfer detected',
      message: 'bc1qzh4k...9x2p transferred $0.88M with risk score 71',
      timestamp: new Date(Date.now() - 60000),
      read: false,
    },
    {
      id: '2',
      type: 'warning',
      title: 'Mixer interaction',
      message: 'bc1qam3...7k4v deposited to Tornado.cash',
      timestamp: new Date(Date.now() - 180000),
      read: false,
    },
    {
      id: '3',
      type: 'info',
      title: 'Attribution complete',
      message: '0x74a2f3...c19e → Upbit (97% confidence)',
      timestamp: new Date(Date.now() - 300000),
      read: true,
    },
    {
      id: '4',
      type: 'success',
      title: 'Case closed',
      message: 'CR-0876 investigation completed successfully',
      timestamp: new Date(Date.now() - 3600000),
      read: true,
    },
  ]);

  const markAsRead = (id: string) => {
    setNotifications(prev =>
      prev.map(notif => (notif.id === id ? { ...notif, read: true } : notif))
    );
  };

  const markAllAsRead = () => {
    setNotifications(prev => prev.map(notif => ({ ...notif, read: true })));
  };

  const deleteNotification = (id: string) => {
    setNotifications(prev => prev.filter(notif => notif.id !== id));
  };

  const unreadCount = notifications.filter(n => !n.read).length;

  const getIcon = (type: string) => {
    switch (type) {
      case 'critical':
        return <AlertTriangle size={16} color="var(--crit)" />;
      case 'warning':
        return <AlertTriangle size={16} color="var(--warn)" />;
      case 'success':
        return <CheckCircle size={16} color="var(--good)" />;
      default:
        return <Info size={16} color="var(--info)" />;
    }
  };

  const formatTimestamp = (date: Date) => {
    const diff = Date.now() - date.getTime();
    const minutes = Math.floor(diff / 60000);
    const hours = Math.floor(diff / 3600000);

    if (minutes < 1) return 'just now';
    if (minutes < 60) return `${minutes}m ago`;
    if (hours < 24) return `${hours}h ago`;
    return date.toLocaleDateString();
  };

  if (!isOpen) return null;

  return (
    <>
      <div
        className="fixed inset-0 z-40 bg-black bg-opacity-50"
        onClick={onClose}
      />
      <div className="fixed right-4 top-16 z-50 w-96 max-w-[calc(100vw-2rem)] max-h-[600px] panel border border-line-strong rounded-lg shadow-2xl">
        <div className="panel-header">
          <span className="panel-title">
            <Bell size={14} color="var(--accent)" /> Sample notifications
            {unreadCount > 0 && (
              <span className="px-2 py-1 text-xs rounded-full bg-crit text-white ml-2">
                {unreadCount}
              </span>
            )}
          </span>
          <button className="icon-button" aria-label="Close notifications" onClick={onClose}>
            <X size={16} />
          </button>
        </div>

        {notifications.length > 0 && unreadCount > 0 && (
          <div className="px-3 py-2 border-b border-line">
            <button
              className="mini-button text-xs"
              onClick={markAllAsRead}
            >
              Mark all as read
            </button>
          </div>
        )}

        <div className="panel-body custom-scrollbar max-h-[500px]">
          {notifications.length === 0 ? (
            <div className="empty-state py-12">
              <Bell size={40} color="var(--ink-3)" />
              <p className="mt-3">No notifications</p>
            </div>
          ) : (
            notifications.map(notification => (
              <div
                key={notification.id}
                className={`border-b border-line p-3 hover:bg-bg-2 cursor-pointer transition-colors ${
                  !notification.read ? 'bg-bg-2' : ''
                }`}
                onClick={() => markAsRead(notification.id)}
              >
                <div className="flex items-start gap-3">
                  <div className="mt-1">{getIcon(notification.type)}</div>
                  <div className="flex-1 min-w-0">
                    <div className="flex items-start justify-between gap-2">
                      <h4 className="font-semibold text-sm text-ink-0">
                        {notification.title}
                      </h4>
                      {!notification.read && (
                        <div className="w-2 h-2 rounded-full bg-accent flex-shrink-0 mt-1" />
                      )}
                    </div>
                    <p className="text-xs text-ink-2 mt-1 mono">
                      {notification.message}
                    </p>
                    <div className="flex items-center justify-between mt-2">
                      <span className="text-xs text-ink-3">
                        {formatTimestamp(notification.timestamp)}
                      </span>
                      <button
                        className="text-xs text-ink-3 hover:text-crit"
                        onClick={(e) => {
                          e.stopPropagation();
                          deleteNotification(notification.id);
                        }}
                      >
                        <X size={12} />
                      </button>
                    </div>
                  </div>
                </div>
              </div>
            ))
          )}
        </div>
      </div>
    </>
  );
}
