import { fireEvent, render, screen } from '@testing-library/react';
import { beforeEach, describe, expect, it, vi } from 'vitest';
import { ApiError } from '../../../../shared/api/apiClient';
import { familyService } from '../../api/familyService';
import { FamilyManagement } from './FamilyManagement';

vi.mock('../../api/familyService', () => ({
  familyService: { archiveFamily: vi.fn(), leaveFamily: vi.fn() },
}));

const archiveFamily = vi.mocked(familyService.archiveFamily);
const leaveFamily = vi.mocked(familyService.leaveFamily);

function setup(canArchive: boolean) {
  const onChanged = vi.fn();
  render(<FamilyManagement familyId="fam-1" canArchive={canArchive} onChanged={onChanged} />);
  return { onChanged };
}

beforeEach(() => {
  archiveFamily.mockReset();
  leaveFamily.mockReset();
});

describe('FamilyManagement', () => {
  it('ofrece archivar solo cuando la familia puede archivarse', () => {
    setup(false);
    expect(screen.queryByText('Archivar familia vacía')).toBeNull();
    expect(screen.getByText('Salir de esta familia')).toBeTruthy();
  });

  it('muestra de antemano las reglas para salir', () => {
    setup(true);

    expect(screen.getByText(/no podés ser tutor principal de ningún hijo/)).toBeTruthy();
    expect(screen.getByText('Archivar familia vacía')).toBeTruthy();
  });

  it('archivar pide confirmación y no llama al backend hasta confirmar', () => {
    setup(true);

    fireEvent.click(screen.getByText('Archivar familia vacía'));

    expect(screen.getByRole('alertdialog')).toBeTruthy();
    expect(archiveFamily).not.toHaveBeenCalled();
  });

  it('cancelar vuelve a las acciones sin hacer nada', () => {
    const { onChanged } = setup(true);

    fireEvent.click(screen.getByText('Archivar familia vacía'));
    fireEvent.click(screen.getByText('Cancelar'));

    expect(screen.queryByRole('alertdialog')).toBeNull();
    expect(screen.getByText('Archivar familia vacía')).toBeTruthy();
    expect(archiveFamily).not.toHaveBeenCalled();
    expect(onChanged).not.toHaveBeenCalled();
  });

  it('confirmar archivar llama al backend con la familia y avisa que la lista cambió', async () => {
    archiveFamily.mockResolvedValue({} as never);
    const { onChanged } = setup(true);

    fireEvent.click(screen.getByText('Archivar familia vacía'));
    fireEvent.click(screen.getByText('Archivar familia'));

    await vi.waitFor(() => expect(onChanged).toHaveBeenCalledTimes(1));
    expect(archiveFamily).toHaveBeenCalledWith('fam-1');
    expect(leaveFamily).not.toHaveBeenCalled();
  });

  it('confirmar salir llama a leave y avisa que la lista cambió', async () => {
    leaveFamily.mockResolvedValue(undefined);
    const { onChanged } = setup(false);

    fireEvent.click(screen.getByText('Salir de esta familia'));
    fireEvent.click(screen.getByText('Salir de la familia'));

    await vi.waitFor(() => expect(onChanged).toHaveBeenCalledTimes(1));
    expect(leaveFamily).toHaveBeenCalledWith('fam-1');
  });

  it('si el backend dice que no (409), muestra su mensaje, deja la confirmación abierta y no cambia nada', async () => {
    leaveFamily.mockRejectedValue(
      new ApiError(409, 'El tutor principal debe transferir sus tutelas antes de abandonar la familia.'),
    );
    const { onChanged } = setup(false);

    fireEvent.click(screen.getByText('Salir de esta familia'));
    fireEvent.click(screen.getByText('Salir de la familia'));

    expect((await screen.findByRole('alert')).textContent).toContain('debe transferir sus tutelas');
    expect(screen.getByRole('alertdialog')).toBeTruthy();
    expect(onChanged).not.toHaveBeenCalled();
  });

  it('un error de conexión se muestra con el mensaje genérico', async () => {
    archiveFamily.mockRejectedValue(new TypeError('Failed to fetch'));
    setup(true);

    fireEvent.click(screen.getByText('Archivar familia vacía'));
    fireEvent.click(screen.getByText('Archivar familia'));

    expect((await screen.findByRole('alert')).textContent).toContain('No pudimos conectar con el servidor.');
  });

  it('al reabrir la confirmación se borra el error anterior', async () => {
    leaveFamily.mockRejectedValue(new ApiError(409, 'No se puede.'));
    setup(false);

    fireEvent.click(screen.getByText('Salir de esta familia'));
    fireEvent.click(screen.getByText('Salir de la familia'));
    await screen.findByText('No se puede.');
    fireEvent.click(screen.getByText('Cancelar'));
    fireEvent.click(screen.getByText('Salir de esta familia'));

    expect(screen.queryByText('No se puede.')).toBeNull();
  });
});
