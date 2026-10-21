import { Link } from 'react-router-dom';
import { Users, UserCheck, Inbox, ShieldAlert, Smartphone } from 'lucide-react';
import { ErrorNotice } from '../../shared/components/ErrorNotice';
import { PageHeader } from '../../shared/components/PageHeader';
import { useSupervisedChildren } from '../contacts/hooks/useSupervisedChildren';
import { useAlerts } from '../alerts/context/AlertsContext';
import { MOCK_DEVICES } from '../devices/mockData';
import { StatTile } from './components/StatTile';
import { ChildSummaryCard } from './components/ChildSummaryCard';
import { useFamilyOverview } from './hooks/useFamilyOverview';
import styles from './DashboardOverviewPage.module.scss';

// Vista de resumen — punto de entrada al Centro de Control Parental.
// Es la ÚNICA pantalla que agrega datos de varias features (contacts, alerts,
// devices) a propósito: cumple el rol de raíz de composición del dashboard,
// igual que app/AppRouter.tsx — no una feature más. El resto de las features
// no debería importarse entre sí (ver README, "Convenciones").
//
// Hijos, contactos, bloqueos, solicitudes pendientes y alertas sin leer son
// reales (backend M2, M3 y M7). Los dispositivos siguen siendo datos de ejemplo
// hasta que exista M9: su tile lleva la marca "Ejemplo" y no se muestra por
// hijo, porque los ids de esos datos no corresponden a hijos reales.

const MOCK_BADGE = 'Ejemplo';

export function DashboardOverviewPage() {
  const { supervisedChildren, isLoading: childrenLoading, error: childrenError } = useSupervisedChildren();
  const {
    overview,
    isLoading: overviewLoading,
    error: overviewError,
    reload,
  } = useFamilyOverview(supervisedChildren, !childrenLoading && !childrenError);

  const { unreadCount, hasMore: alertsHaveMore, isLoading: alertsLoading, loadError: alertsError } = useAlerts();

  // Sin lista cargada (o con error) no se muestra un 0 que parezca real.
  const unreadAlertsValue = alertsLoading || alertsError ? '—' : `${unreadCount}${alertsHaveMore ? '+' : ''}`;
  const activeDevicesCount = MOCK_DEVICES.filter((device) => device.status === 'ACTIVE').length;

  const isLoading = childrenLoading || overviewLoading;
  const pendingValue = overview
    ? `${overview.pendingRequests}${overview.hasMorePendingRequests ? '+' : ''}`
    : '—';

  return (
    <div>
      <PageHeader title="Resumen" subtitle="Vistazo general de tu familia en HeyKids!." />

      {childrenError && <ErrorNotice message={childrenError} />}
      {overviewError && !childrenError && <ErrorNotice message={overviewError} onRetry={reload} />}

      <div className={styles.stats}>
        <StatTile icon={<Users size={20} />} label="Hijos" value={childrenError ? '—' : supervisedChildren.length} />
        <StatTile
          icon={<UserCheck size={20} />}
          label="Contactos activos"
          value={overview ? overview.activeContactsTotal : '—'}
          to="/dashboard/contacts"
        />
        <StatTile icon={<Inbox size={20} />} label="Solicitudes por aprobar" value={pendingValue} to="/dashboard/contacts" />
        <StatTile icon={<ShieldAlert size={20} />} label="Alertas sin leer" value={unreadAlertsValue} to="/dashboard/alerts" />
        <StatTile
          icon={<Smartphone size={20} />}
          label="Dispositivos activos"
          value={activeDevicesCount}
          badge={MOCK_BADGE}
        />
      </div>

      {!isLoading && !childrenError && supervisedChildren.length === 0 && (
        <p className={styles.empty}>
          Todavía no agregaste ningún hijo. <Link to="/dashboard/family">Crear una cuenta de hijo</Link>
        </p>
      )}

      <div className={styles.children}>
        {supervisedChildren.map((child) => {
          const childOverview = overview?.children.find((entry) => entry.child.id === child.id);

          return (
            <ChildSummaryCard
              key={child.id}
              childAlias={child.alias}
              roleLabel={child.isPrimary ? 'Tutor principal' : 'Tutor secundario'}
              activeContactsCount={childOverview ? childOverview.activeContacts : null}
              activeBlocksCount={childOverview ? childOverview.activeBlocks : null}
            />
          );
        })}
      </div>
    </div>
  );
}
