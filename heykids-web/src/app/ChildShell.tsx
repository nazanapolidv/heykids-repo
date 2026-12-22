import { Outlet } from 'react-router-dom';
import { ChildLayout } from '../features/childArea/components/ChildLayout';

// Marco de las pantallas del chico (menú Chats / Perfil). Ruta de layout: se
// monta una sola vez al navegar entre sus secciones.
export function ChildShell() {
  return (
    <ChildLayout>
      <Outlet />
    </ChildLayout>
  );
}
