import { tokenStore } from '@/shared/api/tokenStore';
import { bodyOf, fakeResponse, installFetch } from '@/shared/testing/http';

import { applyHead } from '../../context/AlertsContext';
import type { AlertSummary } from '../../types';
import { alertsService } from '../alertsService';

const ALERT_DTO = {
  alert_id: 'al1',
  subject_child_id: 'kid1',
  conversation_id: 'conv1',
  event_at: '2026-11-02T10:00:00Z',
  granted_at: '2026-11-02T10:00:01Z',
  read_at: null,
};

beforeEach(() => {
  tokenStore.set('access');
});

describe('alertsService', () => {
  it('lista con limit/offset y mapea a camelCase', async () => {
    const fetchMock = installFetch(() => fakeResponse(200, { results: [ALERT_DTO], next_offset: 20 }));

    const page = await alertsService.list({ limit: 20, offset: 40 });

    expect(String(fetchMock.mock.calls[0][0])).toContain('/v1/alerts/?limit=20&offset=40');
    expect(page).toEqual({
      results: [
        {
          alertId: 'al1',
          subjectChildId: 'kid1',
          conversationId: 'conv1',
          eventAt: '2026-11-02T10:00:00Z',
          grantedAt: '2026-11-02T10:00:01Z',
          readAt: null,
        },
      ],
      nextOffset: 20,
    });
  });

  it('sin opciones no manda query', async () => {
    const fetchMock = installFetch(() => fakeResponse(200, { results: [], next_offset: null }));

    await alertsService.list();

    expect(String(fetchMock.mock.calls[0][0])).toMatch(/\/v1\/alerts\/$/);
  });

  it('marcar como leída es POST a /read/ con body vacío', async () => {
    const fetchMock = installFetch(() => fakeResponse(200, { ...ALERT_DTO, read_at: '2026-11-03T09:00:00Z' }));

    const updated = await alertsService.markRead('al1');

    const [url, init] = fetchMock.mock.calls[0];
    expect(String(url)).toContain('/v1/alerts/al1/read/');
    expect(init?.method).toBe('POST');
    expect(bodyOf([url, init])).toEqual({});
    expect(updated.readAt).toBe('2026-11-03T09:00:00Z');
  });
});

function alert(id: string, eventAt: string, readAt: string | null = null): AlertSummary {
  return { alertId: id, subjectChildId: 'kid1', conversationId: 'conv1', eventAt, grantedAt: eventAt, readAt };
}

describe('applyHead (refresco silencioso de la primera página)', () => {
  const older = alert('a1', '2026-11-01T10:00:00Z');
  const newer = alert('a2', '2026-11-02T10:00:00Z');

  it('suma lo nuevo y actualiza lecturas sin tocar el offset de "cargar más"', () => {
    const next = applyHead(
      { alerts: [older], nextOffset: 20 },
      { results: [newer, { ...older, readAt: '2026-11-03T00:00:00Z' }], nextOffset: 20 }
    );

    expect(next.alerts.map((a) => a.alertId)).toEqual(['a2', 'a1']);
    expect(next.alerts[1].readAt).toBe('2026-11-03T00:00:00Z');
    expect(next.nextOffset).toBe(20);
  });

  it('una página entera desconocida con más detrás puede dejar un hueco: se empieza de nuevo', () => {
    const next = applyHead({ alerts: [older], nextOffset: null }, { results: [newer], nextOffset: 1 });

    expect(next.alerts.map((a) => a.alertId)).toEqual(['a2']);
    expect(next.nextOffset).toBe(1);
  });
});
