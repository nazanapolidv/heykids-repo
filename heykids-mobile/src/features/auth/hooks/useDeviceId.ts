import { randomUUID } from 'expo-crypto';
import { useEffect, useState } from 'react';

import { secureStorage } from '@/shared/storage/secureStorage';

// Identificador estable del dispositivo. Se genera una única vez por
// instalación y se persiste — pero es preparación para un futuro módulo
// Devices, TODAVÍA no participa del login de `accounts` (M1 solo pide
// alias + PIN). No enviar este valor al backend hasta que ese contrato exista.

const DEVICE_ID_KEY = 'heykids_device_id';

export function useDeviceId() {
  const [deviceId, setDeviceId] = useState<string | null>(null);

  useEffect(() => {
    let cancelled = false;

    async function resolveDeviceId() {
      const existing = await secureStorage.getItem(DEVICE_ID_KEY);
      if (existing) {
        if (!cancelled) setDeviceId(existing);
        return;
      }

      const generated = randomUUID();
      await secureStorage.setItem(DEVICE_ID_KEY, generated);
      if (!cancelled) setDeviceId(generated);
    }

    resolveDeviceId();

    return () => {
      cancelled = true;
    };
  }, []);

  return deviceId;
}
