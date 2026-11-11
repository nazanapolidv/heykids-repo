// Tipo de conversación en lenguaje de tutor. El backend serializa CHILD_CHILD
// y CHILD_ADULT (adenda M8.4: no inferir de CHILD_ADULT si el adulto es tutor
// o adulto autorizado). Un tipo desconocido cae a un texto neutro.
const LABELS: Record<string, string> = {
  CHILD_CHILD: 'Con otro chico o chica',
  CHILD_ADULT: 'Con un adulto',
};

export function conversationTypeLabel(type: string): string {
  return LABELS[type] ?? 'Conversación';
}
