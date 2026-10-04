import { useCallback, useEffect, useState } from 'react';
import { ApiError } from '../../../../shared/api/apiClient';
import { contactService } from '../../api/contactService';
import type { ContactBlock, SupervisedChild } from '../../types';
import { BlockItem } from '../BlockItem';
import styles from './BlocksSection.module.scss';

// Bloqueos que los hijos hicieron sobre otros contactos (RF-09, lado tutor),
// contra el contrato real de heykids-backend/modules/contacts (M3).
//
// El backend lista por hijo (children/{id}/blocks/). Cualquier tutor activo
// puede LEER los bloqueos, pero solo el PRIMARY vigente puede levantarlos: el
// rol llega resuelto en cada SupervisedChild.
//
// Levantar un bloqueo no toca la relación de contacto: solo quita ese bloqueo.
// Después de cada acción se recarga todo en vez de parchear la fila.

interface BlocksSectionProps {
  supervisedChildren: SupervisedChild[];
}

interface BlockEntry {
  block: ContactBlock;
  childAlias: string;
  canResolve: boolean;
}

export function BlocksSection({ supervisedChildren }: BlocksSectionProps) {
  const [entries, setEntries] = useState<BlockEntry[]>([]);
  const [isLoading, setIsLoading] = useState(true);
  const [loadError, setLoadError] = useState<string | null>(null);
  const [resolvingId, setResolvingId] = useState<string | null>(null);
  const [actionError, setActionError] = useState<string | null>(null);

  const load = useCallback(async () => {
    try {
      const perChild = await Promise.all(
        supervisedChildren.map(async (child) => {
          const blocks = await contactService.listChildBlocks(child.id);
          return blocks.map((block): BlockEntry => ({ block, childAlias: child.alias, canResolve: child.isPrimary }));
        }),
      );

      setEntries(perChild.flat().sort((a, b) => (a.block.created_at < b.block.created_at ? 1 : -1)));
      setLoadError(null);
    } catch (error) {
      setLoadError(error instanceof ApiError ? error.message : 'No pudimos conectar con el servidor.');
    } finally {
      setIsLoading(false);
    }
  }, [supervisedChildren]);

  useEffect(() => {
    load();
  }, [load]);

  async function handleResolve(blockId: string) {
    setActionError(null);
    setResolvingId(blockId);
    try {
      await contactService.resolveBlock(blockId);
    } catch (error) {
      setActionError(error instanceof ApiError ? error.message : 'No pudimos conectar con el servidor.');
    } finally {
      setResolvingId(null);
      await load();
    }
  }

  return (
    <section className={styles.section}>
      <h2 className={styles.title}>Bloqueos</h2>
      <p className={styles.subtitle}>
        Contactos que tus hijos bloquearon. Levantar un bloqueo permite que ese contacto vuelva a comunicarse con tu
        hijo, siempre que el contacto siga aprobado.
      </p>

      {isLoading && <p className={styles.status}>Cargando...</p>}
      {loadError && (
        <div className={styles.errorRow}>
          <p className={styles.error}>{loadError}</p>
          <button type="button" className={styles.retryButton} onClick={load}>
            Reintentar
          </button>
        </div>
      )}
      {actionError && <p className={styles.error}>{actionError}</p>}

      {!isLoading && !loadError && (
        <div className={styles.list}>
          {entries.length === 0 && <p className={styles.status}>Tus hijos no bloquearon a ningún contacto.</p>}
          {entries.map(({ block, childAlias, canResolve }) => (
            <BlockItem
              key={block.id}
              block={block}
              childAlias={childAlias}
              canResolve={canResolve}
              isResolving={resolvingId === block.id}
              onResolve={() => handleResolve(block.id)}
            />
          ))}
        </div>
      )}
    </section>
  );
}
