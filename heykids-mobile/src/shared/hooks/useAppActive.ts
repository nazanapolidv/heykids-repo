import { useEffect, useRef, useState } from 'react';
import { AppState, type AppStateStatus } from 'react-native';

// Si la app está en primer plano. Sirve para dos cosas:
// - tapar contenido sensible apenas la app deja de estar activa (iOS saca la
//   captura del selector de apps en 'inactive');
// - volver a validar con el servidor al regresar (`onBecameActive`): mientras
//   tanto pudo perderse una tutela o llegar algo nuevo.
// Solo 'inactive' y 'background' cuentan como fuera de primer plano: al abrir
// la app el estado puede llegar como 'unknown' o vacío, y eso no debe tapar
// la pantalla.
function isForeground(state: AppStateStatus | null | undefined): boolean {
  return state !== 'inactive' && state !== 'background';
}

export function useAppActive(onBecameActive?: () => void): boolean {
  const [isActive, setIsActive] = useState(() => isForeground(AppState.currentState));
  const callbackRef = useRef(onBecameActive);

  useEffect(() => {
    callbackRef.current = onBecameActive;
  }, [onBecameActive]);

  useEffect(() => {
    let wasForeground = isForeground(AppState.currentState);
    const subscription = AppState.addEventListener('change', (next) => {
      const foreground = isForeground(next);
      setIsActive(foreground);
      if (foreground && !wasForeground) callbackRef.current?.();
      wasForeground = foreground;
    });
    return () => subscription.remove();
  }, []);

  return isActive;
}
