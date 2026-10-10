import { useState, type FormEvent } from 'react';
import { ApiError } from '../../../../shared/api/apiClient';
import { familyService } from '../../api/familyService';
import type { Child } from '../../../../shared/families/types';
import styles from './AddChildForm.module.scss';

interface AddChildFormProps {
  familyId: string;
  onChildCreated: (child: Child) => void;
}

function fieldErrors(body: unknown): Record<string, string[] | undefined> {
  return typeof body === 'object' && body !== null ? (body as Record<string, string[] | undefined>) : {};
}

export function AddChildForm({ familyId, onChildCreated }: AddChildFormProps) {
  const [alias, setAlias] = useState('');
  const [birthDate, setBirthDate] = useState('');
  const [pin, setPin] = useState('');
  const [pinConfirm, setPinConfirm] = useState('');
  const [isSubmitting, setIsSubmitting] = useState(false);
  const [aliasError, setAliasError] = useState<string | undefined>();
  const [birthDateError, setBirthDateError] = useState<string | undefined>();
  const [pinError, setPinError] = useState<string | undefined>();
  const [formError, setFormError] = useState<string | null>(null);

  async function handleSubmit(event: FormEvent) {
    event.preventDefault();
    setFormError(null);
    setAliasError(undefined);
    setBirthDateError(undefined);
    setPinError(undefined);

    if (pin !== pinConfirm) {
      setPinError('Los PIN no coinciden.');
      return;
    }

    setIsSubmitting(true);
    try {
      const child = await familyService.createChild(familyId, {
        alias: alias.trim().toLowerCase(),
        birth_date: birthDate,
        pin,
      });
      onChildCreated(child);
      setAlias('');
      setBirthDate('');
      setPin('');
      setPinConfirm('');
    } catch (error) {
      if (error instanceof ApiError && error.body) {
        const errors = fieldErrors(error.body);
        const alias0 = errors.alias?.[0];
        const birthDate0 = errors.birth_date?.[0];
        const pin0 = errors.pin?.[0];
        // El alta de hijo puede fallar por una restricción de unicidad de
        // alias a nivel de base de datos (no una validación de serializer),
        // que el backend devuelve como texto técnico bajo "__all__" en vez
        // de bajo "alias" — a diferencia del registro de tutor. Se detecta
        // por contenido para mostrar un mensaje entendible igual.
        const all0 = errors.__all__?.[0];
        const isAliasConflict = all0?.toLowerCase().includes('alias');
        const other0 = errors.non_field_errors?.[0] ?? (isAliasConflict ? undefined : all0);

        setAliasError(alias0 ?? (isAliasConflict ? 'Ese alias ya está en uso. Probá con otro.' : undefined));
        setBirthDateError(birthDate0);
        setPinError(pin0);
        if (!alias0 && !isAliasConflict && !birthDate0 && !pin0) {
          setFormError(other0 ?? error.message);
        }
      } else {
        setFormError('No pudimos conectar con el servidor. Probá de nuevo en unos minutos.');
      }
    } finally {
      setIsSubmitting(false);
    }
  }

  return (
    <form className={styles.form} onSubmit={handleSubmit}>
      <h3 className={styles.title}>Agregar hijo/a</h3>

      <label className={styles.field}>
        <span>Alias</span>
        <input
          type="text"
          placeholder="tomi82"
          value={alias}
          onChange={(e) => setAlias(e.target.value)}
          minLength={3}
          maxLength={30}
          pattern="[a-z0-9._]+"
          required
        />
        {aliasError && <span className={styles.error}>{aliasError}</span>}
      </label>

      <label className={styles.field}>
        <span>Fecha de nacimiento</span>
        <input type="date" value={birthDate} onChange={(e) => setBirthDate(e.target.value)} required />
        {birthDateError && <span className={styles.error}>{birthDateError}</span>}
      </label>

      <label className={styles.field}>
        <span>PIN (6 dígitos)</span>
        <input
          type="password"
          inputMode="numeric"
          value={pin}
          onChange={(e) => setPin(e.target.value)}
          minLength={6}
          maxLength={6}
          pattern="[0-9]{6}"
          required
        />
      </label>

      <label className={styles.field}>
        <span>Confirmar PIN</span>
        <input
          type="password"
          inputMode="numeric"
          value={pinConfirm}
          onChange={(e) => setPinConfirm(e.target.value)}
          minLength={6}
          maxLength={6}
          pattern="[0-9]{6}"
          required
        />
        {pinError && <span className={styles.error}>{pinError}</span>}
      </label>

      {formError && <p className={styles.formError}>{formError}</p>}

      <button type="submit" className={styles.submitButton} disabled={isSubmitting}>
        {isSubmitting ? 'Agregando…' : 'Agregar hijo/a'}
      </button>
    </form>
  );
}
