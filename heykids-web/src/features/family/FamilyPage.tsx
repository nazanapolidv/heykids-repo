import { useEffect, useState } from 'react';
import { PageHeader } from '../../shared/components/PageHeader';
import { useAuth } from '../auth/context/AuthContext';
import { describeError } from '../../shared/api/describeError';
import { ErrorNotice } from '../../shared/components/ErrorNotice';
import { LoadingState } from '../../shared/components/LoadingState';
import { familyService } from './api/familyService';
import { AddChildForm } from './components/AddChildForm';
import { ChildCard } from './components/ChildCard';
import { ChildGuardians } from './components/ChildGuardians';
import { FamilyManagement } from './components/FamilyManagement';
import { ReceivedInvitations } from './components/ReceivedInvitations';
import { familiesDirectory } from '../../shared/families/familiesDirectory';
import type { Child, Family } from '../../shared/families/types';
import styles from './FamilyPage.module.scss';

// Alta de hijos y gestión de tutores sobre el contrato real de
// heykids-backend/modules/families (M2, mergeado a main). No existe un
// endpoint "family actual del tutor": la primera vez que un tutor entra sin
// ninguna Family, se le crea una automáticamente y sin nombre visible
// (decisión del usuario, 2026-09-06) — el tutor nunca ve ni elige un nombre
// de Family. Un tutor puede terminar perteneciendo a más de una (la propia +
// las que acepte por invitación) — en ese caso se ofrece un selector con
// etiquetas genéricas ("Familia 1", "Familia 2"), sin exponer el nombre real
// (decisión del usuario, 2026-09-07).

export function FamilyPage() {
  const { session } = useAuth();
  const [families, setFamilies] = useState<Family[]>([]);
  const [selectedFamilyId, setSelectedFamilyId] = useState<string | null>(null);
  const [children, setChildren] = useState<Child[]>([]);
  // Familia de la que ya se leyeron los hijos. Entre elegir una Family y que
  // empiece su carga hay un render con children vacío que NO es "sin hijos":
  // sin esto, se mostraría "Archivar familia vacía" por un instante.
  const [childrenLoadedFor, setChildrenLoadedFor] = useState<string | null>(null);
  const [isLoading, setIsLoading] = useState(true);
  const [isLoadingChildren, setIsLoadingChildren] = useState(false);
  const [loadError, setLoadError] = useState<string | null>(null);
  // Sube cuando la lista de Families cambia desde acá (archivar, salir): vuelve
  // a leerla y, si el tutor se quedó sin ninguna, se le crea una nueva como
  // la primera vez.
  const [reloadCount, setReloadCount] = useState(0);

  useEffect(() => {
    if (!session) return;

    let cancelled = false;

    async function bootstrap() {
      try {
        let familyList = await familiesDirectory.listFamilies();
        if (familyList.length === 0) {
          familyList = [await familyService.createFamily({ name: `Familia de ${session!.alias}` })];
        }
        if (cancelled) return;
        setFamilies(familyList);
        setSelectedFamilyId(familyList[0].id);
      } catch (error) {
        if (cancelled) return;
        setLoadError(describeError(error));
      } finally {
        if (!cancelled) setIsLoading(false);
      }
    }

    bootstrap();
    return () => {
      cancelled = true;
    };
  }, [session, reloadCount]);

  useEffect(() => {
    if (!selectedFamilyId) return;

    let cancelled = false;

    async function loadChildren() {
      setIsLoadingChildren(true);
      try {
        const familyChildren = await familiesDirectory.listChildren(selectedFamilyId!);
        if (!cancelled) {
          setChildren(familyChildren);
          setChildrenLoadedFor(selectedFamilyId!);
        }
      } catch (error) {
        if (!cancelled) setLoadError(describeError(error));
      } finally {
        if (!cancelled) setIsLoadingChildren(false);
      }
    }

    loadChildren();
    return () => {
      cancelled = true;
    };
  }, [selectedFamilyId]);

  function handleFamiliesChanged() {
    setIsLoading(true);
    setSelectedFamilyId(null);
    setChildren([]);
    setChildrenLoadedFor(null);
    setReloadCount((count) => count + 1);
  }

  function handleChildCreated(child: Child) {
    setChildren((prev) => [...prev, child]);
  }

  const childrenReady = childrenLoadedFor === selectedFamilyId && !isLoadingChildren;

  return (
    <div>
      <PageHeader title="Familia" subtitle="Gestioná a tus hijos dentro de HeyKids!." />

      <ReceivedInvitations />

      {isLoading && <LoadingState />}
      {loadError && <ErrorNotice message={loadError} />}

      {!isLoading && !loadError && (
        <>
          {families.length > 1 && (
            <label className={styles.familySelector}>
              <span>Viendo:</span>
              <select value={selectedFamilyId ?? ''} onChange={(e) => setSelectedFamilyId(e.target.value)}>
                {families.map((family, index) => (
                  <option key={family.id} value={family.id}>
                    Familia {index + 1}
                  </option>
                ))}
              </select>
            </label>
          )}

          {isLoadingChildren && <LoadingState label="Cargando hijos…" />}

          {childrenReady && (
            <div className={styles.list}>
              {children.length === 0 && <p className={styles.empty}>Todavía no agregaste ningún hijo.</p>}
              {children.map((child) => (
                <ChildCard key={child.id} alias={child.alias} birthDate={child.birth_date}>
                  <ChildGuardians familyId={selectedFamilyId!} childId={child.id} />
                </ChildCard>
              ))}
            </div>
          )}

          {selectedFamilyId && <AddChildForm familyId={selectedFamilyId} onChildCreated={handleChildCreated} />}

          {selectedFamilyId && childrenReady && (
            <FamilyManagement
              key={selectedFamilyId}
              familyId={selectedFamilyId}
              canArchive={children.length === 0 && families.length > 1}
              onChanged={handleFamiliesChanged}
            />
          )}
        </>
      )}
    </div>
  );
}
