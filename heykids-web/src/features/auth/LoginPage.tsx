import { useNavigate } from 'react-router-dom';
import { AuthLayout } from './components/AuthLayout';
import { LoginForm } from './components/LoginForm';
import { useAuth } from './context/AuthContext';
import styles from './LoginPage.module.scss';

// Login exclusivo de Tutor Principal / Secundario. No existe login infantil
// en Web — el hijo se autentica únicamente desde la app Mobile.

export function LoginPage() {
  const { loginAsMockTutor } = useAuth();
  const navigate = useNavigate();

  function handleDemoLogin() {
    loginAsMockTutor();
    navigate('/dashboard');
  }

  return (
    <AuthLayout
      brandTitle={
        <>
          Un mundo digital
          <br />
          seguro para los chicos.
        </>
      }
      brandDescription="Ingresá y seguí supervisando la vida digital de tus hijos con tranquilidad."
    >
      <div>
        <LoginForm />
        {import.meta.env.DEV && (
          <button type="button" className={styles.devButton} onClick={handleDemoLogin}>
            🧪 Ver dashboard con datos mock (solo desarrollo — heykids-backend todavía no tiene login real)
          </button>
        )}
      </div>
    </AuthLayout>
  );
}

export default LoginPage;
