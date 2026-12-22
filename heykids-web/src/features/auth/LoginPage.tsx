import { useState } from 'react';
import { useSearchParams } from 'react-router-dom';
import { AuthLayout } from './components/AuthLayout';
import { ChildLoginForm } from './components/ChildLoginForm';
import { LoginForm } from './components/LoginForm';
import { LoginTabs, type LoginRole } from './components/LoginTabs';

// Login de tutores (email + contraseña) y de chicos (alias + PIN). Arranca en
// tutor salvo que el link pida otra cosa (?cuenta=chico).

export function LoginPage() {
  const [searchParams] = useSearchParams();
  const [role, setRole] = useState<LoginRole>(searchParams.get('cuenta') === 'chico' ? 'child' : 'tutor');
  const tabs = <LoginTabs value={role} onChange={setRole} />;

  return (
    <AuthLayout
      brandTitle={
        <>
          Un mundo digital
          <br />
          seguro para los chicos.
        </>
      }
      brandDescription={
        role === 'child'
          ? 'Chateá con tus amigos y tus tutores, en un lugar pensado para vos.'
          : 'Ingresá y seguí supervisando la vida digital de tus hijos con tranquilidad.'
      }
    >
      {role === 'child' ? <ChildLoginForm header={tabs} /> : <LoginForm header={tabs} />}
    </AuthLayout>
  );
}

export default LoginPage;
