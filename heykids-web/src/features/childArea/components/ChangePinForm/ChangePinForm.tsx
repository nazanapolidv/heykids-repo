import { useState, type FormEvent } from 'react';
import { ApiError } from '../../../../shared/api/apiClient';
import { describeError } from '../../../../shared/api/describeError';
import { CHILD_PIN_LENGTH, sanitizePinInput } from '../../../../shared/format/childPin';
import { childAccountService } from '../../api/childAccountService';
import styles from './ChangePinForm.module.scss';

// Cambio de PIN del chico. El backend valida todo (6 dígitos, que no sea uno
// demasiado fácil, que sea distinto del actual); acá solo se evita mandar algo
// que seguro rechaza. Equivocarse con el PIN actual cuenta como un intento
// fallido, igual que en el login: con varios seguidos la cuenta se bloquea un rato.

type FieldErrors = Partial<Record<'current' | 'next' | 'confirm', string>>;

const LOCKED_MESSAGE =
  'Por seguridad, el cambio de PIN quedó bloqueado por un rato. Probá de nuevo más tarde.';

function firstMessage(body: unknown, field: string): string | undefined {
  if (typeof body !== 'object' || body === null) return undefined;
  const value = (body as Record<string, unknown>)[field];
  return Array.isArray(value) && typeof value[0] === 'string' ? value[0] : undefined;
}

export function ChangePinForm() {
  const [currentPin, setCurrentPin] = useState('');
  const [newPin, setNewPin] = useState('');
  const [confirmPin, setConfirmPin] = useState('');
  const [fieldErrors, setFieldErrors] = useState<FieldErrors>({});
  const [formError, setFormError] = useState<string | null>(null);
  const [success, setSuccess] = useState(false);
  const [isSaving, setIsSaving] = useState(false);

  async function handleSubmit(event: FormEvent) {
    event.preventDefault();
    setFormError(null);
    setSuccess(false);

    const errors: FieldErrors = {};
    if (newPin.length !== CHILD_PIN_LENGTH) errors.next = `El PIN nuevo tiene que tener ${CHILD_PIN_LENGTH} números.`;
    else if (newPin === currentPin) errors.next = 'El PIN nuevo tiene que ser distinto del actual.';
    if (confirmPin !== newPin) errors.confirm = 'Los dos PIN nuevos no coinciden.';
    setFieldErrors(errors);
    if (Object.keys(errors).length > 0) return;

    setIsSaving(true);
    try {
      await childAccountService.changePin(currentPin, newPin);
      setSuccess(true);
      setCurrentPin('');
      setNewPin('');
      setConfirmPin('');
    } catch (error) {
      if (error instanceof ApiError && error.status === 400) {
        const current = firstMessage(error.body, 'current_pin');
        const next = firstMessage(error.body, 'new_pin');
        if (current || next) {
          setFieldErrors({ current, next });
        } else if (firstMessage(error.body, 'non_field_errors')) {
          setFormError(LOCKED_MESSAGE);
        } else {
          setFormError(describeError(error));
        }
      } else {
        setFormError(describeError(error));
      }
    } finally {
      setIsSaving(false);
    }
  }

  function pinInput(id: string, label: string, value: string, onChange: (value: string) => void, error?: string) {
    return (
      <div className={styles.field}>
        <label htmlFor={id} className={styles.label}>
          {label}
        </label>
        <input
          id={id}
          type="password"
          inputMode="numeric"
          autoComplete={id === 'pin-current' ? 'current-password' : 'new-password'}
          className={styles.input}
          value={value}
          onChange={(e) => onChange(sanitizePinInput(e.target.value))}
          maxLength={CHILD_PIN_LENGTH}
          required
        />
        {error && <p className={styles.error}>{error}</p>}
      </div>
    );
  }

  return (
    <form className={styles.form} onSubmit={handleSubmit}>
      <h2 className={styles.title}>Cambiar mi PIN</h2>
      <p className={styles.help}>Tu PIN tiene {CHILD_PIN_LENGTH} números. No se lo cuentes a nadie que no sea tu tutor.</p>

      {pinInput('pin-current', 'PIN actual', currentPin, setCurrentPin, fieldErrors.current)}
      {pinInput('pin-new', 'PIN nuevo', newPin, setNewPin, fieldErrors.next)}
      {pinInput('pin-confirm', 'Repetí el PIN nuevo', confirmPin, setConfirmPin, fieldErrors.confirm)}

      {formError && <p className={styles.error}>{formError}</p>}
      {success && (
        <p className={styles.success} role="status">
          ¡Listo! Desde ahora entrás con tu PIN nuevo.
        </p>
      )}

      <button type="submit" className={styles.submit} disabled={isSaving}>
        {isSaving ? 'Guardando…' : 'Cambiar PIN'}
      </button>
    </form>
  );
}
