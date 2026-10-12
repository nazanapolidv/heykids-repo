import { useState } from 'react';
import { PageHeader } from '../../shared/components/PageHeader';
import { PreviewNotice } from '../../shared/components/PreviewNotice';
import { getChildDisplayName } from '../../shared/mocks/family';
import { MOCK_ALERTS } from './mockData';
import { AlertItem } from './components/AlertItem';
import type { Alert } from './types';
import styles from './AlertsPage.module.scss';

// Visualización de alertas generadas por el Risk Engine (semáforo
// verde/amarillo/rojo). Reutiliza la clase utilitaria .risk-badge de
// src/styles/global.scss.
//
// Usa datos mock (ver mockData.ts) porque alertsService todavía no tiene
// un endpoint real contra el cual pegar (ver memoria project-backend-state).

export function AlertsPage() {
  const [alerts, setAlerts] = useState<Alert[]>(MOCK_ALERTS);

  function updateStatus(id: string, status: Alert['status']) {
    setAlerts((prev) => prev.map((alert) => (alert.id === id ? { ...alert, status } : alert)));
  }

  const sorted = [...alerts].sort((a, b) => (a.createdAt < b.createdAt ? 1 : -1));

  return (
    <div>
      <PageHeader title="Alertas" subtitle="Alertas generadas por el Risk Engine, ordenadas por más recientes." />
      <PreviewNotice pending="las alertas reales del servidor" />
      <div className={styles.list}>
        {sorted.map((alert) => (
          <AlertItem
            key={alert.id}
            alert={alert}
            childName={getChildDisplayName(alert.childId)}
            onMarkSeen={(id) => updateStatus(id, 'SEEN')}
            onResolve={(id) => updateStatus(id, 'RESOLVED')}
          />
        ))}
      </div>
    </div>
  );
}
