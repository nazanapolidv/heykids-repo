import { apiClient } from '../../../shared/api/apiClient';
import type {
  AdultInvitation,
  AdultRelationship,
  AdultRequest,
  GuardianDecision,
  InterventionAction,
  InvitationAnswer,
  OperationResult,
  PaginatedResponse,
  SuspensionResult,
} from '../types';

// Contrato real bajo /v1/contacts/adult/ (M4.5). Toda la superficie está detrás
// de M45_ADULT_ADMIN_API_ENABLED (apagada por defecto): con el flag apagado
// responde 404 hasta sin sesión, igual que "no tenés acceso".
const ADULT_BASE = '/v1/contacts/adult';

// Los listados vienen paginados de a 50 (page-number). Más de MAX_PAGES * 50
// no es un caso realista para un hijo.
const MAX_PAGES = 5;

// A diferencia de contacts, estas lecturas NO pasan por la caché de shared/api/readCache.
// Esa caché (30 s) evita agotar el límite de lecturas entre pantallas que muestran lo
// mismo; acá varios tutores deciden sobre la MISMA solicitud, y mostrarle a un tutor una
// lista de hace 30 s (sin la aprobación que acaba de dar el otro) lo llevaría a decidir
// sobre un estado que ya cambió. Una vista cuesta 3 lecturas de las 60 por minuto.
async function fetchAllPages<T>(path: string): Promise<T[]> {
  const items: T[] = [];
  for (let page = 1; page <= MAX_PAGES; page++) {
    const response = await apiClient.get<PaginatedResponse<T>>(`${path}?page=${page}`);
    items.push(...response.results);
    if (!response.next) break;
  }
  return items;
}

// Cada operación administrativa lleva un UUID propio (idempotencia del backend).
// Se genera por intento: si un reintento llega a un servidor que ya aplicó el
// primero, el backend contesta 409 y la pantalla recarga el estado real.
function newOperationId(): string {
  return crypto.randomUUID();
}

export const adultsService = {
  // Invitaciones que recibió el adulto autenticado (solo las que esperan su respuesta).
  listInvitations: () => fetchAllPages<AdultInvitation>(`${ADULT_BASE}/invitations/`),

  listChildRequests: (childId: string) => fetchAllPages<AdultRequest>(`${ADULT_BASE}/children/${childId}/requests/`),

  listChildRelationships: (childId: string) =>
    fetchAllPages<AdultRelationship>(`${ADULT_BASE}/children/${childId}/relationships/`),

  // Iniciar el alta NO autoriza nada: faltan la aceptación del adulto y la
  // aprobación del PRIMARY y de otro SECONDARY (crear la solicitud no cuenta
  // como aprobación de quien la crea).
  requestAuthorization: (params: { familyId: string; childId: string; adultId: string }) =>
    apiClient.post<OperationResult>(`${ADULT_BASE}/requests/`, {
      operation_id: newOperationId(),
      family_id: params.familyId,
      child_id: params.childId,
      adult_id: params.adultId,
    }),

  // Un tutor aprueba o rechaza un alta. Cada tutor decide una sola vez y un
  // rechazo cierra la solicitud.
  decideAsGuardian: (requestId: string, decision: GuardianDecision) =>
    apiClient.post<OperationResult>(`${ADULT_BASE}/requests/${requestId}/guardian-decision/`, {
      operation_id: newOperationId(),
      decision,
    }),

  // El adulto invitado acepta o rechaza.
  decideInvitation: (requestId: string, answer: InvitationAnswer) =>
    apiClient.post<OperationResult>(`${ADULT_BASE}/requests/${requestId}/invitation-decision/`, {
      operation_id: newOperationId(),
      decision: answer,
    }),

  // suspend: inmediato, lo hace cualquier tutor. revoke / reactivate: crean una
  // solicitud que decide el tutor principal junto con otro secundario (y revoke
  // además suspende al instante, por precaución).
  intervene: (relationshipId: string, action: InterventionAction) =>
    apiClient.post<OperationResult | SuspensionResult>(`${ADULT_BASE}/relationships/${relationshipId}/${action}/`, {
      operation_id: newOperationId(),
    }),

  // Aprobar o rechazar una revocación o reactivación pendiente.
  decideIntervention: (requestId: string, decision: GuardianDecision) =>
    apiClient.post<OperationResult>(`${ADULT_BASE}/requests/${requestId}/intervention-decision/`, {
      operation_id: newOperationId(),
      decision,
    }),
};
