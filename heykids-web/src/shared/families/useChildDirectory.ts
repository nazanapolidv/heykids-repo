import { useEffect, useState } from 'react';
import { describeError } from '../api/describeError';
import { familiesDirectory } from './familiesDirectory';
import type { Child } from './types';

// Hijos del tutor de todas sus familias, tal como los devuelve families (solo
// tutelas activas). Es la lista base de las pantallas que trabajan "por hijo"
// y solo necesitan id y alias; si hace falta el rol del tutor sobre cada hijo,
// ver useSupervisedChildren en contacts. familyIdByChild dice en qué familia
// está cada hijo, para las operaciones que piden el family_id además del hijo.
export function useChildDirectory() {
  const [children, setChildren] = useState<Child[]>([]);
  const [familyIdByChild, setFamilyIdByChild] = useState<Record<string, string>>({});
  const [isLoading, setIsLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);

  useEffect(() => {
    let cancelled = false;

    async function load() {
      try {
        const families = await familiesDirectory.listFamilies();
        const byFamily = await Promise.all(families.map((family) => familiesDirectory.listChildren(family.id)));
        if (!cancelled) {
          setChildren(byFamily.flat());
          setFamilyIdByChild(
            Object.fromEntries(byFamily.flatMap((list, index) => list.map((child) => [child.id, families[index].id]))),
          );
        }
      } catch (e) {
        if (!cancelled) setError(describeError(e));
      } finally {
        if (!cancelled) setIsLoading(false);
      }
    }

    load();
    return () => {
      cancelled = true;
    };
  }, []);

  return { children, familyIdByChild, isLoading, error };
}
