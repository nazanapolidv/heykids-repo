import { cleanup } from '@testing-library/react';
import { afterEach } from 'vitest';

// Sin `globals`, Testing Library no se limpia solo: sin esto los componentes de
// un test siguen montados (y con sus timers y listeners) en el siguiente.
afterEach(() => {
  cleanup();
});
