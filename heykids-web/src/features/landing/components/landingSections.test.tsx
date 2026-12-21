import { fireEvent, render, screen, within } from '@testing-library/react';
import { describe, expect, it, vi } from 'vitest';
import { checkApkPassword } from '../apkDownload';
import { AboutUs } from './AboutUs';
import { AppDownload } from './AppDownload';
import { Contact } from './Contact';
import { CONTACT_REASONS } from '../data';

const aboutData = vi.hoisted(() => ({
  aboutUs: {
    institution: null as string | null,
    team: [] as { name: string | null; role: string | null }[],
  },
}));
vi.mock('../data', async (importOriginal) => ({ ...(await importOriginal<object>()), ...aboutData }));
vi.mock('../apkDownload', () => ({ checkApkPassword: vi.fn() }));

describe('AppDownload', () => {
  const APK = '/descargas/heykids.apk';

  it('el botón se ve igual y al tocarlo pide la contraseña de descarga (sin bajar nada todavía)', () => {
    const startDownload = vi.fn();
    render(<AppDownload apkUrl={APK} startDownload={startDownload} />);

    const button = screen.getByRole('button', { name: /Descargar APK/ });
    expect(screen.queryByLabelText('Contraseña de descarga')).toBeNull();

    fireEvent.click(button);

    expect(button.getAttribute('aria-expanded')).toBe('true');
    expect(screen.getByLabelText('Contraseña de descarga').getAttribute('type')).toBe('password');
    expect(startDownload).not.toHaveBeenCalled();
    expect(screen.getByText(/pide una contraseña/)).toBeTruthy();
    expect(screen.getByText(/permiso para instalar apps/)).toBeTruthy();
  });

  it('con la contraseña correcta arranca la descarga del APK', async () => {
    vi.mocked(checkApkPassword).mockResolvedValue('ok');
    const startDownload = vi.fn();
    render(<AppDownload apkUrl={APK} startDownload={startDownload} />);

    fireEvent.click(screen.getByRole('button', { name: /Descargar APK/ }));
    fireEvent.change(screen.getByLabelText('Contraseña de descarga'), { target: { value: 'la clave' } });
    fireEvent.click(screen.getByRole('button', { name: 'Descargar' }));

    expect(await screen.findByRole('status')).toBeTruthy();
    expect(checkApkPassword).toHaveBeenCalledWith(APK, 'la clave');
    expect(startDownload).toHaveBeenCalledWith(APK);
  });

  it.each([
    ['wrong-password', 'La contraseña no es correcta.'],
    ['too-many-attempts', /Esperá un minuto/],
    ['unavailable', /No pudimos iniciar la descarga/],
  ] as const)('si el servidor responde %s, lo dice y no descarga', async (result, message) => {
    vi.mocked(checkApkPassword).mockResolvedValue(result);
    const startDownload = vi.fn();
    render(<AppDownload apkUrl={APK} startDownload={startDownload} />);

    fireEvent.click(screen.getByRole('button', { name: /Descargar APK/ }));
    fireEvent.change(screen.getByLabelText('Contraseña de descarga'), { target: { value: 'mal' } });
    fireEvent.click(screen.getByRole('button', { name: 'Descargar' }));

    expect((await screen.findByRole('alert')).textContent).toMatch(message);
    expect(startDownload).not.toHaveBeenCalled();
  });

  it('sin contraseña escrita no deja enviar', () => {
    render(<AppDownload apkUrl={APK} startDownload={vi.fn()} />);

    fireEvent.click(screen.getByRole('button', { name: /Descargar APK/ }));

    expect((screen.getByRole('button', { name: 'Descargar' }) as HTMLButtonElement).disabled).toBe(true);
  });

  it('sin link no ofrece una descarga rota: muestra «Próximamente» deshabilitado', () => {
    render(<AppDownload apkUrl={null} />);

    expect(screen.queryByRole('button', { name: /Descargar APK/ })).toBeNull();
    const button = screen.getByRole('button', { name: 'Próximamente' }) as HTMLButtonElement;
    expect(button.disabled).toBe(true);
  });

  it('es el destino del menú «Descargar»', () => {
    const { container } = render(<AppDownload apkUrl={null} />);

    expect(container.querySelector('section#descargar')).not.toBeNull();
  });
});

describe('AboutUs', () => {
  it('mientras faltan los datos los marca «a completar» en vez de inventarlos', () => {
    aboutData.aboutUs.institution = null;
    aboutData.aboutUs.team = [{ name: null, role: null }];
    const { container } = render(<AboutUs />);

    expect(container.querySelector('section#quienes-somos')).not.toBeNull();
    expect(screen.getByText('carrera y universidad (a completar)')).toBeTruthy();
    expect(screen.getByText('Nombre (a completar)')).toBeTruthy();
    expect(screen.getByText('Rol en el proyecto (a completar)')).toBeTruthy();
  });

  it('con los datos cargados los muestra y ya no hay nada «a completar»', () => {
    aboutData.aboutUs.institution = 'Ingeniería en Sistemas — Universidad X';
    aboutData.aboutUs.team = [{ name: 'Ada Lovelace', role: 'Backend' }];
    render(<AboutUs />);

    expect(screen.getByText(/Ingeniería en Sistemas — Universidad X/)).toBeTruthy();
    const member = screen.getByRole('listitem');
    expect(within(member).getByText('Ada Lovelace')).toBeTruthy();
    expect(within(member).getByText('Backend')).toBeTruthy();
    expect(screen.queryByText(/a completar/)).toBeNull();
  });
});

describe('Contact', () => {
  it('sin endpoint en el backend, avisa que no está habilitado y no deja enviar', () => {
    const { container } = render(<Contact />);

    expect(container.querySelector('section#contacto')).not.toBeNull();
    expect(screen.getByRole('note').textContent).toContain('todavía no está habilitado');
    const submit = screen.getByRole('button', { name: /Enviar mensaje/ });
    expect(submit.closest('fieldset')?.disabled).toBe(true);
  });

  it('tiene los campos y los motivos de contacto', () => {
    render(<Contact />);

    expect(screen.getByLabelText('Nombre')).toBeTruthy();
    expect(screen.getByLabelText('Email')).toBeTruthy();
    expect(screen.getByLabelText('Mensaje')).toBeTruthy();
    const options = within(screen.getByLabelText('Motivo')).getAllByRole('option');
    expect(options.map((o) => o.textContent)).toEqual(CONTACT_REASONS);
  });
});
