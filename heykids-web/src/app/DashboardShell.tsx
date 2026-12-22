import { Navigate, Outlet, useLocation } from 'react-router-dom';
import { AlertsProvider, useAlerts } from '../features/alerts/context/AlertsContext';
import { useAuth } from '../features/auth/context/AuthContext';
import { DashboardLayout } from '../features/dashboard/components/DashboardLayout';
import { useChatActivity } from '../features/messaging/hooks/useChatActivity';
import { ErrorNotice } from '../shared/components/ErrorNotice';
import { LoadingState } from '../shared/components/LoadingState';
import { useAdultPanelAccess } from './useAdultPanelAccess';

// Marco común de todas las pantallas del dashboard. Vive acá (raíz de
// composición) porque junta el menú de dashboard con los indicadores de chat
// (messaging) y de alertas, y como es una ruta de layout se monta una sola
// vez: los indicadores no se reinician ni se vuelven a consultar al navegar
// entre secciones.
function DashboardFrame() {
  const { hasNew: hasNewChat } = useChatActivity();
  const { unreadCount } = useAlerts();

  return (
    <DashboardLayout badges={{ '/dashboard/chat': hasNewChat, '/dashboard/alerts': unreadCount > 0 }}>
      <Outlet />
    </DashboardLayout>
  );
}

export function DashboardShell() {
  const { session } = useAuth();
  const { pathname } = useLocation();
  const { access, error, retry } = useAdultPanelAccess(session?.id);

  if (error) return <ErrorNotice message={error} onRetry={retry} />;
  if (!access) return <LoadingState />;

  if (access === 'chat-only') {
    // El backend vuelve a autorizar cada recurso. Esta navegación evita
    // ofrecer controles parentales a una cuenta que solo tiene permiso de chat.
    if (pathname === '/dashboard') return <Navigate to="/dashboard/chat" replace />;
    if (!pathname.startsWith('/dashboard/chat') && pathname !== '/dashboard/family') {
      return <Navigate to="/dashboard/chat" replace />;
    }
    return (
      <DashboardLayout chatOnly>
        <Outlet />
      </DashboardLayout>
    );
  }

  // key = id del tutor: otra sesión arranca con la bandeja de alertas vacía
  // en vez de heredar la del usuario anterior.
  return (
    <AlertsProvider key={session?.id}>
      <DashboardFrame />
    </AlertsProvider>
  );
}
