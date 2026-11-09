import { Navigate, Outlet } from 'react-router-dom';
import { useAuth } from '../features/auth/context/AuthContext';
import { LoadingState } from '../shared/components/LoadingState';

// Evita que un tutor ya logueado vea /login o /register de nuevo — inverso
// de ProtectedRoute.
//
// Espera solo a la restauración de la sesión (recarga de página), NO a un login
// en curso: si el formulario se reemplazara por un spinner mientras se inicia
// sesión, se desmontaría y, ante credenciales incorrectas, perdería el mensaje
// de error y lo que el tutor había escrito.
export function GuestRoute() {
  const { session, isRestoring } = useAuth();

  if (isRestoring) {
    return <LoadingState />;
  }

  if (session) {
    return <Navigate to="/dashboard" replace />;
  }

  return <Outlet />;
}
