// Tipo de conversación en lenguaje de tutor. El backend hoy manda CHILD_CHILD y
// CHILD_ADULT; el contrato de Nico lista además CHILD_GUARDIAN y
// CHILD_AUTHORIZED_ADULT, que se contemplan por si aparecen. Un tipo
// desconocido no rompe la pantalla: cae a un texto neutro.
const LABELS: Record<string, string> = {
  CHILD_CHILD: 'Con otro chico o chica',
  CHILD_ADULT: 'Con un adulto',
  CHILD_GUARDIAN: 'Con un tutor',
  CHILD_AUTHORIZED_ADULT: 'Con un adulto autorizado',
};

export function conversationTypeLabel(type: string): string {
  return LABELS[type] ?? 'Conversación';
}
