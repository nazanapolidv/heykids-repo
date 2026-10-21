// Contrato real de M7 (docs/m7-alerts-notifications.md §4), en snake_case como
// lo devuelve el backend. El resumen es deliberadamente mínimo: NO trae texto
// del mensaje, evidencia, motivo ni nivel de riesgo, y tampoco el alias del
// hijo (se resuelve con subject_child_id contra la lista de hijos). La
// pantalla no debe mostrar nada que no esté acá.

export interface AlertSummary {
  alert_id: string;
  subject_child_id: string;
  // Cuándo ocurrió el evento que originó la alerta.
  event_at: string;
  // Desde cuándo este tutor tiene acceso a la alerta.
  granted_at: string;
  // Primera lectura registrada por este tutor; null mientras no la leyó.
  read_at: string | null;
}

// Paginación por offset (no por cursor ni por número de página): next_offset
// es null cuando no hay más resultados autorizados.
export interface AlertPage {
  results: AlertSummary[];
  next_offset: number | null;
}
