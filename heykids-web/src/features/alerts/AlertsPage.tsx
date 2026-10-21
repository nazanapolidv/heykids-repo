import { PageHeader } from '../../shared/components/PageHeader';
import { ErrorNotice } from '../../shared/components/ErrorNotice';
import { LoadingState } from '../../shared/components/LoadingState';
import { AlertItem } from './components/AlertItem';
import { useAlerts } from './context/AlertsContext';
import { useChildAliases } from './hooks/useChildAliases';
import styles from './AlertsPage.module.scss';

// Bandeja de alertas del tutor (RF-08), contra GET /v1/alerts/ (M7). El estado
// vive en AlertsContext, compartido con el menú y el Resumen.
//
// El backend solo informa quién, cuándo y si ya se leyó: no hay motivo, nivel
// de riesgo ni texto del mensaje (por privacidad, a propósito), así que esta
// pantalla es una bandeja de avisos y no un semáforo. Tampoco dice que se haya
// notificado a nadie: una alerta registrada no es una alerta entregada.

export function AlertsPage() {
  const { alerts, isLoading, loadError, hasMore, isLoadingMore, moreError, unreadCount, reload, loadMore, markRead } =
    useAlerts();
  const aliases = useChildAliases();

  const subtitle =
    unreadCount > 0
      ? `${unreadCount}${hasMore ? '+' : ''} sin leer · del aviso más reciente al más antiguo.`
      : 'Avisos sobre la actividad de tus hijos, del más reciente al más antiguo.';

  return (
    <div>
      <PageHeader title="Alertas" subtitle={subtitle} />

      <p className={styles.note}>
        Por privacidad, acá solo ves que se registró una alerta, cuándo ocurrió y sobre qué hijo o hija. No se muestra
        el contenido de los mensajes.
      </p>

      {isLoading && <LoadingState label="Cargando alertas…" />}
      {loadError && <ErrorNotice message={loadError} onRetry={reload} />}

      {!isLoading && !loadError && (
        <>
          {alerts.length === 0 && (
            <p className={styles.status}>No tenés alertas. Cuando se registre una, la vas a ver acá.</p>
          )}

          <div className={styles.list}>
            {alerts.map((alert) => (
              <AlertItem
                key={alert.alert_id}
                alert={alert}
                childAlias={aliases.get(alert.subject_child_id) ?? null}
                onMarkRead={markRead}
              />
            ))}
          </div>

          {moreError && <ErrorNotice message={moreError} />}
          {hasMore && (
            <button type="button" className={styles.moreButton} onClick={loadMore} disabled={isLoadingMore}>
              {isLoadingMore ? 'Cargando…' : 'Cargar más alertas'}
            </button>
          )}
        </>
      )}
    </div>
  );
}
