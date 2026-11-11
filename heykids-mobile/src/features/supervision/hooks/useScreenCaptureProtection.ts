import { useFocusEffect } from 'expo-router';
import { allowScreenCaptureAsync, preventScreenCaptureAsync } from 'expo-screen-capture';
import { useCallback } from 'react';
import { Platform } from 'react-native';

// Clave propia: si otra pantalla también bloqueara capturas, cada una libera
// solo la suya (expo-screen-capture recién las habilita cuando no queda ninguna).
const CAPTURE_KEY = 'supervision';

// Protección de la pantalla de Supervisión en Android (M8): mientras la pantalla
// está enfocada, la ventana lleva FLAG_SECURE. Android entonces bloquea capturas
// y grabaciones, y muestra la vista previa en blanco en el selector de apps.
// El hilo supervisado se abre en un Modal, que en Android es otra ventana: React
// Native le copia FLAG_SECURE de la actividad al crearlo, así que queda cubierto
// porque se abre siempre con la pantalla ya enfocada.
//
// Solo Android: es lo acordado con Nico (FLAG_SECURE). En iOS la vista previa
// del selector de apps ya la tapa PrivacyCover; en el navegador no hay
// equivalente. Si la protección falla, la pantalla sigue funcionando (es una
// capa extra, no reemplaza no guardar el texto descifrado).
export function useScreenCaptureProtection() {
  useFocusEffect(
    useCallback(() => {
      if (Platform.OS !== 'android') return undefined;
      preventScreenCaptureAsync(CAPTURE_KEY).catch(() => {});
      return () => {
        allowScreenCaptureAsync(CAPTURE_KEY).catch(() => {});
      };
    }, []),
  );
}
