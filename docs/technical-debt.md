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

### Revisión del 10/11/2026

Con el tiempo los avisos crecieron a 42 (7 bajos, 21 moderados, 13 altos, 1 crítico). Se aplicó `npm audit fix` **sin** `--force`: solo cambia el `package-lock.json`, dentro de los rangos ya declarados y del mismo SDK 54 (`expo` 54.0.37 → 54.0.38). Lo que corre en el teléfono casi no cambia: además del parche de Expo, `@react-navigation/core` 7.21 → 7.24. El resto son herramientas de desarrollo y build.

Resultado: **32 avisos (7 bajos, 19 moderados, 6 altos, 0 críticos)**. Se cerraron el crítico (`shell-quote`) y los altos de `undici`, `node-forge`, `js-yaml`, `source-map-js`, `@xmldom/xmldom`, `compression` y `@react-navigation/core`.

Verificado después del cambio: `tsc`, lint, 166 pruebas, `expo-doctor` 18/18, `expo export` para Android e iOS, y la app en Expo web contra el backend local (sesión restaurada, pestañas, chat y envío).

Los 32 restantes solo se cierran cambiando de SDK (npm llega a proponer *bajar* a Expo 52, lo que no corresponde). Los altos que quedan:

| Paquete | Llega por | Cuándo corre |
|---|---|---|
| `image-size`, `postcss` | Metro / `@expo/metro-config` | Al compilar, en la máquina de desarrollo |
| `brace-expansion` 1.x | `eslint` | Solo lint |
| `query-string` → `decode-uri-component` | `expo-router` 6 | En la app: parseo de URLs (enlaces). Riesgo: denegación de servicio con una URL armada |

Los moderados y bajos son del CLI de Expo, la configuración de builds y Jest.

**Pendiente:** el SDK vigente de Expo es el 58 (`latest`); el proyecto usa el 54. Cerrar el resto requiere migrar de SDK (React Native, `expo-router` y módulos nativos cambian de versión mayor), con la guía de migración de cada SDK intermedio y pruebas en dispositivo.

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
