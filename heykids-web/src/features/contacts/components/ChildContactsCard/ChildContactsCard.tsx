import { useCallback, useEffect, useState } from 'react';
import { ApiError } from '../../../../shared/api/apiClient';
import { contactService } from '../../api/contactService';
import { formatDateTime } from '../../../../shared/format/formatDateTime';
import type { ChildContactRequest, ContactRelationship, ContactRequestStatus, SupervisedChild } from '../../types';
import { ContactRelationshipItem } from '../ContactRelationshipItem';
import styles from './ChildContactsCard.module.scss';

const REQUEST_STATUS_LABELS: Record<ContactRequestStatus, string> = {
  PENDING: 'Pendiente',
  APPROVED: 'Aprobada',
  REJECTED: 'Rechazada',
  CANCELLED: 'Cancelada',
};

function describeError(error: unknown): string {
  return error instanceof ApiError ? error.message : 'No pudimos conectar con el servidor.';
}

interface ChildContactsCardProps {
  child: SupervisedChild;
  // Cambia cuando algún contacto se revocó: una relación aparece en la tarjeta
  // de los dos hijos del par, así que todas las tarjetas tienen que recargar.
  refreshToken: number;
  onRelationshipChanged: () => void;
}

// Contactos y solicitudes de un hijo (parte de RF-07, lado tutor). Los
// contactos incluyen activos y revocados; las solicitudes son el historial
// completo (las pendientes de decidir están en "Solicitudes pendientes").
// Revocar un contacto no modifica bloqueos ni el historial de solicitudes.
//
// El backend limita las lecturas de contactos (60 por minuto por usuario), así
// que el historial de solicitudes solo se pide cuando se abre — no hace falta
// para ver los contactos — y los errores tienen "Reintentar".

export function ChildContactsCard({ child, refreshToken, onRelationshipChanged }: ChildContactsCardProps) {
  const [relationships, setRelationships] = useState<ContactRelationship[]>([]);
  const [isLoading, setIsLoading] = useState(true);
  const [loadError, setLoadError] = useState<string | null>(null);
  const [revokingId, setRevokingId] = useState<string | null>(null);
  const [actionError, setActionError] = useState<string | null>(null);

  const [requests, setRequests] = useState<ChildContactRequest[] | null>(null);
  const [isLoadingRequests, setIsLoadingRequests] = useState(false);
  const [requestsError, setRequestsError] = useState<string | null>(null);

  const load = useCallback(async () => {
    try {
      const relationshipList = await contactService.listChildRelationships(child.id);
      // Activos primero; dentro de cada grupo, los más recientes arriba.
      setRelationships(
        [...relationshipList].sort((a, b) => {
          if (a.status !== b.status) return a.status === 'ACTIVE' ? -1 : 1;
          return a.created_at < b.created_at ? 1 : -1;
        }),
      );
      setLoadError(null);
    } catch (error) {
      setLoadError(describeError(error));
    } finally {
      setIsLoading(false);
    }
  }, [child.id]);

  useEffect(() => {
    load();
  }, [load, refreshToken]);

  async function loadRequests() {
    if (requests !== null || isLoadingRequests) return;
    setRequestsError(null);
    setIsLoadingRequests(true);
    try {
      setRequests(await contactService.listChildRequests(child.id));
    } catch (error) {
      setRequestsError(describeError(error));
    } finally {
      setIsLoadingRequests(false);
    }
  }

  async function handleRevoke(relationshipId: string) {
    setActionError(null);
    setRevokingId(relationshipId);
    try {
      await contactService.revokeRelationship(relationshipId);
    } catch (error) {
      setActionError(describeError(error));
    } finally {
      setRevokingId(null);
      // Recarga todas las tarjetas (incluida esta) vía refreshToken.
      onRelationshipChanged();
    }
  }

  return (
    <div className={styles.card}>
      <h3 className={styles.childAlias}>@{child.alias}</h3>

      {isLoading && <p className={styles.status}>Cargando...</p>}
      {loadError && (
        <div className={styles.errorRow}>
          <p className={styles.error}>{loadError}</p>
          <button type="button" className={styles.retryButton} onClick={load}>
            Reintentar
          </button>
        </div>
      )}
      {actionError && <p className={styles.error}>{actionError}</p>}

      {!isLoading && !loadError && (
        <>
          <div className={styles.list}>
            {relationships.length === 0 && <p className={styles.status}>Todavía no tiene contactos.</p>}
            {relationships.map((relationship) => (
              <ContactRelationshipItem
                key={relationship.id}
                relationship={relationship}
                canRevoke={child.isPrimary}
                isRevoking={revokingId === relationship.id}
                onRevoke={() => handleRevoke(relationship.id)}
              />
            ))}
          </div>

          <details
            className={styles.history}
            onToggle={(event) => {
              if (event.currentTarget.open) void loadRequests();
            }}
          >
            <summary className={styles.historySummary}>Historial de solicitudes</summary>

            {isLoadingRequests && <p className={styles.status}>Cargando...</p>}
            {requestsError && (
              <div className={styles.errorRow}>
                <p className={styles.error}>{requestsError}</p>
                <button type="button" className={styles.retryButton} onClick={loadRequests}>
                  Reintentar
                </button>
              </div>
            )}
            {requests !== null && requests.length === 0 && (
              <p className={styles.status}>Todavía no hay solicitudes.</p>
            )}
            {requests !== null && requests.length > 0 && (
              <ul className={styles.historyList}>
                {requests.map((request) => (
                  <li key={request.id} className={styles.historyRow}>
                    <span>
                      {request.direction === 'SENT' ? 'Enviada a' : 'Recibida de'} @{request.other_alias}
                    </span>
                    <span className={styles.historyMeta}>
                      {REQUEST_STATUS_LABELS[request.status]} · {formatDateTime(request.created_at)}
                    </span>
                  </li>
                ))}
              </ul>
            )}
          </details>
        </>
      )}
    </div>
  );
}
