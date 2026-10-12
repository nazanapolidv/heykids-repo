import { useState } from 'react';
import { PageHeader } from '../../shared/components/PageHeader';
import { PreviewNotice } from '../../shared/components/PreviewNotice';
import { getChildDisplayName } from '../../shared/mocks/family';
import { MOCK_DEVICES } from './mockData';
import { DeviceRow } from './components/DeviceRow';
import type { Device } from './types';
import styles from './DevicesPage.module.scss';

// Gestión administrativa de dispositivos vinculados a cada hijo
// (ver/revocar dispositivos Mobile emparejados).
//
// Usa datos mock (ver mockData.ts) porque deviceService todavía no tiene
// un endpoint real contra el cual pegar (ver memoria project-backend-state).

export function DevicesPage() {
  const [devices, setDevices] = useState<Device[]>(MOCK_DEVICES);

  function revoke(id: string) {
    setDevices((prev) => prev.map((device) => (device.id === id ? { ...device, status: 'REVOKED' } : device)));
  }

  return (
    <div>
      <PageHeader title="Dispositivos" subtitle="Dispositivos Mobile vinculados a cada hijo." />
      <PreviewNotice pending="los dispositivos reales de tus hijos" />
      <div className={styles.list}>
        {devices.map((device) => (
          <DeviceRow
            key={device.id}
            device={device}
            childName={getChildDisplayName(device.ownerId)}
            onRevoke={revoke}
          />
        ))}
      </div>
    </div>
  );
}
