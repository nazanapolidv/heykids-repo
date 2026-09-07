import { useEffect, useState } from 'react';
import { PageHeader } from '../../shared/components/PageHeader';
import { useAuth } from '../auth/context/AuthContext';
import { ApiError } from '../../shared/api/apiClient';
import { familyService } from './api/familyService';
import { AddChildForm } from './components/AddChildForm';
import { ChildCard } from './components/ChildCard';
import { ChildGuardians } from './components/ChildGuardians';
import { ReceivedInvitations } from './components/ReceivedInvitations';
import type { Child } from './types';
import styles from './FamilyPage.module.scss';

// Alta de hijos sobre el contrato real de heykids-backend/modules/families
// (M2, mergeado a main). No existe un endpoint "family actual del tutor": la
// primera vez que un tutor entra sin ninguna Family, se le crea una
// automáticamente y sin nombre visible (decisión del usuario, 2026-09-06) —
// el tutor nunca ve ni elige un nombre de Family.

export function FamilyPage() {
  const { session } = useAuth();
  const [familyId, setFamilyId] = useState<string | null>(null);
  const [children, setChildren] = useState<Child[]>([]);
  const [isLoading, setIsLoading] = useState(true);
  const [loadError, setLoadError] = useState<string | null>(null);

  useEffect(() => {
    if (!session) return;

    let cancelled = false;

    async function bootstrap() {
      try {
        const families = await familyService.listFamilies();
        const family = families[0] ?? (await familyService.createFamily({ name: `Familia de ${session!.alias}` }));
        if (cancelled) return;
        setFamilyId(family.id);

        const familyChildren = await familyService.listChildren(family.id);
        if (cancelled) return;
        setChildren(familyChildren);
      } catch (error) {
        if (cancelled) return;
        setLoadError(error instanceof ApiError ? error.message : 'No pudimos conectar con el servidor.');
      } finally {
        if (!cancelled) setIsLoading(false);
      }
    }

    bootstrap();
    return () => {
      cancelled = true;
    };
  }, [session]);

  function handleChildCreated(child: Child) {
    setChildren((prev) => [...prev, child]);
  }

  return (
    <div>
      <PageHeader title="Familia" subtitle="Gestioná a tus hijos dentro de HeyKids!." />

      <ReceivedInvitations />

      {isLoading && <p>Cargando...</p>}
      {loadError && <p className={styles.loadError}>{loadError}</p>}

      {!isLoading && !loadError && (
        <>
          <div className={styles.list}>
            {children.length === 0 && <p className={styles.empty}>Todavía no agregaste ningún hijo.</p>}
            {children.map((child) => (
              <ChildCard key={child.id} alias={child.alias} birthDate={child.birth_date}>
                <ChildGuardians familyId={familyId!} childId={child.id} />
              </ChildCard>
            ))}
          </div>

          {familyId && <AddChildForm familyId={familyId} onChildCreated={handleChildCreated} />}
        </>
      )}
    </div>
  );
}
