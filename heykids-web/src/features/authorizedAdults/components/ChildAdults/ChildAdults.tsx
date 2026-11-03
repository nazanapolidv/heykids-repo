import { useRef, useState } from 'react';
import { ErrorNotice } from '../../../../shared/components/ErrorNotice';
import { LoadingState } from '../../../../shared/components/LoadingState';
import { formatDateTime } from '../../../../shared/format/formatDateTime';
import { ApiError } from '../../../../shared/api/apiClient';
import { adultsService } from '../../api/adultsService';
import { NOT_AVAILABLE_MESSAGE, describeAdultsError, isNotAvailable, type AdultsAction } from '../../errors';
import { useChildAdults } from '../../hooks/useChildAdults';
import { OPERATION_LABEL, REQUEST_STATUS_LABEL } from '../../labels';
import type { AdultRelationship, AdultRequest, GuardianDecision, InterventionAction } from '../../types';
import { AdultRelationshipItem } from '../AdultRelationshipItem';
import { AdultRequestItem } from '../AdultRequestItem';
import { AuthorizeAdultForm } from '../AuthorizeAdultForm';
import styles from './ChildAdults.module.scss';

interface ChildAdultsProps {
  childId: string;
  childAlias: string;
  // Hace falta para pedir una autorización nueva; undefined si no se pudo resolver.
  familyId: string | undefined;
  ownCode: string | undefined;
}

const INTERVENTION_SUCCESS: Record<InterventionAction, (alias: string) => string> = {
  suspend: (alias) => `Suspendimos a @${alias}: ya no puede chatear con el hijo.`,
  revoke: (alias) =>
    `Pedimos la revocación de @${alias}. Queda suspendido hasta que el tutor principal y otro tutor secundario la aprueben.`,
  reactivate: (alias) =>
    `Pedimos reactivar a @${alias}. Necesita la aprobación del tutor principal y de otro tutor secundario.`,
};

// Adultos autorizados de UN hijo. Quien lo usa le pone key = id del hijo: cambiar
// de hijo monta una instancia nueva (sin lista ni mensajes del anterior).
export function ChildAdults({ childId, childAlias, familyId, ownCode }: ChildAdultsProps) {
  const { relationships, requests, isLoading, error, reload } = useChildAdults(childId);
  const [isBusy, setIsBusy] = useState(false);
  // La guarda real contra una acción doble es la ref: el estado se actualiza recién
  // en el próximo render y dos clics seguidos lo verían libre los dos.
  const busyRef = useRef(false);
  const [actionError, setActionError] = useState<string | null>(null);
  const [notice, setNotice] = useState<string | null>(null);
  // Solicitudes sobre las que este tutor ya decidió (cada tutor decide una vez).
  const [decided, setDecided] = useState<ReadonlySet<string>>(new Set());

  function markDecided(requestId: string) {
    setDecided((prev) => new Set(prev).add(requestId));
  }

  // Corre una acción de escritura: una a la vez, con su mensaje de éxito o de error,
  // y recarga el estado real al terminar (también si falló: un 409 suele querer
  // decir que el estado cambió).
  async function run(action: AdultsAction, task: () => Promise<unknown>, success: string): Promise<boolean> {
    if (busyRef.current) return false;
    busyRef.current = true;
    setIsBusy(true);
    setActionError(null);
    setNotice(null);
    let succeeded = false;
    try {
      await task();
      succeeded = true;
      setNotice(success);
    } catch (e) {
      setActionError(describeAdultsError(e, action));
    } finally {
      busyRef.current = false;
      setIsBusy(false);
    }
    await reload(true);
    return succeeded;
  }

  function authorize(adultCode: string) {
    if (!familyId) {
      setActionError('No encontramos la familia de este hijo. Volvé a cargar la página.');
      return Promise.resolve(false);
    }
    return run(
      'authorize',
      () => adultsService.requestAuthorization({ familyId, childId, adultId: adultCode }),
      'Solicitud enviada. Ahora el adulto tiene que aceptar, y el tutor principal y otro tutor secundario tienen que aprobarla.',
    );
  }

  // Si el backend dice 409 es porque este tutor ya había decidido (o la solicitud
  // se cerró): en ambos casos no tiene sentido seguir ofreciéndole los botones.
  function decideWith(send: (id: string, decision: GuardianDecision) => Promise<unknown>) {
    return (request: AdultRequest, decision: GuardianDecision) =>
      run(
        'decide',
        async () => {
          try {
            await send(request.id, decision);
            markDecided(request.id);
          } catch (e) {
            if (e instanceof ApiError && e.status === 409) markDecided(request.id);
            throw e;
          }
        },
        decision === 'APPROVED' ? 'Registramos tu aprobación.' : 'Registramos tu rechazo.',
      );
  }

  const decideAdd = decideWith(adultsService.decideAsGuardian);
  const decideIntervention = decideWith(adultsService.decideIntervention);

  function intervene(relationship: AdultRelationship, action: InterventionAction) {
    return run(
      'intervene',
      () => adultsService.intervene(relationship.id, action),
      INTERVENTION_SUCCESS[action](relationship.adult_alias),
    );
  }

  if (isLoading) return <LoadingState label="Cargando adultos autorizados…" />;

  if (error) {
    if (isNotAvailable(error)) {
      return (
        <p className={styles.unavailable} role="status">
          {NOT_AVAILABLE_MESSAGE}
        </p>
      );
    }
    return <ErrorNotice message={describeAdultsError(error, 'load')} onRetry={() => reload()} />;
  }

  const pendingByRelationship = new Map<string, AdultRequest>();
  for (const request of requests) {
    if (request.status === 'PENDING' && request.operation !== 'ADD' && request.relationship_id) {
      pendingByRelationship.set(request.relationship_id, request);
    }
  }
  const pendingAdds = requests.filter((request) => request.operation === 'ADD' && request.status === 'PENDING');
  const history = requests.filter((request) => request.status !== 'PENDING');

  return (
    <section className={styles.card}>
      <AuthorizeAdultForm childAlias={childAlias} ownCode={ownCode} isBusy={isBusy} onSubmit={authorize} />

      {notice && (
        <p className={styles.notice} role="status">
          {notice}
        </p>
      )}
      {actionError && <ErrorNotice message={actionError} />}

      <h2 className={styles.heading}>Autorizados</h2>
      {relationships.length === 0 ? (
        <p className={styles.status}>@{childAlias} todavía no tiene adultos autorizados.</p>
      ) : (
        <div className={styles.list}>
          {relationships.map((relationship) => {
            const pending = pendingByRelationship.get(relationship.id);
            return (
              <AdultRelationshipItem
                key={relationship.id}
                relationship={relationship}
                pendingRequest={pending}
                hasDecided={pending ? decided.has(pending.id) : false}
                isBusy={isBusy}
                onIntervene={(action) => intervene(relationship, action)}
                onDecide={(decision) => pending && decideIntervention(pending, decision)}
              />
            );
          })}
        </div>
      )}

      {pendingAdds.length > 0 && (
        <>
          <h2 className={styles.heading}>Solicitudes para decidir</h2>
          <div className={styles.list}>
            {pendingAdds.map((request) => (
              <AdultRequestItem
                key={request.id}
                request={request}
                hasDecided={decided.has(request.id)}
                isBusy={isBusy}
                onDecide={(decision) => decideAdd(request, decision)}
              />
            ))}
          </div>
        </>
      )}

      {history.length > 0 && (
        <details className={styles.history}>
          <summary className={styles.historySummary}>Historial de solicitudes ({history.length})</summary>
          <ul className={styles.historyList}>
            {history.map((request) => (
              <li key={request.id} className={styles.historyRow}>
                <span>
                  {OPERATION_LABEL[request.operation]} · @{request.adult_alias}
                </span>
                <span className={styles.historyMeta}>
                  {REQUEST_STATUS_LABEL[request.status]}
                  {request.resolved_at && ` · ${formatDateTime(request.resolved_at)}`}
                </span>
              </li>
            ))}
          </ul>
        </details>
      )}
    </section>
  );
}
