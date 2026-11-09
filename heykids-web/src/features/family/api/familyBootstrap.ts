import { familiesDirectory } from '../../../shared/families/familiesDirectory';
import type { Family } from '../../../shared/families/types';
import { familyService } from './familyService';

// "Listar las Families del tutor y, si no tiene ninguna, crearle una" es leer y
// después escribir: dos llamadas simultáneas ven la lista vacía y crean una
// Family cada una. Pasa de verdad — StrictMode ejecuta dos veces el efecto de
// FamilyPage en desarrollo y cada tutor nuevo quedaba con dos Families.
//
// Por eso las llamadas del mismo tutor que se pisan comparten una sola
// operación en curso, igual que la renovación de sesión (sessionRefresh). No
// cubre dos pestañas a la vez: eso solo lo puede garantizar el backend.

interface Tutor {
  id: string;
  alias: string;
}

let inFlight: { tutorId: string; promise: Promise<Family[]> } | null = null;

async function listOrCreate(tutor: Tutor): Promise<Family[]> {
  const families = await familiesDirectory.listFamilies();
  if (families.length > 0) return families;
  return [await familyService.createFamily({ name: `Familia de ${tutor.alias}` })];
}

export function loadOrCreateFamilies(tutor: Tutor): Promise<Family[]> {
  if (inFlight?.tutorId === tutor.id) return inFlight.promise;

  const promise = listOrCreate(tutor).finally(() => {
    if (inFlight?.promise === promise) inFlight = null;
  });
  inFlight = { tutorId: tutor.id, promise };
  return promise;
}
