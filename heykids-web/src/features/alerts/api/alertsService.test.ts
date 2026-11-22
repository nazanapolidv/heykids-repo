import { describe, expect, it } from 'vitest';
import { jsonResponse, mockFetch } from '../../../test/http';
import { alertsService } from './alertsService';

const SUMMARY = {
  alert_id: 'a1',
  subject_child_id: 'c1',
  conversation_id: 'conv-1',
  event_at: '2026-10-10T10:00:00Z',
  granted_at: '2026-10-10T10:00:01Z',
  read_at: null,
};

describe('alertsService', () => {
  it('list sin opciones pide la primera página sin query', async () => {
    const calls = mockFetch(() => jsonResponse(200, { results: [], next_offset: null }));

    await alertsService.list();

    expect(calls[0].url.endsWith('/v1/alerts/')).toBe(true);
  });

  it('list manda limit y offset, y omite offset 0', async () => {
    const calls = mockFetch(() => jsonResponse(200, { results: [], next_offset: null }));

    await alertsService.list({ limit: 20 });
    await alertsService.list({ limit: 20, offset: 40 });

    expect(calls[0].url.endsWith('/v1/alerts/?limit=20')).toBe(true);
    expect(calls[1].url.endsWith('/v1/alerts/?limit=20&offset=40')).toBe(true);
  });

  it('markRead hace POST con cuerpo vacío (el backend rechaza cualquier parámetro)', async () => {
    const calls = mockFetch(() => jsonResponse(200, { ...SUMMARY, read_at: '2026-10-10T12:00:00Z' }));

    const result = await alertsService.markRead('a1');

    expect(calls[0].method).toBe('POST');
    expect(calls[0].url.endsWith('/v1/alerts/a1/read/')).toBe(true);
    expect(calls[0].body).toBe('{}');
    expect(result.read_at).toBe('2026-10-10T12:00:00Z');
  });
});
