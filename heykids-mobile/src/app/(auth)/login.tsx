import { StyleSheet } from 'react-native';

import { ThemedText } from '@/shared/components/themed-text';
import { ThemedView } from '@/shared/components/themed-view';

// Placeholder de la pantalla de login infantil (PIN + dispositivo).
// Estructura de rutas únicamente — la implementación llega en el próximo paso.

export default function LoginScreen() {
  return (
    <ThemedView style={styles.container}>
      <ThemedText type="title">HeyKids!</ThemedText>
      <ThemedText>Login (PIN + dispositivo) — pendiente de implementar</ThemedText>
    </ThemedView>
  );
}

const styles = StyleSheet.create({
  container: {
    flex: 1,
    alignItems: 'center',
    justifyContent: 'center',
    gap: 8,
  },
});
