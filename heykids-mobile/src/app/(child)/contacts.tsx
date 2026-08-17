import { StyleSheet } from 'react-native';

import { ThemedText } from '@/shared/components/themed-text';
import { ThemedView } from '@/shared/components/themed-view';

// Placeholder: contactos, solicitudes pendientes, búsqueda por alias/QR
// (módulo `contacts`).

export default function ContactsScreen() {
  return (
    <ThemedView style={styles.container}>
      <ThemedText type="title">Contactos</ThemedText>
      <ThemedText>Contactos y solicitudes — pendiente de implementar</ThemedText>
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
