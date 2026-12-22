import { useEffect, useState } from 'react';
import { useLocation } from 'react-router-dom';
import { describeError } from '../shared/api/describeError';
import { familiesDirectory } from '../shared/families/familiesDirectory';

export type AdultPanelAccess = 'guardian' | 'chat-only';

// El tipo de cuenta ADULT no implica tutela. Un adulto autorizado puede pasar
// a ser tutor más adelante; la relación se consulta al navegar y al volver a
// la pestaña, sin guardar un rol derivado en el navegador.
export async function resolveAdultPanelAccess(adultId: string): Promise<AdultPanelAccess> {
  const families = await familiesDirectory.listFamilies();
  if (!families.length) return 'chat-only';

  const childrenByFamily = await Promise.all(families.map((family) => familiesDirectory.listChildren(family.id)));
  // Una familia nueva sin hijos necesita mostrar la gestión para poder crearlos.
  if (childrenByFamily.some((children) => children.length === 0)) return 'guardian';

  const checks = await Promise.all(families.flatMap((family, index) =>
    childrenByFamily[index].map(async (child) => {
      const guardians = await familiesDirectory.listGuardians(family.id, child.id);
      return guardians.some((entry) => entry.guardian.id === adultId && entry.status === 'ACTIVE');
    }),
  ));
  return checks.some(Boolean) ? 'guardian' : 'chat-only';
}

export function useAdultPanelAccess(adultId: string | undefined) {
  const { pathname } = useLocation();
  const [result, setResult] = useState<{ key: string; access: AdultPanelAccess | null; error: string | null } | null>(null);
  const [revision, setRevision] = useState(0);
  const key = `${adultId ?? ''}:${pathname}:${revision}`;

  useEffect(() => {
    if (!adultId) return;
    let cancelled = false;
    const currentKey = `${adultId}:${pathname}:${revision}`;

    resolveAdultPanelAccess(adultId)
      .then((access) => { if (!cancelled) setResult({ key: currentKey, access, error: null }); })
      .catch((cause) => { if (!cancelled) setResult({ key: currentKey, access: null, error: describeError(cause) }); });

    return () => { cancelled = true; };
  }, [adultId, pathname, revision]);

  useEffect(() => {
    const onVisible = () => { if (!document.hidden) setRevision((current) => current + 1); };
    document.addEventListener('visibilitychange', onVisible);
    return () => document.removeEventListener('visibilitychange', onVisible);
  }, []);

  return {
    access: result?.key === key ? result.access : null,
    error: result?.key === key ? result.error : null,
    retry: () => setRevision((current) => current + 1),
  };
}
