export type SupervisionLevel = 'FULL' | 'MODERATE' | 'EXCEPTIONS';

// Configuración de supervisión activa por hijo. El tutor gestiona esto
// desde el Centro de Control Parental — es una de las 4 responsabilidades
// centrales de la Web (junto a alertas, familia y dispositivos).
export interface SupervisionSetting {
  childId: string;
  level: SupervisionLevel;
  // Excepciones puntuales aplicables solo cuando level === 'EXCEPTIONS'
  exceptions?: SupervisionException[];
  updatedAt: string;
  updatedBy: string; // userId del tutor que hizo el último cambio
}

export interface SupervisionException {
  id: string;
  type: 'ALLOW_CONTACT' | 'ALLOW_TIME_EXTENSION' | 'ALLOW_FEATURE';
  targetId?: string; // ej: contactId cuando type === 'ALLOW_CONTACT'
  expiresAt?: string;
}
