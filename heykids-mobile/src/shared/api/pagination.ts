// Paginación por cursor firmado de messaging (no es la paginación por número
// de página de contacts). `nextCursor` solo vale si `hasMore`; se manda tal
// cual, sin interpretarlo. La usan el chat del chico y la supervisión del tutor.

export interface CursorPage<T> {
  results: T[];
  nextCursor: string | null;
  hasMore: boolean;
}

export interface CursorPageDTO<T> {
  results: T[];
  next_cursor: string | null;
  has_more: boolean;
}

export function mapCursorPage<Dto, T>(dto: CursorPageDTO<Dto>, mapItem: (item: Dto) => T): CursorPage<T> {
  return { results: dto.results.map(mapItem), nextCursor: dto.next_cursor, hasMore: dto.has_more };
}
