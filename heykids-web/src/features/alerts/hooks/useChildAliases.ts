import { useMemo } from 'react';
import { useChildDirectory } from '../../../shared/families/useChildDirectory';

// Alias de los hijos del tutor, por id. Las alertas traen solo
// subject_child_id, así que el nombre sale de la lista de hijos que el tutor
// ya puede ver (families: solo tutelas activas).
//
// Si la lectura falla, las alertas se muestran igual con un texto genérico:
// el alias es un dato de apoyo, no condiciona que el tutor vea la alerta.
export function useChildAliases(): Map<string, string> {
  const { children } = useChildDirectory();
  return useMemo(() => new Map(children.map((child) => [child.id, child.alias])), [children]);
}
