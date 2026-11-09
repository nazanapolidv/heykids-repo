import { Navigate, Outlet } from 'react-router-dom';
import { useAuth } from '../features/auth/context/AuthContext';
import { LoadingState } from '../shared/components/LoadingState';

// Protege todo lo que cuelga de /dashboard. Solo hay un tipo de sesión
// posible en Web: Tutor Principal o Secundario — no hace falta chequeo de
// rol adicional, cualquier sesión válida en Web es de un tutor.
export function ProtectedRoute() {
  const { session, isRestoring } = useAuth();

  if (isRestoring) {
    return <LoadingState />;
  }

  if (!session) {
    return <Navigate to="/login" replace />;
  }

  return <Outlet />;
}
