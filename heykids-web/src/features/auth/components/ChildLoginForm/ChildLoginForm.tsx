import { useState, type FormEvent, type ReactNode } from 'react';
import { useNavigate } from 'react-router-dom';
import { AtSign, Lock } from 'lucide-react';
import { useAuth } from '../../context/AuthContext';
import { ApiError } from '../../../../shared/api/apiClient';
import { CHILD_PIN_LENGTH, sanitizePinInput } from '../../../../shared/format/childPin';
import { FormField } from '../FormField';
import styles from '../AuthForm.module.scss';

interface ChildLoginFormProps {
  // Contenido arriba del título (las pestañas tutor/chico).
  header?: ReactNode;
}

// Login del chico con su alias y su PIN, igual que en la app. El backend
// responde "Credenciales inválidas." sin decir si falló el alias o el PIN.
export function ChildLoginForm({ header }: ChildLoginFormProps) {
  const { loginChild, isLoading } = useAuth();
  const navigate = useNavigate();
  const [alias, setAlias] = useState('');
  const [pin, setPin] = useState('');
  const [formError, setFormError] = useState<string | null>(null);

  async function handleSubmit(event: FormEvent) {
    event.preventDefault();
    setFormError(null);
    // El "@" es solo visual: el alias real no lo lleva.
    const cleanAlias = alias.trim().replace(/^@+/, '').toLowerCase();
    try {
      await loginChild(cleanAlias, pin);
      navigate('/chico');
    } catch (error) {
      setFormError(
        error instanceof ApiError
          ? error.message
          : 'No pudimos conectar con el servidor. Probá de nuevo en unos minutos.',
      );
    }
  }

  return (
    <div className={styles.card}>
      {header}
      <h2 className={styles.title}>¡Hola!</h2>
      <p className={styles.subtitle}>Ingresá con tu alias y tu PIN para chatear.</p>
      <p className={styles.demoNotice} role="note">
        Esta versión Web del área infantil está disponible para mostrar las funcionalidades de HeyKids! en la defensa.
        La experiencia principal para chicos y chicas está pensada para la app de Android.
      </p>

      <form className={styles.form} onSubmit={handleSubmit}>
        <FormField
          id="child-login-alias"
          icon={<AtSign size={16} />}
          label="Tu alias"
          placeholder="tomi82"
          value={alias}
          onChange={(e) => setAlias(e.target.value)}
          autoComplete="username"
          autoCapitalize="none"
          spellCheck={false}
          required
        />
        <FormField
          id="child-login-pin"
          icon={<Lock size={16} />}
          label="Tu PIN"
          type="password"
          inputMode="numeric"
          placeholder="6 números"
          value={pin}
          onChange={(e) => setPin(sanitizePinInput(e.target.value))}
          autoComplete="current-password"
          minLength={CHILD_PIN_LENGTH}
          maxLength={CHILD_PIN_LENGTH}
          required
        />

        {formError && <p className={styles.formError}>{formError}</p>}

        <button
          type="submit"
          className={styles.submitButton}
          disabled={isLoading || pin.length !== CHILD_PIN_LENGTH || !alias.trim()}
        >
          {isLoading ? 'Ingresando…' : 'Entrar'}
        </button>

        <p className={styles.switch}>¿No tenés cuenta? Pedile a tu tutor que te la cree.</p>
      </form>
    </div>
  );
}
