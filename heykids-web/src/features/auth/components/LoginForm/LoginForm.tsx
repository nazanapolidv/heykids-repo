import { useState, type FormEvent, type ReactNode } from 'react';
import { Link, useNavigate } from 'react-router-dom';
import { Mail } from 'lucide-react';
import { useAuth } from '../../context/AuthContext';
import { ApiError } from '../../../../shared/api/apiClient';
import { FormField } from '../FormField';
import { PasswordField } from '../PasswordField';
import styles from '../AuthForm.module.scss';

interface LoginFormProps {
  // Contenido arriba del título (las pestañas tutor/chico).
  header?: ReactNode;
}

export function LoginForm({ header }: LoginFormProps) {
  const { login, isLoading } = useAuth();
  const navigate = useNavigate();
  const [email, setEmail] = useState('');
  const [password, setPassword] = useState('');
  const [formError, setFormError] = useState<string | null>(null);

  async function handleSubmit(event: FormEvent) {
    event.preventDefault();
    setFormError(null);
    try {
      await login(email, password);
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
      {header}
      <h2 className={styles.title}>Ingresá a tu cuenta</h2>
      <p className={styles.subtitle}>Accedé a tus chats o al Centro de Control Parental según tus permisos.</p>

      <form className={styles.form} onSubmit={handleSubmit}>
        <FormField
          id="login-email"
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
          id="login-password"
          value={password}
          onChange={(e) => setPassword(e.target.value)}
          autoComplete="current-password"
          required
        />

        {formError && <p className={styles.formError}>{formError}</p>}

        <button type="submit" className={styles.submitButton} disabled={isLoading}>
          {isLoading ? 'Ingresando…' : 'Ingresar'}
        </button>

        <p className={styles.switch}>
          ¿No tenés cuenta?{' '}
          <Link to="/register" className={styles.switchLink}>
            Creá una gratis
          </Link>
        </p>
      </form>
    </div>
  );
}
