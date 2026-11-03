import { Link, useParams } from 'react-router-dom';
import { PageHeader } from '../../shared/components/PageHeader';
import { ErrorNotice } from '../../shared/components/ErrorNotice';
import { LoadingState } from '../../shared/components/LoadingState';
import { describeError } from '../../shared/api/describeError';
import { useChildDirectory } from '../../shared/families/useChildDirectory';
import { useAuth } from '../auth/context/AuthContext';
import { AuthorizedAdultsNotice } from './components/AuthorizedAdultsNotice';
import { ChildAdults } from './components/ChildAdults';
import { InvitationsSection } from './components/InvitationsSection';
import { MyCodeCard } from './components/MyCodeCard';
import { NOT_AVAILABLE_MESSAGE, isNotAvailable } from './errors';
import { useAdultInvitations } from './hooks/useAdultInvitations';
import styles from './AuthorizedAdultsPage.module.scss';

// Adultos autorizados (RF-04): personas de confianza que pueden chatear con UN
// hijo sin ser sus tutores, contra /v1/contacts/adult/. Toda esa API está detrás
// de M45_ADULT_ADMIN_API_ENABLED (apagada por defecto en staging).
//
// El hijo elegido va en la URL (/dashboard/adults/:childId); sin id se muestra el
// primero.

export function AuthorizedAdultsPage() {
  const { childId } = useParams<{ childId: string }>();
  const { session } = useAuth();
  const { children, familyIdByChild, isLoading: isLoadingChildren, error: childrenError } = useChildDirectory();
  const invitations = useAdultInvitations();

  const selected = childId ? children.find((child) => child.id === childId) : children[0];

  // Las invitaciones no dependen de ningún hijo, así que sirven de sonda: si la
  // función está apagada responden 404 y no hace falta pedir nada más.
  const isUnavailable = isNotAvailable(invitations.error);
  const invitationsError = invitations.error && !isUnavailable ? describeError(invitations.error) : null;

  return (
    <div>
      <PageHeader
        title="Adultos autorizados"
        subtitle="Personas de confianza que pueden chatear con un hijo, además de sus tutores."
      />

      <AuthorizedAdultsNotice />

      {(invitations.isLoading || isLoadingChildren) && <LoadingState label="Cargando…" />}

      {!invitations.isLoading && isUnavailable && (
        <p className={styles.unavailable} role="status">
          {NOT_AVAILABLE_MESSAGE}
        </p>
      )}

      {!invitations.isLoading && !isUnavailable && (
        <>
          {session && <MyCodeCard alias={session.alias} code={session.id} />}

          {invitationsError && <ErrorNotice message={invitationsError} onRetry={() => invitations.reload()} />}
          <InvitationsSection invitations={invitations.invitations} onAnswered={() => invitations.reload(true)} />

          {childrenError && <ErrorNotice message={childrenError} />}

          {!isLoadingChildren && !childrenError && children.length === 0 && (
            <p className={styles.status}>
              No tenés hijos a tu cargo todavía. Si sos tutor, podés crear la cuenta de un hijo desde{' '}
              <Link to="/dashboard/family">Familia</Link>.
            </p>
          )}

          {!isLoadingChildren && !childrenError && children.length > 0 && (
            <>
              {children.length > 1 && (
                <nav className={styles.children} aria-label="Hijos">
                  {children.map((child) => (
                    <Link
                      key={child.id}
                      to={`/dashboard/adults/${child.id}`}
                      className={`${styles.chip} ${child.id === selected?.id ? styles.chipActive : ''}`}
                      aria-current={child.id === selected?.id ? 'page' : undefined}
                    >
                      @{child.alias}
                    </Link>
                  ))}
                </nav>
              )}

              {selected ? (
                // key: cada hijo con su propio estado (ver ChildAdults).
                <ChildAdults
                  key={selected.id}
                  childId={selected.id}
                  childAlias={selected.alias}
                  familyId={familyIdByChild[selected.id]}
                  ownCode={session?.id}
                />
              ) : (
                <p className={styles.status}>
                  No encontramos a ese hijo entre los tuyos. <Link to="/dashboard/adults">Ver tus hijos</Link>
                </p>
              )}
            </>
          )}
        </>
      )}
    </div>
  );
}
