import { useCallback, useEffect, useState, type FormEvent } from 'react';
import { Link } from 'react-router-dom';
import { describeError } from '../../shared/api/describeError';
import { ErrorNotice } from '../../shared/components/ErrorNotice';
import { LoadingState } from '../../shared/components/LoadingState';
import { PageHeader } from '../../shared/components/PageHeader';
import { childContactsService, type ContactRequest } from './api/childContactsService';
import styles from './ChildContactsPage.module.scss';

const MAX_PAGES = 5;

async function listRequests(list: (page: number) => Promise<{ results: ContactRequest[]; next: string | null }>) {
  const requests: ContactRequest[] = [];
  for (let page = 1; page <= MAX_PAGES; page++) {
    const response = await list(page);
    requests.push(...response.results);
    if (!response.next) break;
  }
  return requests;
}

function statusLabel(status: ContactRequest['status']) {
  switch (status) {
    case 'PENDING': return 'Pendiente de aprobación de los tutores';
    case 'APPROVED': return 'Aprobada';
    case 'REJECTED': return 'Rechazada';
    case 'CANCELLED': return 'Cancelada';
  }
}

export function ChildContactsPage() {
  const [alias, setAlias] = useState('');
  const [found, setFound] = useState<string | null>(null);
  const [requests, setRequests] = useState<ContactRequest[]>([]);
  const [busy, setBusy] = useState(false);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);
  const [notice, setNotice] = useState<string | null>(null);

  const load = useCallback(async () => {
    setLoading(true);
    setError(null);
    try {
      const [sent, received] = await Promise.all([
        listRequests(childContactsService.sent),
        listRequests(childContactsService.received),
      ]);
      setRequests([...sent, ...received]);
    } catch (cause) {
      setError(describeError(cause));
    } finally {
      setLoading(false);
    }
  }, []);

  useEffect(() => { void load(); }, [load]);

  async function search(event: FormEvent) {
    event.preventDefault();
    const cleanAlias = alias.trim().replace(/^@+/, '').toLowerCase();
    if (!cleanAlias || busy) return;
    setFound(null);
    setNotice(null);
    setError(null);
    setBusy(true);
    try {
      const profile = await childContactsService.discover(cleanAlias);
      setFound(profile.alias);
    } catch (cause) {
      setError(describeError(cause));
    } finally {
      setBusy(false);
    }
  }

  async function sendRequest() {
    if (!found || busy) return;
    setBusy(true);
    setError(null);
    try {
      await childContactsService.requestByAlias(found);
      setNotice(`Solicitud enviada a @${found}. Sus tutores deben aprobarla antes de poder chatear.`);
      setFound(null);
      await load();
    } catch (cause) {
      setError(describeError(cause));
    } finally {
      setBusy(false);
    }
  }

  return (
    <div className={styles.page}>
      <PageHeader title="Contactos" subtitle="Buscá a otro chico o chica por su alias." />
      <p className={styles.explanation}>
        Podés enviar una solicitud desde acá. Los tutores deben aprobarla antes de que puedan chatear.
      </p>
      <form className={styles.search} onSubmit={search}>
        <label htmlFor="contact-alias">Alias del contacto</label>
        <div className={styles.row}>
          <input id="contact-alias" value={alias} onChange={(event) => {
            setAlias(event.target.value);
            setFound(null);
          }} placeholder="Ej.: trunks" maxLength={30} autoCapitalize="none" spellCheck={false} required />
          <button type="submit" disabled={busy || !alias.trim()}>Buscar</button>
        </div>
      </form>
      {found && (
        <div className={styles.result}>
          <span>Encontramos a @{found}</span>
          <button type="button" onClick={sendRequest} disabled={busy}>Enviar solicitud</button>
        </div>
      )}
      {notice && <p className={styles.notice} role="status">{notice}</p>}
      {error && <ErrorNotice message={error} onRetry={load} />}
      <h2>Mis solicitudes</h2>
      {loading ? <LoadingState /> : requests.length ? (
        <ul className={styles.requests}>
          {requests.map((request) => (
            <li key={request.id}>
              <strong>@{request.other_alias}</strong>{' '}
              <span>({request.direction === 'SENT' ? 'enviada' : 'recibida'})</span>
              <span>{statusLabel(request.status)}</span>
            </li>
          ))}
        </ul>
      ) : <p className={styles.explanation}>Todavía no hay solicitudes para mostrar.</p>}
      <Link to="/chico">Volver a chats</Link>
    </div>
  );
}
