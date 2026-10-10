import type { ContactBlockReason } from './types';

// Etiquetas del catálogo cerrado ContactBlockReason del backend
// (modules/contacts/models.py) — el motivo nunca es texto libre.
export const BLOCK_REASON_LABELS: Record<ContactBlockReason, string> = {
  NOT_SPECIFIED: 'Sin especificar',
  UNCOMFORTABLE: 'Me hace sentir incómodo',
  INAPPROPRIATE_BEHAVIOR: 'Comportamiento inapropiado',
  DO_NOT_KNOW_PERSON: 'No conozco a esta persona',
  NO_LONGER_WANT_CONTACT: 'Ya no quiero tener contacto',
  OTHER: 'Otro',
};
