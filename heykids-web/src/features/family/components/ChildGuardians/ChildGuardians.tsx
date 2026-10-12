import { useCallback, useEffect, useState, type FormEvent } from 'react';
import { X } from 'lucide-react';
import { useAuth } from '../../../auth/context/AuthContext';
import { ApiError } from '../../../../shared/api/apiClient';
import { describeError } from '../../../../shared/api/describeError';
import { ErrorNotice } from '../../../../shared/components/ErrorNotice';
import { LoadingState } from '../../../../shared/components/LoadingState';
import { familyService } from '../../api/familyService';
import { familiesDirectory } from '../../../../shared/families/familiesDirectory';
import type { GuardianRelationship } from '../../../../shared/families/types';
import type { GuardianInvitation } from '../../types';
import styles from './ChildGuardians.module.scss';

interface ChildGuardiansProps {
  familyId: string;
  childId: string;
}

// Gestión de tutores de un hijo contra el contrato real de families (M2):
// listar tutores activos, invitar un tutor secundario por email, cancelar
// invitaciones pendientes y revocar un SECONDARY. Solo el PRIMARY actual del
// hijo puede invitar/cancelar/revocar — el backend devuelve 403 si no lo es,
// así que esas acciones se ocultan directamente en vez de mostrarlas rotas.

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
        setEmailError((error.body as Record<string, string[]>).invitee_email[0]);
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

  if (isLoading) return <LoadingState label="Cargando tutores…" />;
  if (loadError) return <ErrorNotice message={loadError} onRetry={load} />;

  const activeGuardians = guardians.filter((g) => g.status === 'ACTIVE');
  const pendingInvitations = invitations.filter((inv) => inv.status === 'PENDING');

  return (
    <div className={styles.wrapper}>
      <div className={styles.list}>
        {activeGuardians.map((guardian) => (
          <div key={guardian.id} className={styles.row}>
            <span className={styles.alias}>@{guardian.guardian.alias}</span>
            <span className={styles.role}>{guardian.role === 'PRIMARY' ? 'Principal' : 'Secundario'}</span>
            {isPrimary && guardian.role === 'SECONDARY' && (
              <button
                type="button"
                className={styles.iconButton}
                onClick={() => handleRevoke(guardian.id)}
                aria-label="Revocar tutor secundario"
              >
                <X size={14} />
              </button>
            )}
          </div>
        ))}
      </div>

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
