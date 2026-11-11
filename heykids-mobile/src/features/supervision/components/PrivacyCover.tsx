import { StyleSheet, View } from 'react-native';

import { Wordmark } from '@/shared/components/Wordmark';
import { useThemeColor } from '@/shared/hooks/use-theme-color';

// Tapa el contenido supervisado mientras la app no está en primer plano, para
// que no quede a la vista en el selector de apps (M8 §7: proteger previews y
// exposición en segundo plano). En iOS la captura se toma al pasar a
// 'inactive', que es cuando esto ya se muestra. En Android depende de cuándo
// el sistema tome la captura: es una protección de mejor esfuerzo.
export function PrivacyCover() {
  const background = useThemeColor({}, 'background');

  return (
    <View style={[StyleSheet.absoluteFill, styles.cover, { backgroundColor: background }]} pointerEvents="none">
      <Wordmark size={36} />
    </View>
  );
}

const styles = StyleSheet.create({
  cover: {
    alignItems: 'center',
    justifyContent: 'center',
    zIndex: 10,
  },
});
