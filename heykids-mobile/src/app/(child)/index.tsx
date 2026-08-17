import { StyleSheet } from 'react-native';

import { ThemedText } from '@/shared/components/themed-text';
import { ThemedView } from '@/shared/components/themed-view';

// Placeholder: lista de conversaciones (módulo `messaging`).

export default function ChatsScreen() {
  return (
    <ThemedView style={styles.container}>
      <ThemedText type="title">Chats</ThemedText>
      <ThemedText>Lista de conversaciones — pendiente de implementar</ThemedText>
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
