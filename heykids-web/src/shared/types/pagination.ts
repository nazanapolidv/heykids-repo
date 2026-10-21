// Paginación por cursor firmado de messaging (no es el PageNumberPagination
// de DRF que usa contacts). `next_cursor` solo vale si `has_more`; el cliente
// lo manda tal cual, sin interpretarlo. Lo comparten el chat del tutor y la
// supervisión, por eso vive acá.
export interface CursorPage<T> {
  results: T[];
  next_cursor: string | null;
  has_more: boolean;
}
