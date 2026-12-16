# Programa histórico de SIEI

Estado de Ronda 07, candidata 0.3.0 para publicación. Validación de fuentes y CI multiplataforma aprobadas; construcción y validación del artefacto definitivo pendientes. El wheel B0 0.2.0 permanece como referencia independiente.

| ID | Estado | Criterio / límite |
|---|---|---|
| HIST-000 | Concluida | Auditoría aceptada. |
| CON-001 | Concluida | Cierre técnico y B0 aprobados por el responsable. |
| HIST-001 | Concluida para IQY inicial | Cinco originales y errores caracterizados; no acredita formatos no observados. |
| HIST-002 | Implementado; integración local | Una serie mensual, cobertura explícita, descriptor y caché/offline. Sin consultas nuevas. |
| HIST-003 | Validado con originales archivados | 624 pares exactos; snapshot temporal y offline. No es nueva adquisición en línea. |
| HIST-004 | Implementado; alcance acotado | Cuatro normalizadores y buscador existente; CP103: 421 IDs. No exhaustividad histórica. |
| HIST-005 | Implementado y probado secuencialmente en Windows | Proveedores simulados, checkpoints y progreso. Intención persistente y marcador permiten reconciliar finalizaciones nuevas; legacy sin intención requiere revisión. |
| HIST-006 | Implementado y probado | [Relaciones y linaje](HIST-006.md), revisión documental explícita; sin empalmes ni equivalencias inferidas. |
| HIST-007 | Cierre técnico aprobado; artefacto pendiente | Validación completa de fuentes en Windows y CI en Windows y Ubuntu 24.04. Construcción reproducible, validación no editable y publicación pendientes. |

## B0 y ramas

B0 aprobado: `860e58955eb92698f77feff718dda198ddd38f07`. Su wheel 0.2.0 fue validado en Ronda 03; las ramas B0 y main permanecen intactas.

Ramas locales desde B0: `desarrollo/hist-002-iqy`, `desarrollo/hist-004-catalogo`, `desarrollo/hist-005-adquisicion`. Integración secuencial en `integracion/ronda-04-historicos`, en worktree externo independiente, tras controles individuales. No se integra hacia main ni se publica.

## Dependencias y próximos cierres

HIST-002 y HIST-004 se desarrollaron independientemente. HIST-003 valida HIST-002. HIST-005 acepta callbacks con contratos explícitos y no necesita un catálogo completo para planes con IDs conocidos; su adopción en línea requiere revisar contratos y autorización de adquisiciones. HIST-006 depende de revisar identidad/metadata de HIST-004 y evidencia de HIST-003.

HIST-007 deberá fijar referencia limpia de integración, revisar la API y límites, comprobar el entorno de herramientas con pip-audit y corregir avisos aplicables mediante cambios autorizados, validar artefacto instalado y decidir versión candidata. La publicación requerirá autorización separada.

La reinterpretación de descriptores INPC antiguos sigue siendo un trabajo independiente: no se han migrado índices, originales ni snapshots. La investigación de catálogos no certifica el universo histórico de las fuentes.

## Cierre Ronda 05

REC-001 e HIST-006 se integraron secuencialmente desde `70326aaa9a9bdf448a5cfe5febbe6eb3905b2d89`, en `integracion/ronda-05-consolidacion`. API-001 no acreditó defectos adicionales de IQY/catálogo. SEC-001 actualizó únicamente entornos nuevos a pip 26.3.1 y contrastó seis avisos únicos con PyPA/PyPI; no cambió dependencias runtime. QA Windows aprobó; WSL Ubuntu no operativo impidió acreditar POSIX. El informe externo conserva refs, comandos, métricas y hashes del artefacto, evitando una referencia circular del commit de construcción. No hay push, tags ni merge hacia main. El piloto real queda como propuesta separada sin ejecución.

## Cierre técnico de Ronda 07

- REV-001-01 corregido mediante validación estricta de cardinalidades y pruebas de regresión.
- CI aprobada en Windows y Ubuntu 24.04 con Python 3.13.5.
- Regresión completa de fuentes: 268 pruebas, cero fallos, cero errores y cero omisiones.
- Cobertura con ramas: 88.11761139739315 %.
- Almacén compartido: 961 archivos preservados, con huella idéntica antes y después de las pruebas.
- Sin adquisiciones estadísticas nuevas.
- Referencia técnica validada: fafdf84a3b8c1169372d4744fa439f4ff167132d.
- Evidencia CI: https://github.com/nahumjuarez/SIEI/actions/runs/49702915600

Pendientes: construcción reproducible del artefacto definitivo, regresión no editable, reproducción independiente del piloto R06, revisión del pull request e integración autorizada en main.

La publicación requiere autorización expresa.
