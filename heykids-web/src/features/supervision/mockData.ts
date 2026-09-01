import { MOCK_TUTOR_ID } from '../../shared/mocks/family';
import type { SupervisionLevel, SupervisionSetting } from './types';

export const MOCK_SUPERVISION_SETTINGS: SupervisionSetting[] = [
  {
    childId: 'child-1',
    level: 'FULL',
    updatedAt: '2026-08-20T10:00:00Z',
    updatedBy: MOCK_TUTOR_ID,
  },
  {
    childId: 'child-2',
    level: 'MODERATE',
    updatedAt: '2026-08-25T16:30:00Z',
    updatedBy: MOCK_TUTOR_ID,
  },
];

// Descripciones tal como están definidas en v1.docx §14 (Supervisión
// parental graduable).
export const SUPERVISION_LEVEL_INFO: Record<SupervisionLevel, { label: string; description: string }> = {
  FULL: {
    label: 'Supervisión completa',
    description: 'Podés consultar conversaciones, actividad, contactos y alertas.',
  },
  MODERATE: {
    label: 'Supervisión moderada',
    description: 'Accedés a la actividad general y a las interacciones marcadas o relevantes.',
  },
  EXCEPTIONS: {
    label: 'Supervisión por excepciones',
    description: 'Solo ves alertas e incidentes — no hace falta revisar todo constantemente.',
  },
};
