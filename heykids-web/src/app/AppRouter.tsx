import { BrowserRouter, Routes, Route, Navigate, Outlet } from 'react-router-dom';
import { AppLayout } from '../shared/components/AppLayout';
import { DashboardLayout } from '../features/dashboard/components/DashboardLayout';
import { ProtectedRoute } from './ProtectedRoute';
import { GuestRoute } from './GuestRoute';

import { LandingPage } from '../features/landing/LandingPage';
import { LoginPage } from '../features/auth/LoginPage';
import { RegisterPage } from '../features/auth/RegisterPage';
import { LogoutButton } from '../features/auth/components/LogoutButton';
import { DashboardOverviewPage } from '../features/dashboard/DashboardOverviewPage';
import { SupervisionPage } from '../features/supervision/SupervisionPage';
import { AlertsPage } from '../features/alerts/AlertsPage';
import { ContactsPage } from '../features/contacts/ContactsPage';
import { ChatPage } from '../features/messaging/ChatPage';
import { ChatThreadPage } from '../features/messaging/ChatThreadPage';
import { FamilyPage } from '../features/family/FamilyPage';
import { DevicesPage } from '../features/devices/DevicesPage';

// Alcance de Web = Centro de Control Parental: landing pública, auth de
// tutor, dashboard de supervisión, gestión administrativa de familia/
// contactos/dispositivos. No hay rutas de hijo ni de chat.
//
// La landing y las páginas de auth traen su propio header/layout (ver
// features/landing y features/auth), por eso quedan fuera del AppLayout
// genérico — ese solo envuelve el Centro de Control Parental (dashboard).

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
        <Route path="/" element={<LandingPage />} />

        {/* Un tutor ya logueado que entra acá va directo al dashboard */}
        <Route element={<GuestRoute />}>
          <Route path="/login" element={<LoginPage />} />
          <Route path="/register" element={<RegisterPage />} />
        </Route>

        {/* Centro de Control Parental (requiere sesión de tutor) */}
        <Route element={<AppShell />}>
          <Route element={<ProtectedRoute />}>
            <Route
              path="/dashboard"
              element={
                <DashboardLayout>
                  <DashboardOverviewPage />
                </DashboardLayout>
              }
            />
            <Route
              path="/dashboard/supervision"
              element={
                <DashboardLayout>
                  <SupervisionPage />
                </DashboardLayout>
              }
            />
            <Route
              path="/dashboard/alerts"
              element={
                <DashboardLayout>
                  <AlertsPage />
                </DashboardLayout>
              }
            />
            <Route
              path="/dashboard/contacts"
              element={
                <DashboardLayout>
                  <ContactsPage />
                </DashboardLayout>
              }
            />
            <Route
              path="/dashboard/chat"
              element={
                <DashboardLayout>
                  <ChatPage />
                </DashboardLayout>
              }
            />
            <Route
              path="/dashboard/chat/:conversationId"
              element={
                <DashboardLayout>
                  <ChatThreadPage />
                </DashboardLayout>
              }
            />
            <Route
              path="/dashboard/family"
              element={
                <DashboardLayout>
                  <FamilyPage />
                </DashboardLayout>
              }
            />
            <Route
              path="/dashboard/devices"
              element={
                <DashboardLayout>
                  <DevicesPage />
                </DashboardLayout>
              }
            />
          </Route>
        </Route>

        <Route path="*" element={<Navigate to="/" replace />} />
      </Routes>
    </BrowserRouter>
  );
}
