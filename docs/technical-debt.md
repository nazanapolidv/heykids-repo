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

## M4.5 — Exclusividad estructural de familia activa para CHILD

**Estado:** Pendiente de refuerzo estructural.

Durante M4.5 se verificó que los flujos de negocio actuales no ofrecen una operación para incorporar un menor existente a una segunda familia.

Los servicios de autorización rechazan las situaciones en las que un menor posee más de una familia activa, evitando conceder permisos de comunicación ante un contexto familiar ambiguo.

Sin embargo, la restricción de PostgreSQL sobre FamilyMembership garantiza únicamente la unicidad de (family, user). No impide físicamente que una identidad CHILD tenga membresías activas en dos familias diferentes.

Antes de incorporar nuevas operaciones de alta, traslado o reactivación de membresías infantiles, se deberá diseñar y validar una garantía estructural de exclusividad, contemplando la concurrencia y los cambios de estado de las familias.

La solución debe conservar la posibilidad de que una identidad ADULT pertenezca a múltiples familias.

**Alcance del cierre funcional de M4.5:** los flujos actuales y la autorización fail-closed están validados. La exclusividad física ante escrituras directas sobre PostgreSQL no se considera implementada.
