import { apiClient } from '../../../shared/api/apiClient';
import type { SupervisionSetting, SupervisionLevel } from '../types';

export const supervisionService = {
  getForChild: (childId: string) => apiClient.get<SupervisionSetting>(`/supervision/${childId}`),

  setLevel: (childId: string, level: SupervisionLevel) =>
    apiClient.patch<SupervisionSetting>(`/supervision/${childId}`, { level }),
};
