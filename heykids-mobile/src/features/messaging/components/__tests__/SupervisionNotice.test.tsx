import React from 'react';
import { act, create, type ReactTestRenderer } from 'react-test-renderer';

import { SupervisionNotice } from '../SupervisionNotice';

jest.mock('@/shared/components/ui/icon-symbol', () => ({ IconSymbol: () => null }));
jest.mock('@/shared/hooks/use-theme-color', () => ({ useThemeColor: () => '#000000' }));

async function render(element: React.ReactElement): Promise<ReactTestRenderer> {
  let renderer!: ReactTestRenderer;
  await act(async () => {
    renderer = create(element);
  });
  return renderer;
}

function textOf(renderer: ReactTestRenderer): string {
  const texts = renderer.root.findAll((node) => (node.type as unknown) === 'Text');
  return texts.map((node) => node.children.join('')).join(' ');
}

const buttons = (renderer: ReactTestRenderer) =>
  renderer.root.findAll((node) => node.props.accessibilityRole === 'button' && typeof node.props.onPress === 'function');

describe('SupervisionNotice', () => {
  it('le dice al chico que sus tutores leen los chats con amigos y con cada tutor', async () => {
    const text = textOf(await render(<SupervisionNotice />));

    expect(text).toContain('Tus tutores pueden leer tus chats');
    expect(text).toContain('con tus amigos');
    expect(text).toContain('con cada tutor');
  });

  it('la versión fija (Perfil) no tiene botón para cerrarla', async () => {
    const renderer = await render(<SupervisionNotice />);

    expect(buttons(renderer)).toHaveLength(0);
    expect(textOf(renderer)).not.toContain('Perfil');
  });

  it('la de la primera vez avisa que queda en Perfil y se cierra con «Entendido»', async () => {
    const onDismiss = jest.fn();
    const renderer = await render(<SupervisionNotice onDismiss={onDismiss} />);

    expect(textOf(renderer)).toContain('Lo podés volver a ver en Perfil');
    expect(textOf(renderer)).toContain('Entendido');
    await act(async () => buttons(renderer)[0].props.onPress());
    expect(onDismiss).toHaveBeenCalledTimes(1);
  });
});
