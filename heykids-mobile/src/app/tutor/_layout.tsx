import { Redirect, Tabs } from 'expo-router';

import { AlertsProvider, useAlerts } from '@/features/alerts/context/AlertsContext';
import { useAuth } from '@/features/auth/context/AuthContext';
import { HapticTab } from '@/shared/components/haptic-tab';
import { IconSymbol } from '@/shared/components/ui/icon-symbol';
import { Colors } from '@/shared/constants/theme';
import { useColorScheme } from '@/shared/hooks/use-color-scheme';

// Área del tutor (M8 §7): navegación adulta autenticada, separada de las rutas
// del chico. Alcance acordado para Mobile: leer los chats de cada hijo y ver
// sus alertas. La gestión (familia, contactos, adultos autorizados, chat con
// el hijo) sigue en el Web.
//
// AlertsProvider con key = id del tutor: si cambia la sesión, la bandeja se
// descarta entera (no puede quedar a la vista la de otra cuenta).

export default function TutorLayout() {
  const { session, isLoading } = useAuth();

  if (isLoading) return null;
  if (!session) return <Redirect href="/login" />;
  // Un chico no entra al área del tutor.
  if (session.user.userType !== 'ADULT') return <Redirect href="/" />;

  return (
    <AlertsProvider key={session.user.id}>
      <TutorTabs />
    </AlertsProvider>
  );
}

function TutorTabs() {
  const colorScheme = useColorScheme();
  const { unreadCount, hasMore } = useAlerts();

  return (
    <Tabs
      screenOptions={{
        headerShown: false,
        tabBarActiveTintColor: Colors[colorScheme ?? 'light'].tint,
        tabBarButton: HapticTab,
      }}
    >
      <Tabs.Screen
        name="index"
        options={{
          title: 'Supervisión',
          tabBarIcon: ({ color, size }) => <IconSymbol size={size} name="eye.fill" color={color} />,
        }}
      />
      <Tabs.Screen
        name="alerts"
        options={{
          title: 'Alertas',
          // Sin leer entre las cargadas; con más páginas, es un piso ("9+").
          tabBarBadge: unreadCount > 0 ? `${unreadCount}${hasMore ? '+' : ''}` : undefined,
          tabBarIcon: ({ color, size }) => <IconSymbol size={size} name="bell.fill" color={color} />,
        }}
      />
      <Tabs.Screen
        name="account"
        options={{
          title: 'Cuenta',
          tabBarIcon: ({ color, size }) => <IconSymbol size={size} name="person.crop.circle.fill" color={color} />,
        }}
      />
    </Tabs>
  );
}
