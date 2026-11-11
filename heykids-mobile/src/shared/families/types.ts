// Lectura del módulo families (heykids-backend/modules/families/) que usan la
// supervisión y las alertas del tutor. Solo lo que esas pantallas necesitan:
// la gestión de la familia queda en el Web.

export interface Family {
  id: string;
  name: string;
}

// `birth_date` existe en el backend pero es un dato sensible que acá no se usa,
// así que ni se mapea.
export interface Child {
  id: string;
  alias: string;
}
