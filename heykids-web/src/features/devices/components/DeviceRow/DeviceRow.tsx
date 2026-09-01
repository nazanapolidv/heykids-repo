import { Smartphone, Tablet, Monitor } from 'lucide-react';
import type { Device } from '../../types';
import styles from './DeviceRow.module.scss';

const PLATFORM_ICON = {
  IOS: Smartphone,
  ANDROID: Tablet,
  WEB: Monitor,
};

const PLATFORM_LABEL = {
  IOS: 'iOS',
  ANDROID: 'Android',
  WEB: 'Web',
};

interface DeviceRowProps {
  device: Device;
  childName: string;
  onRevoke: (id: string) => void;
}

export function DeviceRow({ device, childName, onRevoke }: DeviceRowProps) {
  const Icon = PLATFORM_ICON[device.platform];
  const lastSeen = device.lastSeenAt
    ? new Date(device.lastSeenAt).toLocaleString('es-AR', {
        day: '2-digit',
        month: '2-digit',
        hour: '2-digit',
        minute: '2-digit',
      })
    : 'Sin actividad registrada';

  return (
    <div className={styles.row}>
      <div className={styles.info}>
        <span className={styles.iconWrap}>
          <Icon size={18} />
        </span>
        <div>
          <div className={styles.label}>{device.label}</div>
          <div className={styles.meta}>
            {childName} · {PLATFORM_LABEL[device.platform]} · Última actividad: {lastSeen}
          </div>
        </div>
      </div>
      <div className={styles.status}>
        <span className={device.status === 'ACTIVE' ? styles.statusActive : styles.statusRevoked}>
          {device.status === 'ACTIVE' ? 'Activo' : 'Revocado'}
        </span>
        {device.status === 'ACTIVE' && (
          <button type="button" className={styles.revokeButton} onClick={() => onRevoke(device.id)}>
            Revocar
          </button>
        )}
      </div>
    </div>
  );
}
