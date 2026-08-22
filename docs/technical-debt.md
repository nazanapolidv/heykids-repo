# Deuda técnica

## Dependencias Mobile

Durante la preparación inicial del entorno Mobile, `npm audit` reportó:

- 10 vulnerabilidades moderadas.
- 9 vulnerabilidades altas.

Los hallazgos corresponden principalmente a dependencias transitivas del ecosistema Expo/Metro.

El proyecto actualmente:

- instala correctamente mediante `npm ci`;
- pasa `npm run lint`;
- supera 18/18 comprobaciones de `expo-doctor`.

No se ejecutó `npm audit fix --force`, debido a que propone una actualización mayor de Expo con posibles breaking changes.

## Acción requerida antes de staging/producción

Antes de publicar la aplicación se deberá:

1. Ejecutar nuevamente `npm audit`.
2. Revisar la versión vigente de Expo SDK.
3. Realizar una actualización controlada de dependencias.
4. Ejecutar `expo-doctor`.
5. Ejecutar lint y pruebas.
6. Generar y validar los builds correspondientes.
