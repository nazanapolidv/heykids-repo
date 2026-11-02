import { AuthLayout } from './components/AuthLayout';
import { LoginForm } from './components/LoginForm';

// Login exclusivo de Tutor Principal / Secundario. No existe login infantil
// en Web — el hijo se autentica únicamente desde la app Mobile.

export function LoginPage() {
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
      <LoginForm />
    </AuthLayout>
  );
}

export default LoginPage;
