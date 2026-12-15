# Programa histórico de SIEI

Estado de Ronda 02. La investigación de fuentes no implica cobertura histórica exhaustiva ni autorización para adquirir o publicar datos.

| ID | Estado | Criterio de cierre / dependencia |
|---|---|---|
| HIST-000 | Concluida | Auditoría y diagnóstico aceptados. |
| CON-001 | Implementación local; revisión y artefacto pendientes | R-001 a R-004, regresiones, documentación, originales preservados y artefacto verificado. |
| HIST-001 | Concluida para alcance IQY inicial | Cinco originales, 624 pares y errores caracterizados; no acredita multiserie u otras frecuencias. |
| HIST-002 | Preparación de contrato concluida; implementación pendiente | Desde B0: adaptador IQY de una serie mensual, evidencia existente, cobertura explícita y offline. |
| HIST-003 | Pendiente | Validar HIST-002 contra originales y canal alternativo; no confundir pruebas sintéticas con evidencia empírica. |
| HIST-004 | Contrato preparado; implementación pendiente | HIST-004.1 concluida como investigación inicial; desde B0, normalizadores y catálogo común sobre el buscador actual. |
| HIST-005 | Diseño preparado; implementación pendiente | Desde B0: coordinador secuencial probado con simulaciones; depende de contratos de adaptadores, no necesariamente del catálogo completo. |
| HIST-006 | Pendiente | Relaciones y linaje con evidencia, cardinalidad e incertidumbre; sin equivalencias automáticas. Usa resultados de HIST-003/HIST-004. |
| HIST-007 | Pendiente | Consolidación y publicación controlada de fases históricas, artefactos y revisión; publicar requiere autorización separada. |

## Referencia común B0

No aprobada mientras falte construir y verificar el artefacto. Requiere commit exacto, árbol limpio, R-001 a R-004 resueltos, suite completa y archivadas, calidad, snapshots preservados, documentación revisada y wheel instalado/probado en entorno independiente.

Después de aprobar B0 se proponen ramas y worktrees independientes para HIST-002, HIST-004 e HIST-005. Cada árbol tendrá entorno propio y almacenes temporales; un único responsable coordinará cambios de contratos compartidos. No se han creado esos worktrees.

## Preparación paralela

HIST-002: separar intervalo solicitado, anunciado y entregado, referencia recibida y versión del servicio; usar fixtures externos existentes sin redistribuirlos. HIST-004: identidad proveedor/sistema/ID, contextos múltiples y evidencia por campo; conservar RUTA_BIE y DESCRIPCIÓN ÁREA. HIST-005: plan canónico, estados persistidos, revalidación y reintentos acotados; no presumir que todo límite es HTTP 429 ni trasladar reglas REST a IQY.

## Actividades independientes pendientes

- Reinterpretación de descriptores históricos INPC: diseñar derivados nuevos con procedencia, sin modificar las referencias anteriores.
- Acordar recuperación pública de una referencia exacta para el coordinador; evitar dependencia de métodos privados del almacén.
- Definir política explícita de cobertura parcial IQY antes de integrar HIST-002.
- Autorizar herramientas de construcción faltantes y verificación del wheel antes de proponer B0 aprobado.
