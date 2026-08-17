export type RiskLevel = 'GREEN' | 'YELLOW' | 'RED';

export type AlertStatus = 'OPEN' | 'SEEN' | 'RESOLVED';

export interface Alert {
  id: string;
  childId: string;
  severity: Extract<RiskLevel, 'YELLOW' | 'RED'>;
  reasonCode: string;
  status: AlertStatus;
  createdAt: string;
}
