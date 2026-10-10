import { useEffect, useState } from 'react';
import { ApiError } from '../../../shared/api/apiClient';
import { familiesDirectory } from '../../../shared/families/familiesDirectory';
import { useAuth } from '../../auth/context/AuthContext';
import type { SupervisedChild } from '../types';

// Hijos del tutor autenticado, con su familia y el rol del tutor sobre cada
// uno. Los endpoints de contactos son por hijo, así que las secciones de la
// pantalla parten de esta lista; se carga una sola vez y se comparte.
export function useSupervisedChildren() {
  const { session } = useAuth();
  const [supervisedChildren, setSupervisedChildren] = useState<SupervisedChild[]>([]);
  const [isLoading, setIsLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);

  useEffect(() => {
    let cancelled = false;

    async function load() {
      try {
        const families = await familiesDirectory.listFamilies();
        const childrenByFamily = await Promise.all(
          families.map(async (family) => ({
            familyId: family.id,
            children: await familiesDirectory.listChildren(family.id),
          })),
        );

        const supervised = await Promise.all(
          childrenByFamily.flatMap(({ familyId, children }) =>
            children.map(async (child): Promise<SupervisedChild> => {
              const guardians = await familiesDirectory.listGuardians(familyId, child.id);
              const isPrimary = guardians.some(
                (g) => g.guardian.id === session?.id && g.role === 'PRIMARY' && g.status === 'ACTIVE',
              );
              return { id: child.id, alias: child.alias, familyId, isPrimary };
            }),
          ),
        );

        if (!cancelled) setSupervisedChildren(supervised);
      } catch (e) {
        if (!cancelled) setError(e instanceof ApiError ? e.message : 'No pudimos conectar con el servidor.');
      } finally {
        if (!cancelled) setIsLoading(false);
      }
    }

    load();
    return () => {
      cancelled = true;
    };
  }, [session?.id]);

  return { supervisedChildren, isLoading, error };
}
