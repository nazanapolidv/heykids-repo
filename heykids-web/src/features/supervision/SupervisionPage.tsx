import { Link, useParams } from 'react-router-dom';
import { PageHeader } from '../../shared/components/PageHeader';
import { ErrorNotice } from '../../shared/components/ErrorNotice';
import { LoadingState } from '../../shared/components/LoadingState';
import { useChildDirectory } from '../../shared/families/useChildDirectory';
import { ChildConversations } from './components/ChildConversations';
import { SupervisionNotice } from './components/SupervisionNotice';
import styles from './SupervisionPage.module.scss';

// Supervisión parental (R-03): el tutor lee las conversaciones de cada uno de
// sus hijos, contra /v1/messaging/supervision/. Es solo lectura. Reemplaza a
// los niveles FULL/MODERATE/EXCEPTIONS, que el backend no tiene: el MVP
// aprobado es lectura completa.
//
// El hijo elegido va en la URL (/dashboard/supervision/:childId) para que
// "Volver" desde un hilo regrese al mismo hijo; sin id se muestra el primero.

export function SupervisionPage() {
  const { childId } = useParams<{ childId: string }>();
  const { children, isLoading, error } = useChildDirectory();

  const selected = childId ? children.find((child) => child.id === childId) : children[0];

  return (
    <div>
      <PageHeader title="Supervisión" subtitle="Leé las conversaciones de tus hijos." />

      <SupervisionNotice />

      {isLoading && <LoadingState label="Cargando tus hijos…" />}
      {error && <ErrorNotice message={error} />}

      {!isLoading && !error && children.length === 0 && (
        <p className={styles.status}>
          Todavía no agregaste ningún hijo. <Link to="/dashboard/family">Crear una cuenta de hijo</Link>
        </p>
      )}

      {!isLoading && !error && children.length > 0 && (
        <>
          {children.length > 1 && (
            <nav className={styles.children} aria-label="Hijos">
              {children.map((child) => (
                <Link
                  key={child.id}
                  to={`/dashboard/supervision/${child.id}`}
                  className={`${styles.chip} ${child.id === selected?.id ? styles.chipActive : ''}`}
                  aria-current={child.id === selected?.id ? 'page' : undefined}
                >
                  @{child.alias}
                </Link>
              ))}
            </nav>
          )}

          {selected ? (
            // key: cada hijo con su propio estado (ver ChildConversations).
            <ChildConversations key={selected.id} childId={selected.id} childAlias={selected.alias} />
          ) : (
            <p className={styles.status}>
              No encontramos a ese hijo entre los tuyos. <Link to="/dashboard/supervision">Ver tus hijos</Link>
            </p>
          )}
        </>
      )}
    </div>
  );
}
