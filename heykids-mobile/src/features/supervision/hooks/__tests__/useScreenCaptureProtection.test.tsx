import React from 'react';
import { Platform } from 'react-native';
import { act, create, type ReactTestRenderer } from 'react-test-renderer';

import { useScreenCaptureProtection } from '../useScreenCaptureProtection';

// Navegación de mentira: la prueba decide cuándo la pantalla gana o pierde el
// foco (como al cambiar de pestaña), igual que hace expo-router.
let focusEffect: (() => void | (() => void)) | null = null;
let cleanup: void | (() => void);

jest.mock('expo-router', () => ({
  useFocusEffect: (effect: () => void | (() => void)) => {
    focusEffect = effect;
  },
}));

jest.mock('expo-screen-capture', () => ({
  preventScreenCaptureAsync: jest.fn(async () => {}),
  allowScreenCaptureAsync: jest.fn(async () => {}),
}));

const screenCapture = jest.requireMock('expo-screen-capture') as {
  preventScreenCaptureAsync: jest.Mock;
  allowScreenCaptureAsync: jest.Mock;
};

function focus() {
  cleanup = focusEffect?.();
}

function blur() {
  if (typeof cleanup === 'function') cleanup();
  cleanup = undefined;
}

function Screen() {
  useScreenCaptureProtection();
  return null;
}

const originalOS = Platform.OS;
let renderer: ReactTestRenderer | null = null;

function setOS(os: typeof Platform.OS) {
  Object.defineProperty(Platform, 'OS', { configurable: true, get: () => os });
}

beforeEach(() => {
  focusEffect = null;
  cleanup = undefined;
});

afterEach(() => {
  act(() => renderer?.unmount());
  renderer = null;
  setOS(originalOS);
});

async function mount() {
  await act(async () => {
    renderer = create(<Screen />);
  });
}

describe('useScreenCaptureProtection', () => {
  it('en Android pone FLAG_SECURE al enfocar y lo saca al perder el foco', async () => {
    setOS('android');
    await mount();

    focus();
    expect(screenCapture.preventScreenCaptureAsync).toHaveBeenCalledWith('supervision');
    expect(screenCapture.allowScreenCaptureAsync).not.toHaveBeenCalled();

    blur();
    expect(screenCapture.allowScreenCaptureAsync).toHaveBeenCalledWith('supervision');
  });

  it('vuelve a proteger cuando la pantalla recupera el foco', async () => {
    setOS('android');
    await mount();

    focus();
    blur();
    focus();
    expect(screenCapture.preventScreenCaptureAsync).toHaveBeenCalledTimes(2);
    expect(screenCapture.allowScreenCaptureAsync).toHaveBeenCalledTimes(1);
  });

  it.each(['ios', 'web'] as const)('en %s no toca la captura de pantalla', async (os) => {
    setOS(os);
    await mount();

    focus();
    blur();
    expect(screenCapture.preventScreenCaptureAsync).not.toHaveBeenCalled();
    expect(screenCapture.allowScreenCaptureAsync).not.toHaveBeenCalled();
  });

  it('si el módulo nativo falla, la pantalla sigue sin romperse', async () => {
    setOS('android');
    screenCapture.preventScreenCaptureAsync.mockRejectedValueOnce(new Error('sin actividad'));
    screenCapture.allowScreenCaptureAsync.mockRejectedValueOnce(new Error('sin actividad'));
    await mount();

    await act(async () => {
      focus();
    });
    await act(async () => {
      blur();
    });
    expect(screenCapture.allowScreenCaptureAsync).toHaveBeenCalledWith('supervision');
  });
});
