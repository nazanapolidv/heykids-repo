import { Link } from 'react-router-dom';
import { Users, UserCheck, Inbox, ShieldAlert, Smartphone } from 'lucide-react';
import { PageHeader } from '../../shared/components/PageHeader';
import { useSupervisedChildren } from '../contacts/hooks/useSupervisedChildren';
import { MOCK_ALERTS } from '../alerts/mockData';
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
// Hijos, contactos, bloqueos y solicitudes pendientes son reales (backend M2 y
// M3). Alertas y dispositivos siguen siendo datos de ejemplo hasta que existan
// M7 y M9: sus tiles llevan la marca "Ejemplo" y no se muestran por hijo,
// porque los ids de esos datos no corresponden a hijos reales.

const MOCK_BADGE = 'Ejemplo';

export function DashboardOverviewPage() {
  const { supervisedChildren, isLoading: childrenLoading, error: childrenError } = useSupervisedChildren();
  const {
    overview,
    isLoading: overviewLoading,
    error: overviewError,
    reload,
  } = useFamilyOverview(supervisedChildren, !childrenLoading && !childrenError);

  const openAlertsCount = MOCK_ALERTS.filter((alert) => alert.status === 'OPEN').length;
  const activeDevicesCount = MOCK_DEVICES.filter((device) => device.status === 'ACTIVE').length;

  const isLoading = childrenLoading || overviewLoading;
  const pendingValue = overview
    ? `${overview.pendingRequests}${overview.hasMorePendingRequests ? '+' : ''}`
    : '—';

  return (
    <div>
      <PageHeader title="Resumen" subtitle="Vistazo general de tu familia en HeyKids!." />

      {childrenError && <p className={styles.error}>{childrenError}</p>}
      {overviewError && !childrenError && (
        <div className={styles.errorRow}>
          <p className={styles.error}>{overviewError}</p>
          <button type="button" className={styles.retryButton} onClick={reload}>
            Reintentar
          </button>
        </div>
      )}

      <div className={styles.stats}>
        <StatTile icon={<Users size={20} />} label="Hijos" value={childrenError ? '—' : supervisedChildren.length} />
        <StatTile
          icon={<UserCheck size={20} />}
          label="Contactos activos"
          value={overview ? overview.activeContactsTotal : '—'}
          to="/dashboard/contacts"
        />
        <StatTile icon={<Inbox size={20} />} label="Solicitudes por aprobar" value={pendingValue} to="/dashboard/contacts" />
        <StatTile icon={<ShieldAlert size={20} />} label="Alertas abiertas" value={openAlertsCount} badge={MOCK_BADGE} />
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
