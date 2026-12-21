import { useCallback, useEffect, useState, type FormEvent } from 'react';
import { Info, X } from 'lucide-react';
import { useAuth } from '../../../auth/context/AuthContext';
import { ApiError } from '../../../../shared/api/apiClient';
import { describeError } from '../../../../shared/api/describeError';
import { ErrorNotice } from '../../../../shared/components/ErrorNotice';
import { LoadingState } from '../../../../shared/components/LoadingState';
import { familyService } from '../../api/familyService';
import { ConfirmPanel } from '../ConfirmPanel';
import { familiesDirectory } from '../../../../shared/families/familiesDirectory';
import type { GuardianRelationship } from '../../../../shared/families/types';
import type { GuardianInvitation } from '../../types';
import styles from './ChildGuardians.module.scss';

// El backend responde este mismo texto para todos los casos en que el email no
// sirve (no hay cuenta, no es de adulto, es la propia, ya es tutor del hijo) y
// a propósito no dice cuál, para que nadie pueda averiguar qué emails tienen
// cuenta. La Web lo reemplaza por uno que explica qué revisar, sin revelar más.
const INELIGIBLE_INVITEE_MESSAGE = 'No se pudo crear la invitación con los datos proporcionados.';
const INELIGIBLE_INVITEE_HELP =
  'No pudimos invitar a ese email. Revisá que esté bien escrito y que esa persona ya se haya registrado como ' +
  'tutor en HeyKids!: la invitación no se manda por mail, le aparece en Familia cuando inicia sesión. Tampoco ' +
  'se puede invitar a alguien que ya es tutor de este hijo ni a tu propio email.';

interface ChildGuardiansProps {
  familyId: string;
  childId: string;
}

// Gestión de tutores de un hijo contra el contrato real de families (M2):
// listar tutores activos, invitar un tutor secundario por email, cancelar
// invitaciones pendientes, revocar un SECONDARY y transferirle la tutela
// principal. Solo el PRIMARY actual del hijo puede invitar/cancelar/revocar/
// transferir — el backend devuelve 403 si no lo es, así que esas acciones se
// ocultan directamente en vez de mostrarlas rotas.

export function ChildGuardians({ familyId, childId }: ChildGuardiansProps) {
  const { session } = useAuth();
  const [guardians, setGuardians] = useState<GuardianRelationship[]>([]);
  const [invitations, setInvitations] = useState<GuardianInvitation[]>([]);
  const [isLoading, setIsLoading] = useState(true);
  const [loadError, setLoadError] = useState<string | null>(null);
  const [email, setEmail] = useState('');
  const [emailError, setEmailError] = useState<string | undefined>();
  const [formError, setFormError] = useState<string | null>(null);
  const [isInviting, setIsInviting] = useState(false);
  const [transferTarget, setTransferTarget] = useState<GuardianRelationship | null>(null);
  const [transferError, setTransferError] = useState<string | null>(null);
  const [isTransferring, setIsTransferring] = useState(false);

  const isPrimary = guardians.some(
    (g) => g.guardian.id === session?.id && g.role === 'PRIMARY' && g.status === 'ACTIVE',
  );

  const load = useCallback(async () => {
    setIsLoading(true);
    setLoadError(null);
    try {
      const guardianList = await familiesDirectory.listGuardians(familyId, childId);
      setGuardians(guardianList);

      const primary = guardianList.some(
        (g) => g.guardian.id === session?.id && g.role === 'PRIMARY' && g.status === 'ACTIVE',
      );
      setInvitations(primary ? await familyService.listChildInvitations(familyId, childId) : []);
    } catch (error) {
      setLoadError(describeError(error));
    } finally {
      setIsLoading(false);
    }
  }, [familyId, childId, session?.id]);

  useEffect(() => {
    load();
  }, [load]);

  async function handleInvite(event: FormEvent) {
    event.preventDefault();
    setEmailError(undefined);
    setFormError(null);
    setIsInviting(true);
    try {
      const invitation = await familyService.inviteGuardian(familyId, childId, { invitee_email: email.trim() });
      setInvitations((prev) => [...prev, invitation]);
      setEmail('');
    } catch (error) {
      if (error instanceof ApiError && error.body && typeof error.body === 'object' && 'invitee_email' in error.body) {
        const message = (error.body as Record<string, string[]>).invitee_email[0];
        setEmailError(message === INELIGIBLE_INVITEE_MESSAGE ? INELIGIBLE_INVITEE_HELP : message);
      } else if (error instanceof ApiError) {
        setFormError(error.message);
      } else {
        setFormError('No pudimos conectar con el servidor.');
      }
    } finally {
      setIsInviting(false);
    }
  }

  async function handleCancel(invitationId: string) {
    setFormError(null);
    try {
      const cancelled = await familyService.cancelInvitation(invitationId);
      setInvitations((prev) => prev.filter((inv) => inv.id !== cancelled.id));
    } catch (error) {
      setFormError(
        error instanceof ApiError ? error.message : 'No pudimos cancelar la invitación. Probá de nuevo.',
      );
    }
  }

  async function handleRevoke(relationshipId: string) {
    setFormError(null);
    try {
      const revoked = await familyService.revokeGuardian(familyId, childId, relationshipId);
      setGuardians((prev) => prev.map((g) => (g.id === revoked.id ? revoked : g)));
    } catch (error) {
      setFormError(error instanceof ApiError ? error.message : 'No pudimos revocar al tutor. Probá de nuevo.');
    }
  }

  // Los dos cambian de rol: quien transfiere queda como SECONDARY, así que se
  // vuelve a leer todo (las acciones de PRIMARY desaparecen de esta pantalla).
  async function handleTransfer() {
    if (!transferTarget) return;
    setTransferError(null);
    setIsTransferring(true);
    try {
      await familyService.transferPrimary(familyId, childId, transferTarget.id);
      setTransferTarget(null);
      await load();
    } catch (error) {
      setTransferError(describeError(error));
    } finally {
      setIsTransferring(false);
    }
  }

  function openTransfer(guardian: GuardianRelationship) {
    setTransferError(null);
    setTransferTarget(guardian);
  }

  if (isLoading) return <LoadingState label="Cargando tutores…" />;
  if (loadError) return <ErrorNotice message={loadError} onRetry={load} />;

  const activeGuardians = guardians.filter((g) => g.status === 'ACTIVE');
  const pendingInvitations = invitations.filter((inv) => inv.status === 'PENDING');

  // Doble tutela (R-01, docs/m4.5 §3.2): crear la cuenta del hijo no la
  // habilita. Hasta que un SECONDARY acepte, el backend rechaza el chat con
  // otros chicos; el chat con su tutor sigue funcionando (§5.3). El backend no
  // expone ese estado, así que se deduce de los tutores activos.
  const needsSecondGuardian = !activeGuardians.some((g) => g.role === 'SECONDARY');

  let nextStep = 'El tutor principal puede invitarlo desde esta pantalla.';
  if (isPrimary) {
    nextStep =
      pendingInvitations.length > 0
        ? 'Ya hay una invitación pendiente: falta que la acepten.'
        : 'Invitalo acá abajo con su email.';
  }

  return (
    <div className={styles.wrapper}>
      {needsSecondGuardian && (
        <div className={styles.notice} role="note">
          <Info size={16} className={styles.noticeIcon} />
          <p>
            Esta cuenta todavía no está habilitada para chatear con otros chicos: necesita un segundo tutor. Mientras
            tanto, solo puede chatear con su tutor. {nextStep}
          </p>
        </div>
      )}

      <div className={styles.list}>
        {activeGuardians.map((guardian) => (
          <div key={guardian.id} className={styles.row}>
            <span className={styles.alias}>@{guardian.guardian.alias}</span>
            <span className={styles.role}>{guardian.role === 'PRIMARY' ? 'Principal' : 'Secundario'}</span>
            {isPrimary && guardian.role === 'SECONDARY' && (
              <span className={styles.actions}>
                <button
                  type="button"
                  className={styles.textButton}
                  onClick={() => openTransfer(guardian)}
                  aria-label={`Hacer principal a @${guardian.guardian.alias}`}
                >
                  Hacer principal
                </button>
                <button
                  type="button"
                  className={styles.iconButton}
                  onClick={() => handleRevoke(guardian.id)}
                  aria-label="Revocar tutor secundario"
                >
                  <X size={14} />
                </button>
              </span>
            )}
          </div>
        ))}
      </div>

      {isPrimary && transferTarget && (
        <ConfirmPanel
          message={`Vas a pasar a ser tutor secundario de este hijo y @${transferTarget.guardian.alias} será el tutor principal. Solo el principal puede invitar o quitar tutores, aprobar contactos y resolver bloqueos. Para recuperar el rol, @${transferTarget.guardian.alias} tendría que transferírtelo.`}
          confirmLabel="Transferir tutela principal"
          onConfirm={handleTransfer}
          onCancel={() => setTransferTarget(null)}
          isBusy={isTransferring}
          error={transferError}
        />
      )}

      {isPrimary && (
        <>
          {pendingInvitations.map((invitation) => (
            <div key={invitation.id} className={styles.row}>
              <span className={styles.pending}>Invitación pendiente: @{invitation.invitee.alias}</span>
              <button
                type="button"
                className={styles.iconButton}
                onClick={() => handleCancel(invitation.id)}
                aria-label="Cancelar invitación"
              >
                <X size={14} />
              </button>
            </div>
          ))}

          <form className={styles.inviteForm} onSubmit={handleInvite}>
            <input
              type="email"
              placeholder="email del tutor a invitar"
              aria-label="Email del tutor a invitar"
              value={email}
              onChange={(e) => setEmail(e.target.value)}
              className={styles.input}
              required
            />
            <button type="submit" className={styles.inviteButton} disabled={isInviting}>
              {isInviting ? 'Invitando…' : 'Invitar'}
            </button>
          </form>
          {emailError && <p className={styles.errorText}>{emailError}</p>}
          {formError && <p className={styles.errorText}>{formError}</p>}
        </>
      )}
    </div>
  );
}
