import { useState } from 'react';
import { PageHeader } from '../../shared/components/PageHeader';
import { PreviewNotice } from '../../shared/components/PreviewNotice';
import { MOCK_CHILDREN_PROFILES } from '../../shared/mocks/family';
import { MOCK_SUPERVISION_SETTINGS } from './mockData';
import { SupervisionLevelCard } from './components/SupervisionLevelCard';
import type { SupervisionLevel, SupervisionSetting } from './types';
import styles from './SupervisionPage.module.scss';

// Gestión de niveles de supervisión (FULL / MODERATE / EXCEPTIONS) por hijo.
// Responsabilidad central del Centro de Control Parental.
//
// Usa datos mock (ver mockData.ts) porque supervisionService todavía no
// tiene un endpoint real contra el cual pegar (ver memoria
// project-backend-state). El cambio de nivel solo actualiza estado local.

export function SupervisionPage() {
  const [settings, setSettings] = useState<SupervisionSetting[]>(MOCK_SUPERVISION_SETTINGS);

  function handleChange(childId: string, level: SupervisionLevel) {
    setSettings((prev) => prev.map((setting) => (setting.childId === childId ? { ...setting, level } : setting)));
  }

  return (
    <div>
      <PageHeader title="Supervisión" subtitle="Elegí el nivel de supervisión para cada hijo." />
      <PreviewNotice pending="la supervisión real del servidor" />
      <div className={styles.list}>
        {MOCK_CHILDREN_PROFILES.map((child) => {
          const setting = settings.find((item) => item.childId === child.userId);
          if (!setting) return null;
          return (
            <SupervisionLevelCard
              key={child.userId}
              childName={child.displayName}
              level={setting.level}
              onChange={(level) => handleChange(child.userId, level)}
            />
          );
        })}
      </div>
    </div>
  );
}
