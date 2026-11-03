import { useState } from 'react';
import { describeError } from '../../../../shared/api/describeError';
import { familyService } from '../../api/familyService';
import { ConfirmPanel } from '../ConfirmPanel';
import styles from './FamilyManagement.module.scss';

interface FamilyManagementProps {
  familyId: string;
  // Archivar solo existe para una Family sin hijos. Y si es la única del tutor
  // no se ofrece: FamilyPage le crearía otra vacía en la próxima visita.
  canArchive: boolean;
  // La lista de Families cambió (se archivó o se salió): hay que volver a leerla.
  onChanged: () => void;
}

type Pending = 'archive' | 'leave' | null;

const MESSAGES: Record<Exclude<Pending, null>, { message: string; confirmLabel: string }> = {
  archive: {
    message:
      'Esta familia no tiene hijos ni invitaciones pendientes. Si la archivás, deja de aparecer en tu lista y no hay forma de reactivarla desde la app.',
    confirmLabel: 'Archivar familia',
  },
  leave: {
    message:
      'Vas a dejar de formar parte de esta familia y se revocan tus tutelas secundarias en ella. Para volver, un tutor principal tendría que invitarte de nuevo.',
    confirmLabel: 'Salir de la familia',
  },
};

// Acciones estructurales sobre una Family (archivar, salir) del contrato real de
// families. No hay renombrar a propósito: el tutor nunca ve el nombre de la
// Family (decisión del usuario, 2026-09-06/07) — ver FamilyPage. Las reglas se
// muestran de antemano; si igual el backend dice que no (409), se muestra su
// respuesta y no se cierra nada.
export function FamilyManagement({ familyId, canArchive, onChanged }: FamilyManagementProps) {
  const [pending, setPending] = useState<Pending>(null);
  const [error, setError] = useState<string | null>(null);
  const [isBusy, setIsBusy] = useState(false);

  function open(action: Exclude<Pending, null>) {
    setError(null);
    setPending(action);
  }

  async function confirm() {
    if (!pending) return;
    setError(null);
    setIsBusy(true);
    try {
      if (pending === 'archive') await familyService.archiveFamily(familyId);
      else await familyService.leaveFamily(familyId);
      setPending(null);
      onChanged();
    } catch (e) {
      setError(describeError(e));
    } finally {
      setIsBusy(false);
    }
  }

  return (
    <section className={styles.section} aria-label="Gestionar esta familia">
      <h3 className={styles.title}>Gestionar esta familia</h3>

      {!pending && (
        <div className={styles.actions}>
          {canArchive && (
            <button type="button" className={styles.action} onClick={() => open('archive')}>
              Archivar familia vacía
            </button>
          )}
          <button type="button" className={styles.action} onClick={() => open('leave')}>
            Salir de esta familia
          </button>
        </div>
      )}

      {!pending && (
        <p className={styles.rules}>
          Para salir no podés ser tutor principal de ningún hijo (transferí antes la tutela) y cada hijo tiene que
          seguir con al menos dos tutores adultos, uno de ellos principal.
        </p>
      )}

      {pending && (
        <ConfirmPanel
          message={MESSAGES[pending].message}
          confirmLabel={MESSAGES[pending].confirmLabel}
          onConfirm={confirm}
          onCancel={() => setPending(null)}
          isBusy={isBusy}
          error={error}
        />
      )}
    </section>
  );
}
