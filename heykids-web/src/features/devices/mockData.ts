import type { Device } from './types';

export const MOCK_DEVICES: Device[] = [
  {
    id: 'device-1',
    ownerId: 'child-1',
    platform: 'ANDROID',
    label: 'Tablet de Tomás',
    status: 'ACTIVE',
    lastSeenAt: '2026-08-30T09:00:00Z',
    pairedAt: '2026-06-01T12:00:00Z',
  },
  {
    id: 'device-2',
    ownerId: 'child-2',
    platform: 'IOS',
    label: 'iPhone de Sofía',
    status: 'ACTIVE',
    lastSeenAt: '2026-08-29T21:15:00Z',
    pairedAt: '2026-06-15T09:00:00Z',
  },
];
