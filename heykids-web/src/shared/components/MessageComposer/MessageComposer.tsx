import { useState, type FormEvent, type KeyboardEvent } from 'react';
import { Send } from 'lucide-react';
import styles from './MessageComposer.module.scss';

// Límite real del backend (validation.py): 2000 caracteres Unicode.
const MAX_CHARACTERS = 2000;

interface MessageComposerProps {
  // Devuelve true si el mensaje se envió (se limpia el borrador) o false si
  // falló (se conserva el texto para poder reintentar).
  onSend: (body: string) => Promise<boolean>;
  error: string | null;
  // Orientación extra debajo del error (p. ej. a quién pedir ayuda).
  hint?: string | null;
}

export function MessageComposer({ onSend, error, hint = null }: MessageComposerProps) {
  const [draft, setDraft] = useState('');
  const [isSending, setIsSending] = useState(false);

  async function submit() {
    if (isSending || !draft.trim()) return;
    setIsSending(true);
    try {
      const sent = await onSend(draft);
      if (sent) setDraft('');
    } finally {
      setIsSending(false);
    }
  }

  function handleSubmit(event: FormEvent) {
    event.preventDefault();
    void submit();
  }

  function handleKeyDown(event: KeyboardEvent<HTMLTextAreaElement>) {
    if (event.key === 'Enter' && !event.shiftKey) {
      event.preventDefault();
      void submit();
    }
  }

  return (
    <form className={styles.form} onSubmit={handleSubmit}>
      <div className={styles.inputRow}>
        <textarea
          className={styles.textarea}
          placeholder="Escribí un mensaje…"
          value={draft}
          onChange={(e) => setDraft(e.target.value)}
          onKeyDown={handleKeyDown}
          maxLength={MAX_CHARACTERS}
          rows={2}
          aria-label="Mensaje"
        />
        <button
          type="submit"
          className={styles.sendButton}
          disabled={isSending || !draft.trim()}
          aria-label="Enviar mensaje"
        >
          <Send size={16} />
        </button>
      </div>
      {error && <p className={styles.error}>{error}</p>}
      {hint && <p className={styles.hint}>{hint}</p>}
    </form>
  );
}
