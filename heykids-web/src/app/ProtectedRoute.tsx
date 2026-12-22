import { Navigate, Outlet } from 'react-router-dom';
import { useAuth } from '../features/auth/context/AuthContext';
import { LoadingState } from '../shared/components/LoadingState';
import type { AccountType } from '../shared/types/user';
import { homePathFor } from './sessionHome';

interface ProtectedRouteProps {
  // Qué tipo de cuenta puede entrar: el panel es del tutor y los chats del
  // chico. Con una sesión del otro tipo se lo manda a su propia área (si un
  // chico entrara al panel, todas las llamadas del tutor le darían 403).
  accountType: AccountType;
}

export function ProtectedRoute({ accountType }: ProtectedRouteProps) {
  const { session, isRestoring } = useAuth();

  if (isRestoring) {
    return <LoadingState />;
  }

  if (!session) {
    return <Navigate to={accountType === 'CHILD' ? '/login?cuenta=chico' : '/login'} replace />;
  }

  if (session.user_type !== accountType) {
    return <Navigate to={homePathFor(session)} replace />;
  }

  return <Outlet />;
}
