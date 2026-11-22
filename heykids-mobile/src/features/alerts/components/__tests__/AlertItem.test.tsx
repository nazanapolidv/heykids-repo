import React from 'react';
import { act, create, type ReactTestRenderer } from 'react-test-renderer';

import type { AlertSummary } from '../../types';
import { AlertItem } from '../AlertItem';

jest.mock('@/shared/components/ui/icon-symbol', () => ({ IconSymbol: () => null }));
jest.mock('@/shared/hooks/use-theme-color', () => ({ useThemeColor: () => '#000000' }));

function alert(readAt: string | null): AlertSummary {
  return {
    alertId: 'alert-1',
    subjectChildId: 'kid-7',
    conversationId: 'conv-9',
    eventAt: '2026-11-12T03:17:00Z',
    grantedAt: '2026-11-12T03:17:01Z',
    readAt,
  };
}

async function render(element: React.ReactElement): Promise<ReactTestRenderer> {
  let renderer!: ReactTestRenderer;
  await act(async () => {
    renderer = create(element);
  });
  return renderer;
}

function buttonsOf(renderer: ReactTestRenderer) {
  return renderer.root.findAll(
    (node) => node.props.accessibilityRole === 'button' && typeof node.props.onPress === 'function' && typeof node.type !== 'string'
  );
}

function labelOf(node: ReturnType<typeof buttonsOf>[number]): string {
  return node
    .findAll((child) => (child.type as unknown) === 'Text')
    .map((child) => child.children.join(''))
    .join(' ');
}

function byLabel(renderer: ReactTestRenderer, label: string) {
  return buttonsOf(renderer).filter((node) => labelOf(node).includes(label));
}

describe('AlertItem', () => {
  it('una alerta sin leer ofrece ver la conversación y marcarla como leída', async () => {
    const renderer = await render(
      <AlertItem alert={alert(null)} childAlias="tomi.rios" onMarkRead={jest.fn()} onOpenConversation={jest.fn()} />
    );

    expect(byLabel(renderer, 'Ver conversación').length).toBeGreaterThan(0);
    expect(byLabel(renderer, 'Marcar como leída').length).toBeGreaterThan(0);
  });

  it('una alerta ya leída se puede seguir consultando: «Ver conversación» abre la conversación de la alerta', async () => {
    const onOpenConversation = jest.fn();
    const renderer = await render(
      <AlertItem
        alert={alert('2026-11-12T03:22:00Z')}
        childAlias="tomi.rios"
        onMarkRead={jest.fn()}
        onOpenConversation={onOpenConversation}
      />
    );

    expect(byLabel(renderer, 'Marcar como leída')).toHaveLength(0);
    const [verConversacion] = byLabel(renderer, 'Ver conversación');
    expect(verConversacion.props.accessibilityLabel).toBe('Ver la conversación de la alerta sobre @tomi.rios');
    await act(async () => verConversacion.props.onPress());
    expect(onOpenConversation).toHaveBeenCalledWith('kid-7', 'conv-9');
  });

  it('sin alias conocido igual abre la conversación por los ids', async () => {
    const onOpenConversation = jest.fn();
    const renderer = await render(
      <AlertItem alert={alert(null)} childAlias={null} onMarkRead={jest.fn()} onOpenConversation={onOpenConversation} />
    );

    const [verConversacion] = byLabel(renderer, 'Ver conversación');
    expect(verConversacion.props.accessibilityLabel).toBe('Ver la conversación de la alerta sobre este hijo');
    await act(async () => verConversacion.props.onPress());
    expect(onOpenConversation).toHaveBeenCalledWith('kid-7', 'conv-9');
  });

  it('ver la conversación no marca la alerta como leída', async () => {
    const onMarkRead = jest.fn();
    const renderer = await render(
      <AlertItem alert={alert(null)} childAlias="tomi.rios" onMarkRead={onMarkRead} onOpenConversation={jest.fn()} />
    );

    await act(async () => byLabel(renderer, 'Ver conversación')[0].props.onPress());
    expect(onMarkRead).not.toHaveBeenCalled();
  });
});
