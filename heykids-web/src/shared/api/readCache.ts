// Caché de lecturas de corta vida, en memoria. Sirve para dos cosas:
//
// - deduplicar: varias pantallas (o el doble efecto de StrictMode) que piden
//   lo mismo a la vez comparten un solo request, porque se guarda la promesa;
// - no repetir lecturas al navegar entre pantallas que muestran lo mismo
//   (Resumen y Contactos), para no agotar el límite del backend (60 lecturas
//   de contactos por minuto por usuario).
//
// Las escrituras tienen que llamar a clearReadCache() para que la próxima
// lectura vea el cambio. Un fallo no se guarda. Cambiar de sesión (login,
// logout) también la vacía — ver setAccessToken en apiClient.

const READ_CACHE_TTL_MS = 30_000;

interface CacheEntry {
  expiresAt: number;
  promise: Promise<unknown>;
}

const cache = new Map<string, CacheEntry>();

export function cachedRead<T>(key: string, load: () => Promise<T>): Promise<T> {
  const hit = cache.get(key);
  if (hit && hit.expiresAt > Date.now()) return hit.promise as Promise<T>;

  const promise = load();
  cache.set(key, { expiresAt: Date.now() + READ_CACHE_TTL_MS, promise });
  promise.catch(() => {
    if (cache.get(key)?.promise === promise) cache.delete(key);
  });
  return promise;
}

export function clearReadCache(): void {
  cache.clear();
}
