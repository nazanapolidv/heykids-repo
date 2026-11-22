// Contrato real de M7 (docs/m7-alerts-notifications.md §4, más M8.8 en
// docs/m8-contrato-integracion-nazareno.md). El resumen es deliberadamente
// mínimo: NO trae texto del mensaje, evidencia, motivo, categoría ni nivel de
// riesgo, y tampoco el alias del hijo (se resuelve con `subjectChildId`
// contra la lista de hijos). La pantalla no muestra nada que no esté acá.

export interface AlertSummary {
  alertId: string;
  subjectChildId: string;
  // Conversación donde ocurrió el evento (M8.8). Conocerla NO da acceso: para
  // abrirla se pasa por la supervisión de M8, que vuelve a pedir permiso.
  conversationId: string;
  // Cuándo ocurrió el evento que originó la alerta.
  eventAt: string;
  // Desde cuándo este tutor tiene acceso a la alerta.
  grantedAt: string;
  // Primera lectura registrada por este tutor; null mientras no la leyó.
  readAt: string | null;
}

// Paginación por offset: `nextOffset` es null cuando no hay más.
export interface AlertPage {
  results: AlertSummary[];
  nextOffset: number | null;
}
