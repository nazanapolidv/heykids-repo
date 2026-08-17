import { AuthLayout } from './components/AuthLayout';
import { RegisterForm } from './components/RegisterForm';

// Registro de Tutor Principal. Los Tutores Secundarios no se registran acá:
// se suman por invitación desde el Dashboard > Familia (ver familyService).

export function RegisterPage() {
  return (
    <AuthLayout>
      <RegisterForm />
    </AuthLayout>
  );
}

export default RegisterPage;
