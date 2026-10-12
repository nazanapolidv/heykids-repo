import { Navigate, Outlet } from 'react-router-dom';
import { useAuth } from '../features/auth/context/AuthContext';
import { LoadingState } from '../shared/components/LoadingState';

// Evita que un tutor ya logueado vea /login o /register de nuevo — inverso
// de ProtectedRoute.
export function GuestRoute() {
  const { session, isLoading } = useAuth();

  if (isLoading) {
    return <LoadingState />;
  }

  if (session) {
    return <Navigate to="/dashboard" replace />;
  }

  return <Outlet />;
}
