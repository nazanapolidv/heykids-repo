import * as SecureStore from 'expo-secure-store';
import { Platform } from 'react-native';

// Envoltorio fino sobre expo-secure-store (Keychain/Keystore encriptado).
// Se usa para datos sensibles de sesión: token de auth, id de dispositivo.
//
// En web, expo-secure-store no funciona de forma confiable en este entorno
// (getValueWithKeyAsync no existe en tiempo de ejecución pese a declarar
// soporte web) — como Mobile es nativo (iOS/Android) y web solo se usa acá
// para previsualizar en desarrollo, se cae a localStorage en ese caso.

const isWeb = Platform.OS === 'web';

export const secureStorage = {
  getItem: (key: string): Promise<string | null> => {
    if (isWeb) return Promise.resolve(localStorage.getItem(key));
    return SecureStore.getItemAsync(key);
  },
  setItem: (key: string, value: string): Promise<void> => {
    if (isWeb) {
      localStorage.setItem(key, value);
      return Promise.resolve();
    }
    return SecureStore.setItemAsync(key, value);
  },
  deleteItem: (key: string): Promise<void> => {
    if (isWeb) {
      localStorage.removeItem(key);
      return Promise.resolve();
    }
    return SecureStore.deleteItemAsync(key);
  },
};
