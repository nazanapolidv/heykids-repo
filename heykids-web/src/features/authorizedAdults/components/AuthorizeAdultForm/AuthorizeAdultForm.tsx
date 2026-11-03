import { useState, type FormEvent } from 'react';
import { UserPlus } from 'lucide-react';
import { isValidAdultCode } from '../../errors';
import styles from './AuthorizeAdultForm.module.scss';

interface AuthorizeAdultFormProps {
  childAlias: string;
  // Código de la cuenta del propio tutor: no tiene sentido autorizarse a sí mismo.
  ownCode: string | undefined;
  isBusy: boolean;
  // Devuelve true si la solicitud se envió (para limpiar el campo).
  onSubmit: (adultCode: string) => Promise<boolean>;
}

export function AuthorizeAdultForm({ childAlias, ownCode, isBusy, onSubmit }: AuthorizeAdultFormProps) {
  const [code, setCode] = useState('');
  const [validationError, setValidationError] = useState<string | null>(null);

  async function handleSubmit(event: FormEvent) {
    event.preventDefault();
    const trimmed = code.trim();
    if (!isValidAdultCode(trimmed)) {
      setValidationError('Pegá el código completo que te pasó el adulto (se ve en su pantalla "Adultos autorizados").');
      return;
    }
    if (ownCode && trimmed.toLowerCase() === ownCode.toLowerCase()) {
      setValidationError('Ese es tu propio código: ya sos tutor, no hace falta autorizarte.');
      return;
    }
    setValidationError(null);
    if (await onSubmit(trimmed)) setCode('');
  }

  return (
    <form className={styles.form} onSubmit={handleSubmit} noValidate>
      <label className={styles.label} htmlFor="adult-code">
        Autorizar a un adulto para chatear con @{childAlias}
      </label>
      <div className={styles.row}>
        <input
          id="adult-code"
          className={styles.input}
          value={code}
          onChange={(event) => setCode(event.target.value)}
          placeholder="Código del adulto"
          autoComplete="off"
          spellCheck={false}
          aria-invalid={validationError !== null}
          aria-describedby={validationError ? 'adult-code-error' : undefined}
        />
        <button type="submit" className={styles.submit} disabled={isBusy || code.trim() === ''}>
          <UserPlus size={14} /> {isBusy ? 'Enviando…' : 'Enviar solicitud'}
        </button>
      </div>
      {validationError && (
        <p id="adult-code-error" className={styles.error} role="alert">
          {validationError}
        </p>
      )}
    </form>
  );
}
