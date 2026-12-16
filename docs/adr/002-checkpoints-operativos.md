# ADR-002: referencias exactas mediante checkpoints operativos

Estado: implementada en Ronda 04; revisión de integración local pendiente.

## Problema y alternativas

La caché vigente puede cambiar después de que una tarea consume un recurso. Guardar solo clave o hash no recupera toda la procedencia exacta. Añadir un segundo almacén o depender de métodos privados duplicaría responsabilidades. Cambiar globalmente storage.py para el coordinador tampoco es necesario para el alcance inicial.

## Decisión

Crear un checkpoint interno por plan/tarea mediante `Almacen.snapshot`, recuperar con `historico` y validar con `validar_recurso`. Usar nombres deterministas; el plan incluye consulta y contrato/version de validación. Los checkpoints son protección operativa de recursos y permanecen separados del manifiesto de progreso y del snapshot científico final.

El progreso contiene referencias exactas y estados, no originales. Reconciliar solo recursos íntegros y validados; nunca sustituir una referencia ya registrada por el caché actual. El snapshot científico final utiliza un recibo de alcance/huella del Path retornado por la API pública; no se adopta uno ajeno.

## Consecuencias

Se conserva el almacén existente y no cambia su contrato. Se generan snapshots operativos adicionales que no deben confundirse con entregas científicas ni borrarse automáticamente. Para finalizaciones nuevas, [ADR-003](003-finalizacion-recuperable.md) permite reconciliar el recibo mediante intención y marcador persistentes; los casos antiguos sin intención siguen requiriendo revisión. Las tareas protegidas no se readquieren. No se promete una sola petición HTTP por tarea bajo cualquier fallo.

Pruebas: caché actualizada, interrupciones antes/después de adquirir/checkpoint/progreso, corrupción, discrepancia, presupuesto, snapshot ajeno/alterado y reloj simulado. Reconsiderar una API pública adicional de referencias solo si se demuestra una necesidad que los checkpoints no satisfagan.
