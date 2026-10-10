import { useState, type FormEvent } from 'react';
import { useNavigate } from 'react-router-dom';
import { PageHeader } from '../../shared/components/PageHeader';
import styles from './ChatPage.module.scss';

// Punto de entrada del chat tutor↔hijo. El backend todavía no expone un
// listado de conversaciones del lado adulto (ni un resolve: crear la
// conversación es exclusivo del hijo), así que no hay nada real para listar.
// Cuando Nico agregue ese listado, se renderiza acá.
//
// Mientras tanto, solo en desarrollo, se puede abrir una conversación
// existente pegando su ID — sirve para probar el chat sin listado.

const UUID_PATTERN = /^[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}$/i;

export function ChatPage() {
  const navigate = useNavigate();
  const [conversationId, setConversationId] = useState('');
  const [error, setError] = useState<string | null>(null);

  function handleOpen(event: FormEvent) {
    event.preventDefault();
    const id = conversationId.trim();
    if (!UUID_PATTERN.test(id)) {
      setError('El ID de conversación no tiene un formato válido.');
      return;
    }
    navigate(`/dashboard/chat/${id}`);
  }

  return (
    <div>
      <PageHeader title="Chat" subtitle="Conversaciones con tus hijos." />

      <p className={styles.empty}>Acá vas a poder ver y responder los chats con tus hijos.</p>

      {import.meta.env.DEV && (
        <form className={styles.devForm} onSubmit={handleOpen}>
          <span className={styles.devLabel}>Solo desarrollo — abrir conversación por ID</span>
          <div className={styles.devRow}>
            <input
              type="text"
              className={styles.input}
              placeholder="conversation_id (UUID)"
              value={conversationId}
              onChange={(e) => setConversationId(e.target.value)}
            />
            <button type="submit" className={styles.button}>
              Abrir
            </button>
          </div>
          {error && <p className={styles.error}>{error}</p>}
        </form>
      )}
    </div>
  );
}
