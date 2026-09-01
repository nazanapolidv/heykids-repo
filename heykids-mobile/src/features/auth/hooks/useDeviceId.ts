import { randomUUID } from 'expo-crypto';
import { useEffect, useState } from 'react';

import { secureStorage } from '@/shared/storage/secureStorage';

// Identificador estable del dispositivo (Manifiesto §16 / v1.docx §14:
// login infantil = PIN + dispositivo asociado). Se genera una única vez por
// instalación y se persiste — es lo que el backend usa para reconocer "este
// es el dispositivo que el tutor asoció al menor".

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
