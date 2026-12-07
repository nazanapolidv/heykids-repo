# HeyKids! — Riesgo residual de dependencias Mobile

Fecha: 2026-12-07
Estado: Remediación parcial validada
Checkpoint: e6423a2

## 1. Contexto

En el marco de la preparación del entorno de producción
académico, se realizó una auditoría de dependencias de
Backend, Web y Mobile.

Se priorizaron las correcciones compatibles con el stack
existente, preservando la estabilidad funcional del sistema.

## 2. Resultados Mobile

- Hallazgos iniciales: 51.
- Hallazgos posteriores: 39.
- Vulnerabilidades críticas: 0.
- Vulnerabilidades altas: 5.
- Vulnerabilidades moderadas: 34.
- Vulnerabilidades bajas: 0.
- Hallazgos excluyendo devDependencies: 24.

Los conteos incluyen dependencias afectadas indirectamente.

## 3. Dependencias corregidas

- cross-spawn
- ws
- brace-expansion
- node-forge
- terser
- postcss
- Cadena vulnerable de TypeScript ESLint

Se incorporó un override temporal de PostCSS 8.5.34,
limitado a @expo/metro-config@54.0.17.

## 4. Dependencias pendientes

| Paquete | Severidad | Avisos propios |
|---|---|---:|
| decode-uri-component | Alta | 2 |
| image-size | Alta | 2 |
| tar | Alta | 21 |
| glob | Moderada | 2 |
| minimatch | Moderada | 2 |

La aplicabilidad de los hallazgos al APK distribuido
deberá evaluarse antes de su liberación.

## 5. Decisión técnica

Se posterga la migración de Expo SDK 54 a una versión
posterior debido a conflictos de dependencias peer,
riesgos de regresión y proximidad de la entrega académica.

Se conserva Expo 54.0.38 y React Native 0.81.5.

Esta decisión no implica considerar las vulnerabilidades
restantes como corregidas.

## 6. Evidencia de validación

- Instalación limpia con npm ci: correcta.
- Jest: 217/217 tests aprobados.
- TypeScript: sin errores.
- Expo lint: correcto.
- Expo Dependency Check: correcto.
- Expo Doctor: 18/18 controles aprobados.
- Exportación Android mediante Metro: correcta.
- Compilación nativa y validación del APK: pendientes.

## 7. Controles compensatorios

- Acceso restringido mediante whitelist de IP públicas.
- Firewall con política restrictiva.
- Comunicación mediante HTTPS y WSS.
- Separación de staging y producción.
- Utilización exclusiva de datos sintéticos.
- Entorno destinado a evaluación académica.
- Herramientas de desarrollo sin exposición pública.
- Compilación desde código y recursos confiables.
- Instalaciones reproducibles mediante lockfile.
- Prohibición de actualizaciones forzadas de dependencias.

Los controles de infraestructura deberán implementarse
y verificarse antes de habilitar producción.

La whitelist no mitiga directamente las vulnerabilidades
del cliente Mobile ni del proceso de compilación.

## 8. Condiciones y seguimiento

La postergación se limita a la entrega académica.
No se autoriza la apertura general al público ni el uso
con menores reales bajo esta evaluación.

Antes de distribuir el APK se deberá comprobar la
exposición efectiva de las dependencias vulnerables,
especialmente en navegación y procesamiento de URI.

Después de la entrega se retomará la migración de Expo,
la remediación de dependencias y la auditoría integral.

## 9. Estado de aceptación

Postergación de migración: acordada.
Aceptación definitiva de riesgos: pendiente de evaluación.
Apertura a producción pública: no autorizada.
