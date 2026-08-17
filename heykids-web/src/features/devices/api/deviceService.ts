import { apiClient } from '../../../shared/api/apiClient';
import type { Device } from '../types';

export const deviceService = {
  listForChild: (childId: string) => apiClient.get<Device[]>(`/devices?childId=${childId}`),

  revoke: (deviceId: string) => apiClient.patch<Device>(`/devices/${deviceId}`, { status: 'REVOKED' }),
};
