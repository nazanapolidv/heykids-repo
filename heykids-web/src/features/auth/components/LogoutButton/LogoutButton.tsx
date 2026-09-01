import { useNavigate } from 'react-router-dom';
import { LogOut } from 'lucide-react';
import { useAuth } from '../../context/AuthContext';
import styles from './LogoutButton.module.scss';

export function LogoutButton() {
  const { session, logout } = useAuth();
  const navigate = useNavigate();

  if (!session) return null;

  async function handleLogout() {
    await logout();
    navigate('/login');
  }

  return (
    <div className={styles.wrap}>
      <span className={styles.alias}>@{session.alias}</span>
      <button type="button" className={styles.button} onClick={handleLogout}>
        <LogOut size={16} />
        Cerrar sesión
      </button>
    </div>
  );
}

export default LogoutButton;
