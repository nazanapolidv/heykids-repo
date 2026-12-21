// Recuerda, por chico y por navegador, si ya vio el aviso de supervisión
// (R-03). La primera vez se muestra en Chats; después queda fijo en Perfil.
// Si no se puede leer lo guardado, se vuelve a mostrar: es preferible repetir
// el aviso a que el chico nunca lo vea.

const keyFor = (childId: string) => `heykids_supervision_notice_seen_${childId}`;

export function hasSeenSupervisionNotice(childId: string): boolean {
  try {
    return localStorage.getItem(keyFor(childId)) === '1';
  } catch {
    return false;
  }
}

export function markSupervisionNoticeSeen(childId: string): void {
  try {
    localStorage.setItem(keyFor(childId), '1');
  } catch {
    // Sin almacenamiento el aviso vuelve a salir la próxima vez: no es un error.
  }
}
