import { useState, type FormEvent } from 'react';
import { Link, useNavigate } from 'react-router-dom';
import { Mail } from 'lucide-react';
import { useAuth } from '../../context/AuthContext';
import { ApiError } from '../../../../shared/api/apiClient';
import { FormField } from '../FormField';
import { PasswordField } from '../PasswordField';
import { PASSWORD_MIN_LENGTH, checkPasswordPolicy, translateBackendPasswordError } from '../../passwordPolicy';
import styles from '../AuthForm.module.scss';

export function RegisterForm() {
  const { registerPrimaryTutor, isLoading } = useAuth();
  const navigate = useNavigate();
  const [email, setEmail] = useState('');
  const [password, setPassword] = useState('');
  const [acceptedTerms, setAcceptedTerms] = useState(false);
  const [emailError, setEmailError] = useState<string | undefined>();
  const [passwordError, setPasswordError] = useState<string | undefined>();
  const [formError, setFormError] = useState<string | null>(null);

  async function handleSubmit(event: FormEvent) {
    event.preventDefault();
    setFormError(null);
    setEmailError(undefined);
    setPasswordError(undefined);

    const policyError = checkPasswordPolicy(password);
    if (policyError) {
      setPasswordError(policyError);
      return;
    }

    if (!acceptedTerms) {
      setFormError('Tenés que aceptar los Términos y la Política de Privacidad para continuar.');
      return;
    }

    try {
      await registerPrimaryTutor({ email, password });
      navigate('/dashboard');
    } catch (error) {
      if (error instanceof ApiError && error.body && typeof error.body === 'object') {
        const fieldErrors = error.body as Record<string, string[] | undefined>;
        const email0 = fieldErrors.email?.[0];
        // El backend actual manda los errores de contraseña en `password` y en
        // castellano: se muestran tal cual. Uno anterior los mandaba en inglés
        // y en `non_field_errors`: se traducen y también van al campo.
        const nonField = fieldErrors.non_field_errors ?? [];
        const passwordMessages = [
          ...(fieldErrors.password ?? []).map((m) => translateBackendPasswordError(m) ?? m),
          ...nonField.map(translateBackendPasswordError),
        ].filter((m): m is string => Boolean(m));
        const password0 = passwordMessages[0];
        const other0 = nonField.find((m) => !translateBackendPasswordError(m)) ?? fieldErrors.alias?.[0];

        setEmailError(email0);
        setPasswordError(password0);
        if (!email0 && !password0) {
          setFormError(other0 ?? error.message);
        }
      } else {
        setFormError('No pudimos conectar con el servidor. Probá de nuevo en unos minutos.');
      }
    }
  }

  return (
    <div className={styles.card}>
      <h2 className={styles.title}>Creá tu cuenta de tutor</h2>
      <p className={styles.subtitle}>Tardás menos de un minuto. Sin tarjeta de crédito.</p>

      <form className={styles.form} onSubmit={handleSubmit}>
        <FormField
          id="register-email"
          icon={<Mail size={16} />}
          label="Correo electrónico"
          type="email"
          placeholder="tucorreo@ejemplo.com"
          value={email}
          onChange={(e) => setEmail(e.target.value)}
          autoComplete="email"
          error={emailError}
          required
        />
        <PasswordField
          id="register-password"
          value={password}
          onChange={(e) => {
            setPassword(e.target.value);
            setPasswordError(undefined);
          }}
          hint={`Usá al menos ${PASSWORD_MIN_LENGTH} caracteres, con una mayúscula y un número.`}
          autoComplete="new-password"
          error={passwordError}
          required
        />

        <label className={styles.terms}>
          <input type="checkbox" checked={acceptedTerms} onChange={(e) => setAcceptedTerms(e.target.checked)} />
          <span>
            Acepto los <Link to="/terminos" target="_blank" rel="noopener noreferrer">Términos y Condiciones</Link> y la <Link to="/privacidad" target="_blank" rel="noopener noreferrer">Política de Privacidad</Link> de
            HeyKids!
          </span>
        </label>

        {formError && <p className={styles.formError}>{formError}</p>}

        <button type="submit" className={styles.submitButton} disabled={isLoading}>
          {isLoading ? 'Creando cuenta…' : 'Crear mi cuenta gratis'}
        </button>

        <p className={styles.switch}>
          ¿Ya tenés cuenta?{' '}
          <Link to="/login" className={styles.switchLink}>
            Ingresá
          </Link>
        </p>
      </form>
    </div>
  );
}

export default RegisterForm;
