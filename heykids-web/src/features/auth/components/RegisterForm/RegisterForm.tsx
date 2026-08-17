import { useState, type FormEvent } from 'react';
import { Link, useNavigate } from 'react-router-dom';
import { Mail, User } from 'lucide-react';
import { useAuth } from '../../context/AuthContext';
import { ApiError } from '../../../../shared/api/apiClient';
import { FormField } from '../FormField';
import { PasswordField } from '../PasswordField';
import styles from '../AuthForm.module.scss';

export function RegisterForm() {
  const { registerPrimaryTutor, isLoading } = useAuth();
  const navigate = useNavigate();
  const [displayName, setDisplayName] = useState('');
  const [email, setEmail] = useState('');
  const [password, setPassword] = useState('');
  const [acceptedTerms, setAcceptedTerms] = useState(false);
  const [formError, setFormError] = useState<string | null>(null);

  async function handleSubmit(event: FormEvent) {
    event.preventDefault();
    setFormError(null);

    if (!acceptedTerms) {
      setFormError('Tenés que aceptar los Términos y la Política de Privacidad para continuar.');
      return;
    }

    try {
      await registerPrimaryTutor({ displayName, email, password });
      navigate('/dashboard');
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
      <h2 className={styles.title}>Creá tu cuenta de tutor</h2>
      <p className={styles.subtitle}>Tardás menos de un minuto. Sin tarjeta de crédito.</p>

      <form className={styles.form} onSubmit={handleSubmit}>
        <FormField
          id="register-name"
          icon={<User size={16} />}
          label="Nombre completo"
          type="text"
          placeholder="Ej: María González"
          value={displayName}
          onChange={(e) => setDisplayName(e.target.value)}
          autoComplete="name"
          required
        />
        <FormField
          id="register-email"
          icon={<Mail size={16} />}
          label="Correo electrónico"
          type="email"
          placeholder="tucorreo@ejemplo.com"
          value={email}
          onChange={(e) => setEmail(e.target.value)}
          autoComplete="email"
          required
        />
        <PasswordField
          id="register-password"
          value={password}
          onChange={(e) => setPassword(e.target.value)}
          hint="Usá al menos 8 caracteres, con una mayúscula y un número."
          autoComplete="new-password"
          required
          minLength={8}
        />

        <label className={styles.terms}>
          <input type="checkbox" checked={acceptedTerms} onChange={(e) => setAcceptedTerms(e.target.checked)} />
          <span>
            Acepto los <a href="#">Términos y Condiciones</a> y la <a href="#">Política de Privacidad</a> de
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
