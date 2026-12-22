import { BrowserRouter, Routes, Route, Navigate, Outlet } from 'react-router-dom';
import { AppLayout } from '../shared/components/AppLayout';
import { DashboardShell } from './DashboardShell';
import { ProtectedRoute } from './ProtectedRoute';
import { GuestRoute } from './GuestRoute';

import { LandingRoute } from './LandingRoute';
import { LoginPage } from '../features/auth/LoginPage';
import { RegisterPage } from '../features/auth/RegisterPage';
import { LogoutButton } from '../features/auth/components/LogoutButton';
import { DashboardOverviewPage } from '../features/dashboard/DashboardOverviewPage';
import { SupervisionPage } from '../features/supervision/SupervisionPage';
import { SupervisedThreadPage } from '../features/supervision/SupervisedThreadPage';
import { AlertsPage } from '../features/alerts/AlertsPage';
import { ContactsPage } from '../features/contacts/ContactsPage';
import { AuthorizedAdultsPage } from '../features/authorizedAdults/AuthorizedAdultsPage';
import { ChatPage } from '../features/messaging/ChatPage';
import { ChatThreadPage } from '../features/messaging/ChatThreadPage';
import { FamilyPage } from '../features/family/FamilyPage';
import { ChildChatsPage } from '../features/childArea/ChildChatsPage';
import { ChildChatThreadPage } from '../features/childArea/ChildChatThreadPage';
import { ChildProfilePage } from '../features/childArea/ChildProfilePage';
import { ChildContactsPage } from '../features/childArea/ChildContactsPage';
import { LegalPage } from '../features/legal/LegalPage';
import { ChildShell } from './ChildShell';

// Alcance de Web: landing pública, login de tutores y de chicos, el Centro de
// Control Parental del tutor (/dashboard: supervisión, alertas, familia,
// contactos, chat con sus hijos) y el área del chico (/chico: chatear con los
// contactos y tutores, buscar contactos por alias y cambiar su PIN).
// Cada área exige su tipo de cuenta.
//
// La landing y las páginas de auth traen su propio header/layout (ver
// features/landing y features/auth), por eso quedan fuera del AppLayout
// genérico — ese envuelve el panel del tutor y el área del chico.

function AppShell() {
  return (
    <AppLayout headerEnd={<LogoutButton />}>
      <Outlet />
    </AppLayout>
  );
}

export function AppRouter() {
  return (
    <BrowserRouter>
      <Routes>
        {/* Público */}
        <Route path="/" element={<LandingRoute />} />
        <Route path="/terminos" element={<LegalPage kind="terms" />} />
        <Route path="/privacidad" element={<LegalPage kind="privacy" />} />
        <Route path="/seguridad" element={<LegalPage kind="safety" />} />

        {/* Un tutor ya logueado que entra acá va directo al dashboard */}
        <Route element={<GuestRoute />}>
          <Route path="/login" element={<LoginPage />} />
          <Route path="/register" element={<RegisterPage />} />
        </Route>

        {/* Centro de Control Parental (requiere sesión de tutor) */}
        <Route element={<AppShell />}>
          <Route element={<ProtectedRoute accountType="ADULT" />}>
            <Route element={<DashboardShell />}>
              <Route path="/dashboard" element={<DashboardOverviewPage />} />
              <Route path="/dashboard/supervision" element={<SupervisionPage />} />
              <Route path="/dashboard/supervision/:childId" element={<SupervisionPage />} />
              <Route path="/dashboard/supervision/:childId/:conversationId" element={<SupervisedThreadPage />} />
              <Route path="/dashboard/alerts" element={<AlertsPage />} />
              <Route path="/dashboard/contacts" element={<ContactsPage />} />
              <Route path="/dashboard/adults" element={<AuthorizedAdultsPage />} />
              <Route path="/dashboard/adults/:childId" element={<AuthorizedAdultsPage />} />
              <Route path="/dashboard/chat" element={<ChatPage />} />
              <Route path="/dashboard/chat/:conversationId" element={<ChatThreadPage />} />
              <Route path="/dashboard/family" element={<FamilyPage />} />
            </Route>
          </Route>

          {/* Área del chico (requiere sesión de chico) */}
          <Route element={<ProtectedRoute accountType="CHILD" />}>
            <Route element={<ChildShell />}>
              <Route path="/chico" element={<ChildChatsPage />} />
              <Route path="/chico/contactos" element={<ChildContactsPage />} />
              <Route path="/chico/chat/:channel/:conversationId" element={<ChildChatThreadPage />} />
              <Route path="/chico/perfil" element={<ChildProfilePage />} />
            </Route>
          </Route>
        </Route>

        <Route path="*" element={<Navigate to="/" replace />} />
      </Routes>
    </BrowserRouter>
  );
}
