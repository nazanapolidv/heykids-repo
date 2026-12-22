// Contraseña de descarga del APK. La protección real está en el nginx del
// servidor, no acá: este código solo le pasa al servidor lo que escribió la
// persona, y la contraseña nunca está en el repositorio.
//
// Cómo viaja: el navegador calcula el SHA-256 de la contraseña y lo deja en una
// cookie de vida corta que solo se manda al pedir el APK. nginx compara ese hash
// con el que tiene guardado: así no hay problemas con símbolos o espacios, el
// servidor no guarda la contraseña en texto plano y no queda en la URL ni en el
// historial. Con hash incorrecto nginx responde 404 (o 403) y con demasiados
// intentos, 429.
//
// No pasa por `apiClient`: el APK es un archivo estático del sitio, no la API.
// Por eso el link tiene que estar en el mismo sitio (p. ej. /descargas/heykids.apk).

export const APK_PASSWORD_COOKIE = 'heykids_apk';
const COOKIE_MAX_AGE_SECONDS = 120;

export type ApkPasswordCheck = 'ok' | 'wrong-password' | 'too-many-attempts' | 'unavailable';

export async function sha256Hex(text: string): Promise<string> {
  const digest = await crypto.subtle.digest('SHA-256', new TextEncoder().encode(text));
  return Array.from(new Uint8Array(digest), (byte) => byte.toString(16).padStart(2, '0')).join('');
}

function writeCookie(value: string, path: string, maxAgeSeconds: number) {
  const secure = window.location.protocol === 'https:' ? '; Secure' : '';
  document.cookie = `${APK_PASSWORD_COOKIE}=${value}; Path=${path}; Max-Age=${maxAgeSeconds}; SameSite=Strict${secure}`;
}

// Deja lista la cookie y le pregunta al servidor (HEAD, sin bajar el archivo) si
// la contraseña sirve. Con 'ok' la cookie queda puesta para la descarga real.
export async function checkApkPassword(apkUrl: string, password: string): Promise<ApkPasswordCheck> {
  const path = new URL(apkUrl, window.location.href).pathname;
  writeCookie(await sha256Hex(password), path, COOKIE_MAX_AGE_SECONDS);

  let response: Response;
  try {
    response = await fetch(apkUrl, { method: 'HEAD', cache: 'no-store', credentials: 'same-origin' });
  } catch {
    writeCookie('', path, 0);
    return 'unavailable';
  }

  if (response.ok) return 'ok';
  writeCookie('', path, 0);
  if (response.status === 403 || response.status === 404) return 'wrong-password';
  if (response.status === 429) return 'too-many-attempts';
  return 'unavailable';
}
