import { afterEach, describe, expect, it } from 'vitest';
import { cleanup, fireEvent, render, screen, within } from '@testing-library/react';
import { Pricing } from './Pricing';
import { POST_MVP_FEATURES } from './postMvpFeatures';
import { Hero } from '../Hero';

afterEach(cleanup);

describe('Pricing: Obtener Premium', () => {
  it('abre un modal con todas las funciones que quedaron fuera del MVP', () => {
    render(<Pricing />);
    expect(screen.queryByRole('dialog')).toBeNull();
    fireEvent.click(screen.getByRole('button', { name: 'Obtener Premium' }));
    const dialog = screen.getByRole('dialog', { name: 'Lo que trae Premium' });
    expect(within(dialog).getAllByRole('listitem')).toHaveLength(POST_MVP_FEATURES.length);
    expect(within(dialog).getByText('Premium todavía no se puede contratar.')).toBeTruthy();
  });

  it.each([
    ['el botón Entendido', () => fireEvent.click(screen.getByRole('button', { name: 'Entendido' }))],
    ['la X', () => fireEvent.click(screen.getByRole('button', { name: 'Cerrar' }))],
    ['Escape', () => fireEvent.keyDown(document, { key: 'Escape' })],
  ])('se cierra con %s', (_label, close) => {
    render(<Pricing />);
    fireEvent.click(screen.getByRole('button', { name: 'Obtener Premium' }));
    close();
    expect(screen.queryByRole('dialog')).toBeNull();
  });

  it('bloquea el scroll de la página mientras está abierto y lo restaura al cerrar', () => {
    render(<Pricing />);
    fireEvent.click(screen.getByRole('button', { name: 'Obtener Premium' }));
    expect(document.body.style.overflow).toBe('hidden');
    fireEvent.click(screen.getByRole('button', { name: 'Entendido' }));
    expect(document.body.style.overflow).toBe('');
  });
});

describe('Hero', () => {
  it('"Demo gratis" lleva a Contacto y "Ver funciones" a la sección siguiente', () => {
    render(<Hero />);
    expect(screen.getByRole('link', { name: 'Demo gratis' }).getAttribute('href')).toBe('#contacto');
    expect(screen.getByRole('link', { name: 'Ver funciones' }).getAttribute('href')).toBe('#funciones');
  });
});
