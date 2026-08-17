export type DevicePlatform = 'IOS' | 'ANDROID' | 'WEB';

export type DeviceStatus = 'ACTIVE' | 'REVOKED';

export interface Device {
  id: string;
  ownerId: string; // userId del hijo o tutor dueño del dispositivo
  platform: DevicePlatform;
  label: string; // ej: "iPhone de Tomi"
  status: DeviceStatus;
  lastSeenAt?: string;
  pairedAt: string;
}
