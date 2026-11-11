import { Redirect, Tabs } from 'expo-router';

import { useAuth } from '@/features/auth/context/AuthContext';
import { MessagingRealtimeProvider } from '@/features/messaging/realtime/MessagingRealtimeProvider';
import { HapticTab } from '@/shared/components/haptic-tab';
import { IconSymbol } from '@/shared/components/ui/icon-symbol';
import { Colors } from '@/shared/constants/theme';
import { useColorScheme } from '@/shared/hooks/use-color-scheme';

// Navegación del área autenticada del Hijo: Chats, Contactos, Perfil. Solo
// para cuentas CHILD; el tutor tiene su propia área en `tutor/`.

export default function ChildLayout() {
  const colorScheme = useColorScheme();
  const { session, isLoading } = useAuth();

  if (isLoading) return null;
  if (!session) return <Redirect href="/login" />;
  // Un tutor no entra al área del chico: va a la suya.
  if (session.user.userType !== 'CHILD') return <Redirect href="/tutor" />;

  return (
    <MessagingRealtimeProvider>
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
            title: 'Chats',
            tabBarIcon: ({ color, size }) => (
              <IconSymbol size={size} name="bubble.left.and.bubble.right.fill" color={color} />
            ),
          }}
        />
        <Tabs.Screen
          name="contacts"
          options={{
            title: 'Contactos',
            tabBarIcon: ({ color, size }) => <IconSymbol size={size} name="person.2.fill" color={color} />,
          }}
        />
        <Tabs.Screen
          name="profile"
          options={{
            title: 'Perfil',
            tabBarIcon: ({ color, size }) => (
              <IconSymbol size={size} name="person.crop.circle.fill" color={color} />
            ),
          }}
        />
      </Tabs>
    </MessagingRealtimeProvider>
  );
}
