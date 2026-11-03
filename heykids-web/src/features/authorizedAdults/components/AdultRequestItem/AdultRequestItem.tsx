import { formatDateTime } from '../../../../shared/format/formatDateTime';
import type { AdultRequest, GuardianDecision } from '../../types';
import { DecisionButtons } from '../DecisionButtons';
import styles from './AdultRequestItem.module.scss';

interface AdultRequestItemProps {
  request: AdultRequest;
  // El tutor ya decidió en esta sesión. El listado no dice quién aprobó, así que
  // después de recargar la página el backend es quien avisa (409) si repite.
  hasDecided: boolean;
  isBusy: boolean;
  onDecide: (decision: GuardianDecision) => void;
}

// Una autorización nueva que todavía espera decisiones. El alta la completan
// tres cosas: que el adulto acepte, que apruebe el tutor principal y que apruebe
// otro tutor secundario. Quien la crea no queda aprobando.
export function AdultRequestItem({ request, hasDecided, isBusy, onDecide }: AdultRequestItemProps) {
  const adultAnswer =
    request.adult_decision === 'ACCEPTED'
      ? `@${request.adult_alias} ya aceptó.`
      : `Esperando que @${request.adult_alias} acepte.`;

  return (
    <div className={styles.item}>
      <div className={styles.info}>
        <span className={styles.alias}>@{request.adult_alias}</span>
        <span className={styles.status}>Pendiente</span>
        <span className={styles.meta}>Solicitada {formatDateTime(request.created_at)}</span>
      </div>
      <p className={styles.detail}>
        {adultAnswer} Necesita la aprobación del tutor principal y de otro tutor secundario.
      </p>
      {hasDecided ? (
        <span className={styles.note}>Ya registraste tu decisión.</span>
      ) : (
        <DecisionButtons
          isBusy={isBusy}
          onApprove={() => onDecide('APPROVED')}
          onReject={() => onDecide('REJECTED')}
        />
      )}
    </div>
  );
}
