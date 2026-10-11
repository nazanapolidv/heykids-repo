// Dobles compartidos por todas las pruebas. Nada acá toca red ni disco real.

// expo-secure-store -> Map en memoria (se vacía antes de cada prueba).
jest.mock('expo-secure-store', () => {
  const store = new Map<string, string>();
  return {
    __store: store,
    getItemAsync: jest.fn(async (key: string) => store.get(key) ?? null),
    setItemAsync: jest.fn(async (key: string, value: string) => {
      store.set(key, value);
    }),
    deleteItemAsync: jest.fn(async (key: string) => {
      store.delete(key);
    }),
  };
});

// expo-crypto -> UUID reproducible para poder afirmar sobre client_message_id.
jest.mock('expo-crypto', () => {
  let counter = 0;
  return {
    randomUUID: jest.fn(() => `00000000-0000-4000-8000-${String(++counter).padStart(12, '0')}`),
  };
});

beforeEach(() => {
  const secureStore = jest.requireMock('expo-secure-store') as { __store: Map<string, string> };
  secureStore.__store.clear();
  jest.clearAllMocks();
});
