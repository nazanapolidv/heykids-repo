import type { ReactNode } from 'react';
import { AuthHeader } from '../AuthHeader';
import { AuthBrandPanel } from '../AuthBrandPanel';
import styles from './AuthLayout.module.scss';

interface AuthLayoutProps {
  children: ReactNode;
  brandTitle?: ReactNode;
  brandDescription?: string;
}

export function AuthLayout({ children, brandTitle, brandDescription }: AuthLayoutProps) {
  return (
    <div className={styles.page}>
      <AuthHeader />
      <section className={styles.grid}>
        <AuthBrandPanel title={brandTitle} description={brandDescription} />
        {children}
      </section>
    </div>
  );
}
