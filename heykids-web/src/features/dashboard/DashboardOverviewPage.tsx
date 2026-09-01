import { Users, ShieldAlert, Smartphone } from 'lucide-react';
import { PageHeader } from '../../shared/components/PageHeader';
import { MOCK_CHILDREN_PROFILES } from '../../shared/mocks/family';
import { MOCK_SUPERVISION_SETTINGS, SUPERVISION_LEVEL_INFO } from '../supervision/mockData';
import { MOCK_ALERTS } from '../alerts/mockData';
import { MOCK_DEVICES } from '../devices/mockData';
import { StatTile } from './components/StatTile';
import { ChildSummaryCard } from './components/ChildSummaryCard';
import styles from './DashboardOverviewPage.module.scss';

// Vista de resumen — punto de entrada al Centro de Control Parental.
// Es la ÚNICA pantalla que agrega datos de varias features (supervision,
// alerts, devices) a propósito: cumple el rol de raíz de composición del
// dashboard, igual que app/AppRouter.tsx — no una feature más. El resto de
// las features no debería importarse entre sí (ver README, "Convenciones").
//
// Datos mock (ver shared/mocks/family.ts y el mockData.ts de cada feature)
// porque no existe backend real todavía (ver memoria project-backend-state).

export function DashboardOverviewPage() {
  const openAlertsCount = MOCK_ALERTS.filter((alert) => alert.status === 'OPEN').length;
  const activeDevicesCount = MOCK_DEVICES.filter((device) => device.status === 'ACTIVE').length;

  return (
    <div>
      <PageHeader title="Resumen" subtitle="Vistazo general de tu familia en HeyKids!." />

      <div className={styles.stats}>
        <StatTile icon={<Users size={20} />} label="Hijos" value={MOCK_CHILDREN_PROFILES.length} />
        <StatTile icon={<ShieldAlert size={20} />} label="Alertas abiertas" value={openAlertsCount} />
        <StatTile icon={<Smartphone size={20} />} label="Dispositivos activos" value={activeDevicesCount} />
      </div>

      <div className={styles.children}>
        {MOCK_CHILDREN_PROFILES.map((child) => {
          const setting = MOCK_SUPERVISION_SETTINGS.find((item) => item.childId === child.userId);
          const childOpenAlerts = MOCK_ALERTS.filter(
            (alert) => alert.childId === child.userId && alert.status === 'OPEN',
          ).length;
          const childActiveDevices = MOCK_DEVICES.filter(
            (device) => device.ownerId === child.userId && device.status === 'ACTIVE',
          ).length;

          return (
            <ChildSummaryCard
              key={child.userId}
              childName={child.displayName}
              supervisionLevelLabel={setting ? SUPERVISION_LEVEL_INFO[setting.level].label : 'Sin configurar'}
              openAlertsCount={childOpenAlerts}
              activeDevicesCount={childActiveDevices}
            />
          );
        })}
      </div>
    </div>
  );
}
