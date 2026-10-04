import { useCallback, useEffect, useState } from 'react';
import { ApiError } from '../../../shared/api/apiClient';
import { contactService } from '../../contacts/api/contactService';
import type { SupervisedChild } from '../../contacts/types';

// Conteos reales para el Resumen, calculados con las lecturas de contactos que
// ya existen (relaciones y bloqueos por hijo + aprobaciones pendientes).
//
// Una relación de contacto es entre dos hijos y aparece en la lista de cada uno:
// si dos hermanos son contactos entre sí, la misma relación se cuenta en los dos
// hijos pero una sola vez en el total, por eso el total se calcula por id.

export interface ChildOverview {
  child: SupervisedChild;
  activeContacts: number;
  activeBlocks: number;
}

export interface FamilyOverview {
  children: ChildOverview[];
  activeContactsTotal: number;
  // Solicitudes (no aprobaciones) por decidir. Si hay más de una página, el
  // número es un piso: se marca con hasMorePendingRequests.
  pendingRequests: number;
  hasMorePendingRequests: boolean;
}

// `enabled` evita calcular conteos con la lista de hijos todavía vacía: eso
// daría ceros que parecen reales.
export function useFamilyOverview(supervisedChildren: SupervisedChild[], enabled: boolean) {
  const [overview, setOverview] = useState<FamilyOverview | null>(null);
  const [isLoading, setIsLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);

  const load = useCallback(async () => {
    if (!enabled) return;
    try {
      const [perChild, pending] = await Promise.all([
        Promise.all(
          supervisedChildren.map(async (child) => {
            const [relationships, blocks] = await Promise.all([
              contactService.listChildRelationships(child.id),
              contactService.listChildBlocks(child.id),
            ]);
            return {
              child,
              activeRelationshipIds: relationships.filter((r) => r.status === 'ACTIVE').map((r) => r.id),
              activeBlocks: blocks.filter((b) => b.status === 'ACTIVE').length,
            };
          }),
        ),
        contactService.listPendingApprovals(),
      ]);

      setOverview({
        children: perChild.map(({ child, activeRelationshipIds, activeBlocks }) => ({
          child,
          activeContacts: activeRelationshipIds.length,
          activeBlocks,
        })),
        activeContactsTotal: new Set(perChild.flatMap((entry) => entry.activeRelationshipIds)).size,
        pendingRequests: new Set(pending.results.map((approval) => approval.request_id)).size,
        hasMorePendingRequests: pending.next !== null,
      });
      setError(null);
    } catch (e) {
      // Sin datos parciales ni viejos: mejor "—" que un conteo desactualizado.
      setOverview(null);
      setError(e instanceof ApiError ? e.message : 'No pudimos conectar con el servidor.');
    } finally {
      setIsLoading(false);
    }
  }, [supervisedChildren, enabled]);

  useEffect(() => {
    load();
  }, [load]);

  return { overview, isLoading, error, reload: load };
}
