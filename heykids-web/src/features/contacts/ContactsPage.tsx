import { useCallback, useEffect, useState } from 'react';
import { PageHeader } from '../../shared/components/PageHeader';
import { ApiError } from '../../shared/api/apiClient';
import { contactService } from './api/contactService';
import { ApprovalItem } from './components/ApprovalItem';
import type { ContactApproval } from './types';
import styles from './ContactsPage.module.scss';

// Aprobación de solicitudes de contacto entre hijos (RF-05), contra el
// contrato real de heykids-backend/modules/contacts (M3, mergeado a main).
// El backend ya filtra approvals/pending/ a las aprobaciones donde el tutor
// autenticado es PRIMARY vigente del hijo — acá no hace falta resolver eso.
//
// Una ContactRequest tiene una ContactApproval por lado (una por cada hijo
// del par). Decidir un lado puede resolver la request entera (p. ej. un
// rechazo la termina), dejando la approval del otro lado sin poder decidirse
// aunque su propio campo decision siga en PENDING — por eso se recarga la
// lista completa después de cada decisión en vez de solo sacar la fila
// tocada: así la aprobación hermana desaparece si ya dejó de ser accionable.

export function ContactsPage() {
  const [approvals, setApprovals] = useState<ContactApproval[]>([]);
  const [isLoading, setIsLoading] = useState(true);
  const [loadError, setLoadError] = useState<string | null>(null);
  const [decidingId, setDecidingId] = useState<string | null>(null);
  const [actionError, setActionError] = useState<string | null>(null);

  const load = useCallback(async () => {
    try {
      const response = await contactService.listPendingApprovals();
      setApprovals(response.results);
      setLoadError(null);
    } catch (error) {
      setLoadError(error instanceof ApiError ? error.message : 'No pudimos conectar con el servidor.');
    } finally {
      setIsLoading(false);
    }
  }, []);

  useEffect(() => {
    load();
  }, [load]);

  async function handleDecision(approvalId: string, decide: (id: string) => Promise<ContactApproval>) {
    setActionError(null);
    setDecidingId(approvalId);
    try {
      await decide(approvalId);
    } catch (error) {
      setActionError(error instanceof ApiError ? error.message : 'No pudimos conectar con el servidor.');
    } finally {
      setDecidingId(null);
      await load();
    }
  }

  return (
    <div>
      <PageHeader
        title="Contactos"
        subtitle="Aprobá o rechazá las solicitudes de contacto entre hijos que requieren tu autorización."
      />

      {isLoading && <p>Cargando...</p>}
      {loadError && <p className={styles.error}>{loadError}</p>}
      {actionError && <p className={styles.error}>{actionError}</p>}

      {!isLoading && !loadError && (
        <div className={styles.list}>
          {approvals.length === 0 && (
            <p className={styles.empty}>No tenés solicitudes de contacto pendientes de aprobar.</p>
          )}
          {approvals.map((approval) => (
            <ApprovalItem
              key={approval.id}
              approval={approval}
              isDeciding={decidingId === approval.id}
              onApprove={(id) => handleDecision(id, contactService.approveContactRequest)}
              onReject={(id) => handleDecision(id, contactService.rejectContactRequest)}
            />
          ))}
        </div>
      )}
    </div>
  );
}
