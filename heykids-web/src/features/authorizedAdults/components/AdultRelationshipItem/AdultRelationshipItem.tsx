import { useState } from 'react';
import { Pause, Play, UserMinus } from 'lucide-react';
import { formatDateTime } from '../../../../shared/format/formatDateTime';
import { RELATIONSHIP_STATUS_LABEL } from '../../labels';
import type { AdultRelationship, AdultRequest, GuardianDecision, InterventionAction } from '../../types';
import { DecisionButtons } from '../DecisionButtons';
import styles from './AdultRelationshipItem.module.scss';

interface AdultRelationshipItemProps {
  relationship: AdultRelationship;
  // Revocación o reactivación que está esperando decisión, si hay una.
  pendingRequest: AdultRequest | undefined;
  hasDecided: boolean;
  isBusy: boolean;
  onIntervene: (action: InterventionAction) => void;
  // Decisión sobre la solicitud pendiente de esta autorización.
  onDecide: (decision: GuardianDecision) => void;
}

type Confirming = 'suspend' | 'revoke' | null;

export function AdultRelationshipItem({
  relationship,
  pendingRequest,
  hasDecided,
  isBusy,
  onIntervene,
  onDecide,
}: AdultRelationshipItemProps) {
  const [confirming, setConfirming] = useState<Confirming>(null);
  const alias = `@${relationship.adult_alias}`;
  const isRevoked = relationship.status === 'REVOKED';
  const isSuspended = relationship.status === 'SUSPENDED';

  function confirm(action: 'suspend' | 'revoke') {
    setConfirming(null);
    onIntervene(action);
  }

  return (
    <div className={styles.item}>
      <div className={styles.info}>
        <span className={styles.alias}>{alias}</span>
        <span className={`${styles.status} ${styles[relationship.status.toLowerCase()]}`}>
          {RELATIONSHIP_STATUS_LABEL[relationship.status]}
        </span>
        <span className={styles.meta}>
          Desde {formatDateTime(relationship.created_at)}
          {relationship.revoked_at && ` · Revocado ${formatDateTime(relationship.revoked_at)}`}
        </span>
      </div>

      {pendingRequest && (
        <div className={styles.pending}>
          <p className={styles.detail}>
            {pendingRequest.operation === 'REVOKE'
              ? `Hay una revocación pendiente: ${alias} queda suspendido hasta que se decida. `
              : `Hay una reactivación pendiente: ${alias} sigue suspendido hasta que se decida. `}
            Necesita la aprobación del tutor principal y de otro tutor secundario.
          </p>
          {hasDecided ? (
            <span className={styles.note}>Ya registraste tu decisión.</span>
          ) : (
            <DecisionButtons
              isBusy={isBusy}
              confirmApprove={
                pendingRequest.operation === 'REVOKE'
                  ? `¿Aprobar la revocación? ${alias} pierde la autorización y no se puede deshacer.`
                  : undefined
              }
              onApprove={() => onDecide('APPROVED')}
              onReject={() => onDecide('REJECTED')}
            />
          )}
        </div>
      )}

      {!pendingRequest && !isRevoked && confirming === null && (
        <div className={styles.actions}>
          {!isSuspended && (
            <button type="button" className={styles.button} onClick={() => setConfirming('suspend')} disabled={isBusy}>
              <Pause size={14} /> Suspender
            </button>
          )}
          {isSuspended && (
            <button type="button" className={styles.button} onClick={() => onIntervene('reactivate')} disabled={isBusy}>
              <Play size={14} /> Pedir reactivación
            </button>
          )}
          <button type="button" className={styles.danger} onClick={() => setConfirming('revoke')} disabled={isBusy}>
            <UserMinus size={14} /> Pedir revocación
          </button>
        </div>
      )}

      {confirming === 'suspend' && (
        <div className={styles.confirm}>
          <span className={styles.confirmText}>
            ¿Suspender? Se corta el chat con {alias} ya mismo. Para reactivarlo hacen falta el tutor principal y otro
            secundario.
          </span>
          <button type="button" className={styles.button} onClick={() => setConfirming(null)}>
            Cancelar
          </button>
          <button type="button" className={styles.confirmButton} onClick={() => confirm('suspend')} disabled={isBusy}>
            Suspender
          </button>
        </div>
      )}

      {confirming === 'revoke' && (
        <div className={styles.confirm}>
          <span className={styles.confirmText}>
            ¿Pedir la revocación? {alias} queda suspendido ya mismo hasta que el tutor principal y otro secundario la
            aprueben. Una revocación aprobada no se puede deshacer.
          </span>
          <button type="button" className={styles.button} onClick={() => setConfirming(null)}>
            Cancelar
          </button>
          <button type="button" className={styles.confirmButton} onClick={() => confirm('revoke')} disabled={isBusy}>
            Pedir revocación
          </button>
        </div>
      )}
    </div>
  );
}
