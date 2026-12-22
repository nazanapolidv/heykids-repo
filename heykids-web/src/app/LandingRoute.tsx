import { useAuth } from '../features/auth/context/AuthContext';
import { LandingPage } from '../features/landing/LandingPage';
import { homePathFor } from './sessionHome';

// Conecta la landing con la sesión: con alguien logueado, el menú ofrece ir a
// su área (el panel del tutor o los chats del chico) y cerrar sesión en lugar
// de "Ingresar" / "Registrarse". Vive en app/ (raíz de composición) porque
// landing no debe importar de auth.
export function LandingRoute() {
  const { session, isRestoring, logout } = useAuth();

  const sessionStatus = isRestoring ? 'restoring' : session ? 'authenticated' : 'guest';
  const panelLink = session
    ? { to: homePathFor(session), label: session.user_type === 'CHILD' ? 'Ir a mis chats' : 'Ir al panel' }
    : undefined;

  // Se queda en la landing. Aunque el servidor falle, logout() ya cerró la
  // sesión local, así que el error no cambia nada.
  function handleLogout() {
    logout().catch(() => {});
  }

  return <LandingPage sessionStatus={sessionStatus} onLogout={handleLogout} panelLink={panelLink} />;
}
