import { useCallback, useEffect, useMemo, useState } from 'react';
import { PageHeader } from '../../shared/components/PageHeader';
import { describeError } from '../../shared/api/describeError';
import { ErrorNotice } from '../../shared/components/ErrorNotice';
import { LoadingState } from '../../shared/components/LoadingState';
import { contactService } from './api/contactService';
import { ApprovalItem } from './components/ApprovalItem';
import { BlocksSection } from './components/BlocksSection';
import { ChildContactsSection } from './components/ChildContactsSection';
import { useSupervisedChildren } from './hooks/useSupervisedChildren';
import type { ContactApproval } from './types';
import styles from './ContactsPage.module.scss';

// Aprobación de solicitudes de contacto entre hijos (RF-05), contra el
// contrato real de heykids-backend/modules/contacts (M3, mergeado a main).
// El backend ya filtra approvals/pending/ a las aprobaciones donde el tutor
// autenticado es PRIMARY vigente del hijo — acá no hace falta resolver eso.
//
// Una ContactRequest siempre tiene una ContactApproval por lado (una por
// cada hijo del par) — el backend las crea así sin excepción, sin importar
// si comparten tutor. Cuando el tutor autenticado es PRIMARY de los dos
// hijos (ej. hermanos), ambas approvals le aparecen en su propia lista: se
// agrupan acá por request_id y se muestran como una sola fila con una única
// decisión que resuelve los dos lados a la vez (decisión del usuario,
// 2026-09-12). En el caso normal (dos familias distintas) cada tutor solo
// ve una approval, así que el agrupado no cambia nada para ese caso.
//
// Decidir un lado puede resolver la request entera (p. ej. un rechazo la
// termina) sin que el campo decision del otro lado cambie — por eso se
// recarga la lista completa después de cada decisión en vez de solo sacar
// la fila tocada: así una approval hermana que dejó de ser accionable
// desaparece también.

interface GroupedApproval {
  requestId: string;
  approvalIds: string[];
  childAlias: string;
  otherAlias: string;
  createdAt: string;
}

function groupByRequest(approvals: ContactApproval[]): GroupedApproval[] {
  const groups = new Map<string, ContactApproval[]>();

  for (const approval of approvals) {
    const group = groups.get(approval.request_id) ?? [];
    group.push(approval);
    groups.set(approval.request_id, group);
  }

  return Array.from(groups.entries()).map(([requestId, group]) => ({
    requestId,
    approvalIds: group.map((approval) => approval.id),
    childAlias: group[0].child_alias,
    otherAlias: group[0].other_alias,
    createdAt: group[0].created_at,
  }));
}

export function ContactsPage() {
  const {
    supervisedChildren,
    isLoading: childrenLoading,
    error: childrenError,
  } = useSupervisedChildren();
  const [approvals, setApprovals] = useState<ContactApproval[]>([]);
  const [isLoading, setIsLoading] = useState(true);
  const [loadError, setLoadError] = useState<string | null>(null);
  const [decidingRequestId, setDecidingRequestId] = useState<string | null>(null);
  const [actionError, setActionError] = useState<string | null>(null);

  const load = useCallback(async () => {
    try {
      const response = await contactService.listPendingApprovals();
      setApprovals(response.results);
      setLoadError(null);
    } catch (error) {
      setLoadError(describeError(error));
    } finally {
      setIsLoading(false);
    }
  }, []);

  useEffect(() => {
    load();
  }, [load]);

  const groupedApprovals = useMemo(() => groupByRequest(approvals), [approvals]);

  async function decide(requestId: string, action: () => Promise<unknown>) {
    setActionError(null);
    setDecidingRequestId(requestId);
    try {
      await action();
    } catch (error) {
      setActionError(describeError(error));
    } finally {
      setDecidingRequestId(null);
      await load();
    }
  }

  // Aprobar de verdad requiere las dos approvals (el backend solo crea la
  // relación cuando ambas quedan APPROVED). Rechazar, en cambio, termina la
  // request completa con un solo lado — mandar el rechazo también al otro
  // approval_id siempre llega tarde (la request ya no está PENDING) y el
  // backend responde 409, aunque el resultado final ya sea el correcto.
  function handleApprove(requestId: string, approvalIds: string[]) {
    return decide(requestId, () => Promise.all(approvalIds.map((id) => contactService.approveContactRequest(id))));
  }

  function handleReject(requestId: string, approvalIds: string[]) {
    return decide(requestId, () => contactService.rejectContactRequest(approvalIds[0]));
  }

  return (
    <div>
      <PageHeader
        title="Contactos"
        subtitle="Aprobá solicitudes, mirá con quién se comunican tus hijos y gestioná sus bloqueos."
      />

      <h2 className={styles.sectionTitle}>Solicitudes pendientes</h2>

      {isLoading && <LoadingState />}
      {loadError && <ErrorNotice message={loadError} onRetry={load} />}
      {actionError && <ErrorNotice message={actionError} />}

      {!isLoading && !loadError && (
        <div className={styles.list}>
          {groupedApprovals.length === 0 && (
            <p className={styles.empty}>No tenés solicitudes de contacto pendientes de aprobar.</p>
          )}
          {groupedApprovals.map((group) => (
            <ApprovalItem
              key={group.requestId}
              childAlias={group.childAlias}
              otherAlias={group.otherAlias}
              createdAt={group.createdAt}
              isDeciding={decidingRequestId === group.requestId}
              onApprove={() => handleApprove(group.requestId, group.approvalIds)}
              onReject={() => handleReject(group.requestId, group.approvalIds)}
            />
          ))}
        </div>
      )}

      {childrenLoading && <LoadingState label="Cargando tus hijos…" />}
      {childrenError && <ErrorNotice message={childrenError} />}

      {!childrenLoading && !childrenError && (
        <>
          <ChildContactsSection supervisedChildren={supervisedChildren} />
          <BlocksSection supervisedChildren={supervisedChildren} />
        </>
      )}
    </div>
  );
}
