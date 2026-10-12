import { Outlet } from 'react-router-dom';
import { DashboardLayout } from '../features/dashboard/components/DashboardLayout';
import { useChatActivity } from '../features/messaging/hooks/useChatActivity';

// Marco común de todas las pantallas del dashboard. Vive acá (raíz de
// composición) porque junta el menú de dashboard con el indicador de chat de
// messaging, y como es una ruta de layout se monta una sola vez: el indicador
// no se reinicia ni se vuelve a consultar al navegar entre secciones.
export function DashboardShell() {
  const { hasNew: hasNewChat } = useChatActivity();

  return (
    <DashboardLayout badges={{ '/dashboard/chat': hasNewChat }}>
      <Outlet />
    </DashboardLayout>
  );
}
