import { useEffect, useState } from 'react';
import { familyService } from '../../api/familyService';
import type { GuardianInvitation } from '../../types';
import styles from './ReceivedInvitations.module.scss';

// Invitaciones a ser tutor secundario de un hijo ajeno, recibidas por el
// tutor autenticado (GET /families/guardian-invitations/, ya filtra a
// PENDING no vencidas). No depende de la Family propia del tutor: puede
// tener cero, una o varias, sin relación con lo que se ve en el resto de
// FamilyPage.

export function ReceivedInvitations() {
  const [invitations, setInvitations] = useState<GuardianInvitation[]>([]);
  const [isLoading, setIsLoading] = useState(true);

  useEffect(() => {
    familyService
      .listReceivedInvitations()
      .then(setInvitations)
      .catch(() => setInvitations([]))
      .finally(() => setIsLoading(false));
  }, []);

  async function handleAccept(invitationId: string) {
    await familyService.acceptInvitation(invitationId);
    setInvitations((prev) => prev.filter((inv) => inv.id !== invitationId));
  }

  async function handleReject(invitationId: string) {
    await familyService.rejectInvitation(invitationId);
    setInvitations((prev) => prev.filter((inv) => inv.id !== invitationId));
  }

  if (isLoading || invitations.length === 0) return null;

  return (
    <div className={styles.wrapper}>
      <h3 className={styles.title}>Invitaciones recibidas</h3>
      {invitations.map((invitation) => (
        <div key={invitation.id} className={styles.row}>
          <span>
            @{invitation.invited_by.alias} te invitó a ser tutor secundario de @{invitation.child.alias}
          </span>
          <div className={styles.actions}>
            <button type="button" className={styles.acceptButton} onClick={() => handleAccept(invitation.id)}>
              Aceptar
            </button>
            <button type="button" className={styles.rejectButton} onClick={() => handleReject(invitation.id)}>
              Rechazar
            </button>
          </div>
        </div>
      ))}
    </div>
  );
}
