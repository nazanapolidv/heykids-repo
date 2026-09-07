// Contrato real del módulo families (heykids-backend/modules/families/,
// M2 — mergeado a main). Fuente: lectura directa de models.py/serializers.py,
// no de docs/m2-families.md (ese doc es anterior a la implementación y
// puede diferir en detalles menores).

export type FamilyStatus = 'ACTIVE' | 'ARCHIVED';

export interface Family {
  id: string;
  name: string;
  status: FamilyStatus;
  created_at: string;
  updated_at: string;
  archived_at: string | null;
}

export interface Child {
  id: string;
  alias: string;
  user_type: 'CHILD';
  birth_date: string;
}

export interface CreateFamilyPayload {
  name: string;
}

export interface CreateChildPayload {
  alias: string;
  birth_date: string;
  pin: string;
}
