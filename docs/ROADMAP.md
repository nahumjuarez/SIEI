# Programa histórico de SIEI

Estado de Ronda 04, implementación local para revisión. La versión declarada sigue siendo 0.2.0; el wheel B0 no representa automáticamente los cambios nuevos.

| ID | Estado | Criterio / límite |
|---|---|---|
| HIST-000 | Concluida | Auditoría aceptada. |
| CON-001 | Concluida | Cierre técnico y B0 aprobados por el responsable. |
| HIST-001 | Concluida para IQY inicial | Cinco originales y errores caracterizados; no acredita formatos no observados. |
| HIST-002 | Implementado; integración local | Una serie mensual, cobertura explícita, descriptor y caché/offline. Sin consultas nuevas. |
| HIST-003 | Validado con originales archivados | 624 pares exactos; snapshot temporal y offline. No es nueva adquisición en línea. |
| HIST-004 | Implementado; alcance acotado | Cuatro normalizadores y buscador existente; CP103: 421 IDs. No exhaustividad histórica. |
| HIST-005 | Implementado y probado secuencialmente en Windows | Proveedores simulados, checkpoints y progreso. Recuperación final sin recibo requiere revisión. |
| HIST-006 | Diseño preparado | [Relaciones y linaje](HIST-006.md); implementación pospuesta hasta revisar esquema de identidad. |
| HIST-007 | Pendiente | Revisar interfaces, fallos residuales, cobertura defensiva/POSIX y entorno de herramientas; evaluar 0.3.0 y validar un artefacto nuevo antes de publicar. |

## B0 y ramas

B0 aprobado: `860e58955eb92698f77feff718dda198ddd38f07`. Su wheel 0.2.0 fue validado en Ronda 03; las ramas B0 y main permanecen intactas.

Ramas locales desde B0: `desarrollo/hist-002-iqy`, `desarrollo/hist-004-catalogo`, `desarrollo/hist-005-adquisicion`. Integración secuencial en `integracion/ronda-04-historicos`, en worktree externo independiente, tras controles individuales. No se integra hacia main ni se publica.

## Dependencias y próximos cierres

HIST-002 y HIST-004 se desarrollaron independientemente. HIST-003 valida HIST-002. HIST-005 acepta callbacks con contratos explícitos y no necesita un catálogo completo para planes con IDs conocidos; su adopción en línea requiere revisar contratos y autorización de adquisiciones. HIST-006 depende de revisar identidad/metadata de HIST-004 y evidencia de HIST-003.

HIST-007 deberá fijar referencia limpia de integración, revisar la API y límites, comprobar el entorno de herramientas con pip-audit y corregir avisos aplicables mediante cambios autorizados, validar artefacto instalado y decidir versión candidata. La publicación requerirá autorización separada.

La reinterpretación de descriptores INPC antiguos sigue siendo un trabajo independiente: no se han migrado índices, originales ni snapshots. La investigación de catálogos no certifica el universo histórico de las fuentes.
