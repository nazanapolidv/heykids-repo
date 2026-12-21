import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest';
import { APK_PASSWORD_COOKIE, checkApkPassword, sha256Hex } from './apkDownload';

const fetchMock = vi.fn();
let cookieWrites: string[] = [];

beforeEach(() => {
  cookieWrites = [];
  Object.defineProperty(document, 'cookie', {
    configurable: true,
    get: () => '',
    set: (value: string) => cookieWrites.push(value),
  });
  vi.stubGlobal('fetch', fetchMock);
  fetchMock.mockReset();
});

afterEach(() => {
  delete (document as unknown as Record<string, unknown>).cookie;
  vi.unstubAllGlobals();
});

// Calculados aparte (equivalen a `printf '%s' '<texto>' | sha256sum`).
const KNOWN_HASHES: Record<string, string> = {
  abc: 'ba7816bf8f01cfea414140de5dae2223b00361a396177a9cb410ff61f20015ad',
  'Clave con espacios!': 'a20da7b0e5aac8aa4a6cbc8917814aefb314d20967eaff3be82b1d005227e5e0',
  'ñandú-2026#': '17f85b93c8fd98e82041fa2d3fd7d8ed89df0618b9e0e669d1a0891c60ae4809',
  'mi clave!': '8aa690351b500fce8bcc189e0b8d0067ad8f4b8541381f7176c2a764d11f8cfe',
};
const hashOf = (text: string) => KNOWN_HASHES[text];

describe('sha256Hex', () => {
  it('da el mismo hash que `sha256sum` en el servidor, también con símbolos, espacios y acentos', async () => {
    for (const text of ['abc', 'Clave con espacios!', 'ñandú-2026#', 'mi clave!']) {
      expect(await sha256Hex(text)).toBe(hashOf(text));
    }
  });
});

describe('checkApkPassword', () => {
  it('manda el hash (nunca la contraseña) en una cookie corta solo para el APK, y pregunta con HEAD', async () => {
    fetchMock.mockResolvedValue(new Response(null, { status: 200 }));

    expect(await checkApkPassword('/descargas/heykids.apk', 'mi clave!')).toBe('ok');

    expect(cookieWrites).toHaveLength(1);
    const cookie = cookieWrites[0];
    expect(cookie.startsWith(`${APK_PASSWORD_COOKIE}=${hashOf('mi clave!')};`)).toBe(true);
    expect(cookie).not.toContain('mi clave');
    expect(cookie).toContain('Path=/descargas/heykids.apk');
    expect(cookie).toContain('Max-Age=120');
    expect(cookie).toContain('SameSite=Strict');
    expect(fetchMock).toHaveBeenCalledWith('/descargas/heykids.apk', expect.objectContaining({ method: 'HEAD' }));
  });

  it.each([
    [404, 'wrong-password'],
    [403, 'wrong-password'],
    [429, 'too-many-attempts'],
    [500, 'unavailable'],
  ] as const)('con %i responde %s y borra la cookie', async (status, expected) => {
    fetchMock.mockResolvedValue(new Response(null, { status }));

    expect(await checkApkPassword('/descargas/heykids.apk', 'otra')).toBe(expected);

    expect(cookieWrites).toHaveLength(2);
    expect(cookieWrites[1]).toContain('Max-Age=0');
  });

  it('sin conexión responde unavailable y borra la cookie', async () => {
    fetchMock.mockRejectedValue(new TypeError('Failed to fetch'));

    expect(await checkApkPassword('/descargas/heykids.apk', 'otra')).toBe('unavailable');
    expect(cookieWrites[1]).toContain('Max-Age=0');
  });
});
