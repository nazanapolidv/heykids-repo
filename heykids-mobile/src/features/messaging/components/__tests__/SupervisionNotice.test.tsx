import React from 'react';
import { act, create } from 'react-test-renderer';

import { SupervisionNotice } from '../SupervisionNotice';

jest.mock('@/shared/components/ui/icon-symbol', () => ({ IconSymbol: () => null }));
jest.mock('@/shared/hooks/use-theme-color', () => ({ useThemeColor: () => '#000000' }));

async function textOf(element: React.ReactElement): Promise<string> {
  let renderer!: ReturnType<typeof create>;
  await act(async () => {
    renderer = create(element);
  });
  const texts = renderer.root.findAll((node) => (node.type as unknown) === 'Text');
  return texts.map((node) => node.children.join('')).join(' ');
}

describe('SupervisionNotice', () => {
  it('en la lista de chats le dice al chico que sus tutores leen los chats con amigos y con cada tutor', async () => {
    const text = await textOf(<SupervisionNotice />);

    expect(text).toContain('Tus tutores pueden leer tus chats');
    expect(text).toContain('con tus amigos');
    expect(text).toContain('con cada tutor');
  });

  it('dentro de una conversación muestra la versión corta sobre ese chat', async () => {
    const text = await textOf(<SupervisionNotice variant="chat" />);

    expect(text).toBe('Tus tutores pueden leer este chat.');
  });
});
