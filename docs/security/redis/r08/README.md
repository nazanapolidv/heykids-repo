# HeyKids! — R08: Redis Logging and Monitoring

## Control documental

| Campo | Valor |
|---|---|
| Versión | 1.0 |
| Fecha | 2026-12-12 |
| Fase | F2.3 — Redis Hardening |
| Alcance | R08 |
| Estado | Candidato validado en QA |
| Baseline backend | 6e1b28205955942ddf5611eeecd3b55b839d5690 |
| Comprobaciones R08 aceptadas | 523 |
| Comprobaciones acumuladas | 1180 |

## Objetivo

Reducir la exposición de información sensible en los registros
de Redis y del backend, incorporar observabilidad operativa y
detectar condiciones de indisponibilidad o agotamiento de recursos.

El monitoreo de infraestructura es independiente de las alertas
funcionales de HeyKids!.

## Contenido

- [Arquitectura](architecture.md)
- [Operación y despliegue previsto](operations.md)
- [Resultados de validación](validation.md)
- [Riesgos residuales](residual-risks.md)
- [Configuraciones candidatas](config/)
- [Componentes y pruebas](monitoring/)
- [Procedencia de componentes](SOURCES.tsv)
- [Manifiesto de integridad](SHA256SUMS)

## Estado de despliegue

Los componentes fueron validados experimentalmente en Ubuntu
local mediante infraestructura descartable.

Este paquete no instala servicios, no crea usuarios, no aplica
configuraciones de Redis y no modifica staging automáticamente.

Las identidades definitivas, las rutas operativas, los launchers
privilegiados y las unidades systemd deberán materializarse y
validarse en R11.

R09 y R10 permanecen pendientes.

## Verificación

Desde el directorio que contiene este README:

    sha256sum --check SHA256SUMS

Desde el directorio principal del paquete:

    python3 -B run_tests.py

El ejecutor prepara un workspace temporal con los módulos,
las pruebas, la política JSON y las muestras históricas que
requiere la suite original.

La suite aceptada contiene 164 pruebas permanentes.
Los 20 archivos Python originales permanecen intactos.

Las configuraciones versionadas se conservan en config/.
Las muestras históricas sanitizadas se encuentran en fixtures/.
El ejecutor no modifica esos archivos ni conserva copias
temporales después de finalizar normalmente.

Los manifiestos y registros experimentales originales permanecen
en el workspace QA. Este paquete no contiene credenciales reales,
logs crudos ni volcados de datos de usuarios.


## Fixtures de replay Redis

El ejecutor también reproduce el directorio histórico de
muestras del recolector Redis, necesario para la prueba
test_real_qa_sample_replay.

Las muestras se conservan en fixtures/redis-r08-collector-live-samples/.
Su procedencia se registra en SOURCES.tsv.
