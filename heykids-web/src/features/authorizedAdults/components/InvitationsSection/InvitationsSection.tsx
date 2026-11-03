import { useRef, useState } from 'react';
import { Check, X } from 'lucide-react';
import { ErrorNotice } from '../../../../shared/components/ErrorNotice';
import { formatDateTime } from '../../../../shared/format/formatDateTime';
import { adultsService } from '../../api/adultsService';
import { describeAdultsError } from '../../errors';
import type { AdultInvitation, InvitationAnswer } from '../../types';
import styles from './InvitationsSection.module.scss';

interface InvitationsSectionProps {
  invitations: AdultInvitation[];
  // Recarga la lista después de responder.
  onAnswered: () => Promise<void> | void;
}

// Invitaciones que recibió ESTE adulto para chatear con el hijo de un tutor. La
// invitación no dice quién la hizo (el backend no lo expone). Aceptar no activa
// nada por sí solo: los tutores del hijo todavía tienen que aprobarla.
export function InvitationsSection({ invitations, onAnswered }: InvitationsSectionProps) {
  const [isBusy, setIsBusy] = useState(false);
  const busyRef = useRef(false);
  const [error, setError] = useState<string | null>(null);
  const [notice, setNotice] = useState<string | null>(null);

  async function answer(invitation: AdultInvitation, response: InvitationAnswer) {
    if (busyRef.current) return;
    busyRef.current = true;
    setIsBusy(true);
    setError(null);
    setNotice(null);
    try {
      await adultsService.decideInvitation(invitation.id, response);
      setNotice(
        response === 'ACCEPTED'
          ? 'Aceptaste la invitación. Ahora la tienen que aprobar el tutor principal y otro tutor secundario del hijo.'
          : 'Rechazaste la invitación.',
      );
    } catch (e) {
      setError(describeAdultsError(e, 'invitation'));
    } finally {
      busyRef.current = false;
      setIsBusy(false);
    }
    await onAnswered();
  }

  if (invitations.length === 0 && !notice && !error) return null;

  return (
    <section className={styles.card} aria-label="Invitaciones recibidas">
      <h2 className={styles.title}>Invitaciones para vos</h2>
      {notice && (
        <p className={styles.notice} role="status">
          {notice}
        </p>
      )}
      {error && <ErrorNotice message={error} />}
      <div className={styles.list}>
        {invitations.map((invitation) => (
          <div key={invitation.id} className={styles.item}>
            <div className={styles.info}>
              <span className={styles.text}>
                Un tutor de <strong>@{invitation.child_alias}</strong> quiere autorizarte para chatear con ese hijo.
              </span>
              <span className={styles.meta}>Recibida {formatDateTime(invitation.created_at)}</span>
            </div>
            <div className={styles.actions}>
              <button
                type="button"
                className={styles.accept}
                onClick={() => answer(invitation, 'ACCEPTED')}
                disabled={isBusy}
              >
                <Check size={14} /> Aceptar
              </button>
              <button
                type="button"
                className={styles.reject}
                onClick={() => answer(invitation, 'REJECTED')}
                disabled={isBusy}
              >
                <X size={14} /> Rechazar
              </button>
            </div>
          </div>
        ))}
      </div>
    </section>
  );
}
