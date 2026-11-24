import { render, screen, within } from '@testing-library/react';
import { describe, expect, it, vi } from 'vitest';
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

describe('AppDownload', () => {
  it('con link configurado ofrece descargar el APK desde ese link', () => {
    render(<AppDownload apkUrl="https://example.test/heykids.apk" />);

    const link = screen.getByRole('link', { name: /Descargar APK/ });
    expect(link.getAttribute('href')).toBe('https://example.test/heykids.apk');
    expect(link.hasAttribute('download')).toBe(true);
    expect(screen.getByText(/permiso para instalar apps/)).toBeTruthy();
  });

  it('sin link no ofrece una descarga rota: muestra «Próximamente» deshabilitado', () => {
    render(<AppDownload apkUrl={null} />);

    expect(screen.queryByRole('link', { name: /Descargar APK/ })).toBeNull();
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
