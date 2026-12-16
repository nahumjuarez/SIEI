# ADR-003: intención persistente y marcador de finalización

Estado: implementada y validada localmente en Windows, Ronda 05.

## Problema

Entre publicar el snapshot científico y persistir su recibo podía quedar una entrega sin recibo. El nombre y las referencias simples no distinguen una colisión ajena ni toda la procedencia legacy. No se modifica storage.py ni se introduce otra persistencia.

## Decisión

El progreso v2 añade UUID de ejecución e intención persistente: plan, nombre, alcance, tareas y referencias exactas con huellas de los registros inmutables completos retornados por `validar_recurso`. Antes del snapshot se protege un recurso JSON técnico mediante `obtener`, `snapshot` e `historico`, en checkpoint `finalizacion_HASH`, y se persiste su referencia en el progreso.

La entrega final contiene los recursos de datos más ese marcador técnico explícito. El recibo distingue `tareas` científicas y `marcador`. Es un cambio aditivo deliberado en el alcance del snapshot: no debe contarse el marcador como una observación o fuente estadística.

Al reanudar se valida intención, marcador y cada recurso histórico, sin sustituirlo por caché actual. Si falta el snapshot se crea; si existe, solo se acepta contenido y alcance exactos, incluido el marcador. Corrupción, versión, procedencia o ámbito discrepantes detienen la recuperación. No se sobrescribe un snapshot. El recibo se persiste después y su repetición es idempotente.

## Compatibilidad y límites

Se leen progresos v1 y recibos registrados sin marcador; únicamente puede actualizarse el JSON operativo. Un snapshot antiguo sin recibo ni intención acreditable continúa bajo revisión manual. Un recibo parcial anterior se valida con su propio marcador aunque exista una intención posterior interrumpida. Ampliar el alcance exige otro nombre.

La correspondencia e integridad no prueban autoría criptográfica frente a un escritor malicioso. Se comprobaron excepciones en límites de escritura y terminaciones reales de procesos antes/después del snapshot y antes del recibo. No se acredita durabilidad ante corte eléctrico ni ejecución POSIX. La atomicidad es por archivo, no una transacción global.
