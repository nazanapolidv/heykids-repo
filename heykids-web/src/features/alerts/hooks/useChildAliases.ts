import { useEffect, useState } from 'react';
import { familiesDirectory } from '../../../shared/families/familiesDirectory';

// Alias de los hijos del tutor, por id. Las alertas traen solo
// subject_child_id, así que el nombre sale de la lista de hijos que el tutor
// ya puede ver (families: solo tutelas activas).
//
// Si la lectura falla, las alertas se muestran igual con un texto genérico:
// el alias es un dato de apoyo, no condiciona que el tutor vea la alerta.
export function useChildAliases(): Map<string, string> {
  const [aliases, setAliases] = useState<Map<string, string>>(new Map());

  useEffect(() => {
    let cancelled = false;

    async function load() {
      try {
        const families = await familiesDirectory.listFamilies();
        const childrenByFamily = await Promise.all(families.map((family) => familiesDirectory.listChildren(family.id)));
        if (cancelled) return;
        setAliases(new Map(childrenByFamily.flat().map((child) => [child.id, child.alias])));
      } catch {
        // Sin alias: ver comentario del hook.
      }
    }

    load();
    return () => {
      cancelled = true;
    };
  }, []);

  return aliases;
}
