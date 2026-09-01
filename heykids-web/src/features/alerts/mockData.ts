import type { Alert } from './types';

// Códigos de motivo tal como aparecen en v1.docx §7 (Risk Engine, ejemplo de
// ponderación: insulto, amenaza, frase crítica, patrón reiterado).
export const ALERT_REASON_LABELS: Record<string, string> = {
  INSULTO: 'Insulto',
  AMENAZA: 'Amenaza',
  FRASE_CRITICA: 'Frase crítica',
  PATRON_REINCIDENTE: 'Patrón reincidente',
};

export const MOCK_ALERTS: Alert[] = [
  {
    id: 'alert-1',
    childId: 'child-2',
    severity: 'RED',
    reasonCode: 'AMENAZA',
    status: 'OPEN',
    createdAt: '2026-08-30T08:15:00Z',
  },
  {
    id: 'alert-2',
    childId: 'child-1',
    severity: 'YELLOW',
    reasonCode: 'INSULTO',
    status: 'OPEN',
    createdAt: '2026-08-29T19:40:00Z',
  },
  {
    id: 'alert-3',
    childId: 'child-1',
    severity: 'YELLOW',
    reasonCode: 'PATRON_REINCIDENTE',
    status: 'SEEN',
    createdAt: '2026-08-27T11:05:00Z',
  },
  {
    id: 'alert-4',
    childId: 'child-2',
    severity: 'YELLOW',
    reasonCode: 'FRASE_CRITICA',
    status: 'RESOLVED',
    createdAt: '2026-08-22T14:20:00Z',
  },
];
