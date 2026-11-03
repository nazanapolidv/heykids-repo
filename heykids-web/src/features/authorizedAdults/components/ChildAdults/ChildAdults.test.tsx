import { act, fireEvent, render, screen, waitFor, within } from '@testing-library/react';
import { beforeEach, describe, expect, it, vi } from 'vitest';
import { ApiError } from '../../../../shared/api/apiClient';
import { adultsService } from '../../api/adultsService';
import type { AdultRelationship, AdultRequest } from '../../types';
import { ChildAdults } from './ChildAdults';

vi.mock('../../api/adultsService', () => ({
  adultsService: {
    listChildRelationships: vi.fn(),
    listChildRequests: vi.fn(),
    requestAuthorization: vi.fn(),
    decideAsGuardian: vi.fn(),
    decideIntervention: vi.fn(),
    intervene: vi.fn(),
  },
}));

const service = vi.mocked(adultsService);

const ADULT_CODE = '276033a6-9b0f-4985-97bd-1b793212115a';

function relationship(status: AdultRelationship['status'], overrides: Partial<AdultRelationship> = {}): AdultRelationship {
  return {
    id: 'rel-1',
    child_id: 'c1',
    adult_id: 'a1',
    adult_alias: 'abuela',
    source_request_id: 'req-add',
    status,
    created_at: '2026-10-01T10:00:00Z',
    revoked_at: status === 'REVOKED' ? '2026-10-05T10:00:00Z' : null,
    ...overrides,
  };
}

function request(overrides: Partial<AdultRequest> = {}): AdultRequest {
  return {
    id: 'req-1',
    family_id: 'f1',
    child_id: 'c1',
    adult_id: 'a1',
    adult_alias: 'abuela',
    relationship_id: null,
    operation: 'ADD',
    status: 'PENDING',
    adult_decision: 'PENDING',
    created_at: '2026-10-02T10:00:00Z',
    resolved_at: null,
    ...overrides,
  };
}

function load(relationships: AdultRelationship[], requests: AdultRequest[]) {
  service.listChildRelationships.mockResolvedValue(relationships);
  service.listChildRequests.mockResolvedValue(requests);
}

async function renderChild(props: { familyId?: string | undefined; ownCode?: string } = {}) {
  const result = render(
    <ChildAdults
      childId="c1"
      childAlias="tomi"
      familyId={'familyId' in props ? props.familyId : 'f1'}
      ownCode={props.ownCode ?? 'own-code'}
    />,
  );
  await screen.findByText('Autorizados');
  return result;
}

const button = (name: string | RegExp) => screen.getByRole('button', { name });
const queryButton = (name: string | RegExp) => screen.queryByRole('button', { name });

beforeEach(() => {
  load([], []);
  service.requestAuthorization.mockResolvedValue({ id: 'r', status: 'PENDING', operation: 'ADD', replayed: false });
  service.decideAsGuardian.mockResolvedValue({ id: 'r', status: 'PENDING', operation: 'ADD', replayed: false });
  service.decideIntervention.mockResolvedValue({ id: 'r', status: 'PENDING', operation: 'REVOKE', replayed: false });
  service.intervene.mockResolvedValue({ id: 'r', relationship_id: 'rel-1', status: 'SUSPENDED', replayed: false });
});

describe('ChildAdults — qué se muestra', () => {
  it('sin autorizaciones ni solicitudes: texto de vacío y nada más', async () => {
    await renderChild();

    expect(screen.getByText('@tomi todavía no tiene adultos autorizados.')).toBeTruthy();
    expect(screen.queryByText('Solicitudes para decidir')).toBeNull();
    expect(screen.queryByText(/Historial de solicitudes/)).toBeNull();
  });

  it('pide las dos listas del hijo correcto', async () => {
    await renderChild();

    expect(service.listChildRelationships).toHaveBeenCalledWith('c1');
    expect(service.listChildRequests).toHaveBeenCalledWith('c1');
  });

  it('una autorización ACTIVA ofrece suspender y pedir revocación, no reactivar', async () => {
    load([relationship('ACTIVE')], []);
    await renderChild();

    expect(screen.getByText('@abuela')).toBeTruthy();
    expect(screen.getByText('Activo')).toBeTruthy();
    expect(queryButton(/Suspender/)).toBeTruthy();
    expect(queryButton(/Pedir revocación/)).toBeTruthy();
    expect(queryButton(/Pedir reactivación/)).toBeNull();
  });

  it('una SUSPENDIDA ofrece reactivar y revocar, no suspender de nuevo', async () => {
    load([relationship('SUSPENDED')], []);
    await renderChild();

    expect(screen.getByText('Suspendido')).toBeTruthy();
    expect(queryButton(/Pedir reactivación/)).toBeTruthy();
    expect(queryButton(/Pedir revocación/)).toBeTruthy();
    expect(queryButton(/^Suspender$/)).toBeNull();
  });

  it('una REVOCADA no ofrece ninguna acción y muestra cuándo se revocó', async () => {
    load([relationship('REVOKED')], []);
    await renderChild();

    expect(screen.getByText('Revocado')).toBeTruthy();
    expect(screen.getByText(/· Revocado /)).toBeTruthy();
    expect(queryButton(/Suspender|Pedir/)).toBeNull();
  });

  it('con una revocación pendiente muestra Aprobar/Rechazar y esconde las demás acciones', async () => {
    load(
      [relationship('SUSPENDED')],
      [request({ id: 'req-rev', operation: 'REVOKE', relationship_id: 'rel-1', adult_decision: 'NOT_REQUIRED' })],
    );
    await renderChild();

    expect(screen.getByText(/Hay una revocación pendiente/)).toBeTruthy();
    expect(queryButton('Aprobar')).toBeTruthy();
    expect(queryButton(/Rechazar/)).toBeTruthy();
    expect(queryButton(/Pedir reactivación|Pedir revocación|Suspender/)).toBeNull();
    // Es una solicitud sobre una autorización, no un alta: no va en "para decidir".
    expect(screen.queryByText('Solicitudes para decidir')).toBeNull();
  });

  it('con una reactivación pendiente lo dice distinto a una revocación', async () => {
    load(
      [relationship('SUSPENDED')],
      [request({ id: 'req-re', operation: 'REACTIVATE', relationship_id: 'rel-1', adult_decision: 'NOT_REQUIRED' })],
    );
    await renderChild();

    expect(screen.getByText(/Hay una reactivación pendiente/)).toBeTruthy();
    expect(screen.queryByText(/revocación pendiente/)).toBeNull();
  });

  it('una solicitud pendiente se asocia solo a SU autorización', async () => {
    load(
      [relationship('SUSPENDED', { id: 'rel-1' }), relationship('ACTIVE', { id: 'rel-2', adult_alias: 'tio' })],
      [request({ id: 'req-rev', operation: 'REVOKE', relationship_id: 'rel-1', adult_decision: 'NOT_REQUIRED' })],
    );
    await renderChild();

    const tio = screen.getByText('@tio').closest('div')!.parentElement!;
    expect(within(tio).queryByText(/revocación pendiente/)).toBeNull();
    expect(within(tio).queryByRole('button', { name: /Suspender/ })).toBeTruthy();
  });

  it('un alta pendiente va en "Solicitudes para decidir" e indica si el adulto ya aceptó', async () => {
    load(
      [],
      [
        request({ id: 'a', adult_alias: 'abuela', adult_decision: 'PENDING' }),
        request({ id: 'b', adult_alias: 'tio', adult_decision: 'ACCEPTED' }),
      ],
    );
    await renderChild();

    expect(screen.getByText('Solicitudes para decidir')).toBeTruthy();
    expect(screen.getByText(/Esperando que @abuela acepte/)).toBeTruthy();
    expect(screen.getByText(/@tio ya aceptó/)).toBeTruthy();
    expect(screen.getAllByText(/aprobación del tutor principal y de otro tutor secundario/)).toHaveLength(2);
  });

  it('"Solicitudes para decidir" tiene solo las altas PENDIENTES, no las ya resueltas', async () => {
    load(
      [],
      [
        request({ id: 'viva', adult_alias: 'abuela', status: 'PENDING' }),
        request({ id: 'rechazada', adult_alias: 'tio', status: 'REJECTED', resolved_at: '2026-10-03T10:00:00Z' }),
        request({ id: 'aprobada', adult_alias: 'prima', status: 'APPROVED', resolved_at: '2026-10-03T10:00:00Z' }),
      ],
    );
    await renderChild();

    const pendientes = screen.getByText('Solicitudes para decidir').nextElementSibling as HTMLElement;
    expect(within(pendientes).getByText('@abuela')).toBeTruthy();
    expect(within(pendientes).queryByText('@tio')).toBeNull();
    expect(within(pendientes).queryByText('@prima')).toBeNull();
    expect(within(pendientes).getAllByRole('button', { name: /Aprobar/ })).toHaveLength(1);
  });

  it('el historial cuenta solo lo ya resuelto, con su operación y estado', async () => {
    load(
      [],
      [
        request({ id: 'p', status: 'PENDING' }),
        request({ id: 'r1', status: 'REJECTED', operation: 'ADD', resolved_at: '2026-10-03T10:00:00Z' }),
        request({ id: 'r2', status: 'APPROVED', operation: 'REVOKE', relationship_id: 'rel-1', resolved_at: '2026-10-04T10:00:00Z' }),
        request({ id: 'r3', status: 'CANCELLED', operation: 'REACTIVATE', relationship_id: 'rel-1', resolved_at: '2026-10-04T11:00:00Z' }),
      ],
    );
    await renderChild();

    expect(screen.getByText('Historial de solicitudes (3)')).toBeTruthy();
    expect(screen.getByText(/Autorización · @abuela/)).toBeTruthy();
    expect(screen.getByText(/Revocación · @abuela/)).toBeTruthy();
    expect(screen.getByText(/Reactivación · @abuela/)).toBeTruthy();
    expect(screen.getByText(/Rechazada/)).toBeTruthy();
    expect(screen.getByText(/Aprobada/)).toBeTruthy();
    expect(screen.getByText(/Cancelada/)).toBeTruthy();
  });
});

describe('ChildAdults — carga y errores', () => {
  it('un 404 (flag apagado o sin acceso) muestra el aviso neutro y ninguna acción', async () => {
    service.listChildRelationships.mockRejectedValue(new ApiError(404, 'Not found.'));
    render(<ChildAdults childId="c1" childAlias="tomi" familyId="f1" ownCode="x" />);

    expect(await screen.findByRole('status')).toBeTruthy();
    expect(screen.getByText(/puede no estar habilitada todavía/)).toBeTruthy();
    expect(screen.queryByRole('button')).toBeNull();
    expect(screen.queryByPlaceholderText('Código del adulto')).toBeNull();
  });

  it('otro error de carga ofrece Reintentar y al reintentar vuelve a pedir', async () => {
    service.listChildRelationships.mockRejectedValueOnce(new ApiError(500, 'Falló.'));
    render(<ChildAdults childId="c1" childAlias="tomi" familyId="f1" ownCode="x" />);

    expect(await screen.findByText('Falló.')).toBeTruthy();
    service.listChildRelationships.mockResolvedValue([]);
    fireEvent.click(button('Reintentar'));

    await screen.findByText('Autorizados');
    expect(service.listChildRelationships).toHaveBeenCalledTimes(2);
  });

  it('un 429 al cargar pide esperar, no inventa un problema de conexión', async () => {
    service.listChildRelationships.mockRejectedValue(new ApiError(429, 'throttled'));
    render(<ChildAdults childId="c1" childAlias="tomi" familyId="f1" ownCode="x" />);

    expect(await screen.findByText(/Esperá un momento/)).toBeTruthy();
  });

  it('si la recarga posterior falla no deja la lista vieja con botones', async () => {
    load([relationship('ACTIVE')], []);
    await renderChild();
    service.listChildRelationships.mockRejectedValue(new ApiError(404, 'Not found.'));

    fireEvent.click(button(/^Suspender$/));
    fireEvent.click(screen.getAllByRole('button', { name: 'Suspender' }).at(-1)!);

    await screen.findByText(/puede no estar habilitada todavía/);
    expect(screen.queryByText('@abuela')).toBeNull();
    expect(queryButton(/Suspender/)).toBeNull();
  });
});

describe('ChildAdults — pedir una autorización', () => {
  it('manda familia, hijo y el código del adulto, avisa y recarga', async () => {
    await renderChild();

    fireEvent.change(screen.getByPlaceholderText('Código del adulto'), { target: { value: ADULT_CODE } });
    fireEvent.click(button(/Enviar solicitud/));

    expect(await screen.findByText(/Solicitud enviada/)).toBeTruthy();
    expect(service.requestAuthorization).toHaveBeenCalledWith({ familyId: 'f1', childId: 'c1', adultId: ADULT_CODE });
    await waitFor(() => expect(service.listChildRequests).toHaveBeenCalledTimes(2));
  });

  it('sin family_id no llama al servidor y lo dice', async () => {
    await renderChild({ familyId: undefined });

    fireEvent.change(screen.getByPlaceholderText('Código del adulto'), { target: { value: ADULT_CODE } });
    fireEvent.click(button(/Enviar solicitud/));

    expect(await screen.findByText(/No encontramos la familia de este hijo/)).toBeTruthy();
    expect(service.requestAuthorization).not.toHaveBeenCalled();
  });

  it('un 403 explica las causas posibles y el campo conserva el código', async () => {
    service.requestAuthorization.mockRejectedValue(new ApiError(403, 'La operación no está habilitada.'));
    await renderChild();
    const input = screen.getByPlaceholderText('Código del adulto') as HTMLInputElement;

    fireEvent.change(input, { target: { value: ADULT_CODE } });
    fireEvent.click(button(/Enviar solicitud/));

    expect(await screen.findByText(/No pudimos iniciar la autorización/)).toBeTruthy();
    expect(input.value).toBe(ADULT_CODE);
  });

  it('un 409 dice que ya hay una solicitud o autorización', async () => {
    service.requestAuthorization.mockRejectedValue(new ApiError(409, 'x'));
    await renderChild();

    fireEvent.change(screen.getByPlaceholderText('Código del adulto'), { target: { value: ADULT_CODE } });
    fireEvent.click(button(/Enviar solicitud/));

    expect(await screen.findByText(/Ya hay una solicitud pendiente o una autorización vigente/)).toBeTruthy();
  });

  it('tras un error igual recarga el estado real (puede haber cambiado)', async () => {
    service.requestAuthorization.mockRejectedValue(new ApiError(409, 'x'));
    await renderChild();

    fireEvent.change(screen.getByPlaceholderText('Código del adulto'), { target: { value: ADULT_CODE } });
    fireEvent.click(button(/Enviar solicitud/));

    await waitFor(() => expect(service.listChildRelationships).toHaveBeenCalledTimes(2));
  });
});

describe('ChildAdults — decidir un alta', () => {
  beforeEach(() => {
    load([], [request({ id: 'req-1', adult_decision: 'ACCEPTED' })]);
  });

  it.each([
    ['Aprobar', 'APPROVED', 'Registramos tu aprobación.'],
    ['Rechazar', 'REJECTED', 'Registramos tu rechazo.'],
  ] as const)('%s manda %s, avisa y retira los botones', async (label, decision, notice) => {
    await renderChild();

    fireEvent.click(button(new RegExp(label)));

    expect(await screen.findByText(notice)).toBeTruthy();
    expect(service.decideAsGuardian).toHaveBeenCalledWith('req-1', decision);
    expect(screen.getByText('Ya registraste tu decisión.')).toBeTruthy();
    expect(queryButton(/Aprobar|Rechazar/)).toBeNull();
  });

  it('un doble clic rápido decide UNA sola vez', async () => {
    await renderChild();
    const approve = button(/Aprobar/);

    fireEvent.click(approve);
    fireEvent.click(approve);
    await screen.findByText('Registramos tu aprobación.');

    expect(service.decideAsGuardian).toHaveBeenCalledTimes(1);
  });

  it('dos disparos en el mismo instante (antes de que la pantalla se redibuje) deciden UNA sola vez', async () => {
    await renderChild();
    const approve = button(/Aprobar/);

    // Dentro de una misma act el botón todavía no se deshabilitó al llegar el segundo clic:
    // lo único que lo frena es la guarda interna.
    await act(async () => {
      fireEvent.click(approve);
      fireEvent.click(approve);
    });
    await screen.findByText('Registramos tu aprobación.');

    expect(service.decideAsGuardian).toHaveBeenCalledTimes(1);
  });

  it('un 409 (ya había decidido) muestra el motivo y también retira los botones', async () => {
    service.decideAsGuardian.mockRejectedValue(new ApiError(409, 'x'));
    await renderChild();

    fireEvent.click(button(/Aprobar/));

    expect(await screen.findByText(/Ya registraste tu decisión sobre esta solicitud, o la solicitud ya no está pendiente/)).toBeTruthy();
    expect(queryButton(/Aprobar|Rechazar/)).toBeNull();
  });

  it('un 403 de tutela no retira los botones: el estado no cambió', async () => {
    service.decideAsGuardian.mockRejectedValue(new ApiError(403, 'x'));
    await renderChild();

    fireEvent.click(button(/Aprobar/));

    expect(await screen.findByText(/Tu tutela actual no te permite decidir/)).toBeTruthy();
    expect(queryButton(/Aprobar/)).toBeTruthy();
  });

  it('después de decidir recarga las dos listas', async () => {
    await renderChild();

    fireEvent.click(button(/Aprobar/));
    await screen.findByText('Registramos tu aprobación.');

    await waitFor(() => expect(service.listChildRelationships).toHaveBeenCalledTimes(2));
    expect(service.listChildRequests).toHaveBeenCalledTimes(2);
  });

  it('mientras una acción está en curso, las demás no se pueden disparar', async () => {
    let finish!: () => void;
    service.decideAsGuardian.mockReturnValue(
      new Promise((resolve) => {
        finish = () => resolve({ id: 'r', status: 'PENDING', operation: 'ADD', replayed: false });
      }),
    );
    await renderChild();

    fireEvent.click(button(/Aprobar/));
    fireEvent.click(button(/Rechazar/));

    expect(service.decideAsGuardian).toHaveBeenCalledTimes(1);
    await act(async () => finish());
  });
});

describe('ChildAdults — suspender, revocar y reactivar', () => {
  it('suspender pide confirmación; cancelar no llama al servidor', async () => {
    load([relationship('ACTIVE')], []);
    await renderChild();

    fireEvent.click(button(/^Suspender$/));
    expect(screen.getByText(/Se corta el chat con @abuela ya mismo/)).toBeTruthy();
    fireEvent.click(button('Cancelar'));

    expect(service.intervene).not.toHaveBeenCalled();
    expect(queryButton(/^Suspender$/)).toBeTruthy();
  });

  it('confirmar suspender llama a intervene(suspend) y avisa', async () => {
    load([relationship('ACTIVE')], []);
    await renderChild();

    fireEvent.click(button(/^Suspender$/));
    fireEvent.click(screen.getAllByRole('button', { name: 'Suspender' }).at(-1)!);

    expect(await screen.findByText('Suspendimos a @abuela: ya no puede chatear con el hijo.')).toBeTruthy();
    expect(service.intervene).toHaveBeenCalledWith('rel-1', 'suspend');
  });

  it('pedir revocación advierte que no se deshace y que suspende al instante', async () => {
    load([relationship('ACTIVE')], []);
    await renderChild();

    fireEvent.click(button(/Pedir revocación/));

    expect(screen.getByText(/queda suspendido ya mismo hasta que el tutor principal y otro secundario la aprueben/)).toBeTruthy();
    expect(screen.getByText(/no se puede deshacer/)).toBeTruthy();
    expect(service.intervene).not.toHaveBeenCalled();
  });

  it('confirmar la revocación llama a intervene(revoke)', async () => {
    load([relationship('SUSPENDED')], []);
    await renderChild();

    fireEvent.click(button(/Pedir revocación/));
    fireEvent.click(screen.getAllByRole('button', { name: 'Pedir revocación' }).at(-1)!);

    expect(await screen.findByText(/Pedimos la revocación de @abuela/)).toBeTruthy();
    expect(service.intervene).toHaveBeenCalledWith('rel-1', 'revoke');
  });

  it('pedir reactivación no pide confirmación (solo crea una solicitud)', async () => {
    load([relationship('SUSPENDED')], []);
    await renderChild();

    fireEvent.click(button(/Pedir reactivación/));

    expect(await screen.findByText(/Pedimos reactivar a @abuela/)).toBeTruthy();
    expect(service.intervene).toHaveBeenCalledWith('rel-1', 'reactivate');
  });

  it('un 403 al intervenir explica que hace falta doble tutela y ser uno de los tutores', async () => {
    service.intervene.mockRejectedValue(new ApiError(403, 'La operación no está habilitada.'));
    load([relationship('SUSPENDED')], []);
    await renderChild();

    fireEvent.click(button(/Pedir reactivación/));

    expect(await screen.findByText(/necesita un tutor principal y uno secundario vigentes/)).toBeTruthy();
  });

  it('aprobar una reactivación retira los botones: ya registraste tu decisión', async () => {
    load(
      [relationship('SUSPENDED')],
      [request({ id: 'req-re', operation: 'REACTIVATE', relationship_id: 'rel-1', adult_decision: 'NOT_REQUIRED' })],
    );
    await renderChild();

    fireEvent.click(button('Aprobar'));

    expect(await screen.findByText('Ya registraste tu decisión.')).toBeTruthy();
    expect(queryButton(/Aprobar|Rechazar/)).toBeNull();
  });

  it('cancelar la confirmación de aprobar una revocación NO la aprueba y deja los botones', async () => {
    load(
      [relationship('SUSPENDED')],
      [request({ id: 'req-rev', operation: 'REVOKE', relationship_id: 'rel-1', adult_decision: 'NOT_REQUIRED' })],
    );
    await renderChild();

    fireEvent.click(button('Aprobar'));
    fireEvent.click(button('Cancelar'));

    expect(service.decideIntervention).not.toHaveBeenCalled();
    expect(queryButton('Aprobar')).toBeTruthy();
    expect(queryButton(/Rechazar/)).toBeTruthy();
    expect(screen.queryByText(/¿Aprobar la revocación\?/)).toBeNull();
  });

  it('un 409 al intervenir explica que el estado cambió', async () => {
    service.intervene.mockRejectedValue(new ApiError(409, 'x'));
    load([relationship('SUSPENDED')], []);
    await renderChild();

    fireEvent.click(button(/Pedir reactivación/));

    expect(await screen.findByText(/ya hay una solicitud pendiente sobre este adulto, o su estado cambió/)).toBeTruthy();
  });

  it('aprobar una revocación pendiente pide confirmación y usa decideIntervention', async () => {
    load(
      [relationship('SUSPENDED')],
      [request({ id: 'req-rev', operation: 'REVOKE', relationship_id: 'rel-1', adult_decision: 'NOT_REQUIRED' })],
    );
    await renderChild();

    fireEvent.click(button('Aprobar'));
    expect(screen.getByText(/¿Aprobar la revocación\? @abuela pierde la autorización y no se puede deshacer/)).toBeTruthy();
    expect(service.decideIntervention).not.toHaveBeenCalled();

    fireEvent.click(screen.getAllByRole('button', { name: 'Aprobar' }).at(-1)!);

    await screen.findByText('Registramos tu aprobación.');
    expect(service.decideIntervention).toHaveBeenCalledWith('req-rev', 'APPROVED');
    expect(service.decideAsGuardian).not.toHaveBeenCalled();
  });

  it('aprobar una reactivación NO pide confirmación', async () => {
    load(
      [relationship('SUSPENDED')],
      [request({ id: 'req-re', operation: 'REACTIVATE', relationship_id: 'rel-1', adult_decision: 'NOT_REQUIRED' })],
    );
    await renderChild();

    fireEvent.click(button('Aprobar'));

    await screen.findByText('Registramos tu aprobación.');
    expect(service.decideIntervention).toHaveBeenCalledWith('req-re', 'APPROVED');
  });

  it('rechazar una revocación pendiente la rechaza sin confirmar', async () => {
    load(
      [relationship('SUSPENDED')],
      [request({ id: 'req-rev', operation: 'REVOKE', relationship_id: 'rel-1', adult_decision: 'NOT_REQUIRED' })],
    );
    await renderChild();

    fireEvent.click(button(/Rechazar/));

    await screen.findByText('Registramos tu rechazo.');
    expect(service.decideIntervention).toHaveBeenCalledWith('req-rev', 'REJECTED');
  });
});
