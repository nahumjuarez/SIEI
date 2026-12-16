# Contratos y fronteras

## Responsabilidades

El proveedor interpreta el protocolo y valida identidad, referencia y cobertura. La validación numérica compartida separa texto original, Decimal canónico y Float64 derivado. El almacén conserva bytes y procedencia; el catálogo construye vistas de descubrimiento. El consumidor decide comparabilidad y transformaciones científicas.

`adquirir(headers) -> Descarga` entrega bytes y validadores de la misma respuesta. `validar(bytes)` rechaza contenido incompatible. `describir(bytes) -> dict` aporta metadata y, opcionalmente, firma estadística, algoritmo y metodología. La validación del proveedor se repite al recuperar caché/offline; HTTP 200 o un MIME no acreditan contenido estadístico.

## Persistencia

Los objetos se identifican por SHA-256; el índice operativo puede actualizarse. El historial fija bytes y procedencia. Un snapshot fija los Recurso efectivamente consumidos, no claves móviles. Se leen formatos de snapshot 1 y 2; las nuevas escrituras usan 2. No hay migración automática.

La escritura es atómica por archivo y existe un bloqueo global de escritor. Eso no equivale a una transacción indivisible entre objeto, historial e índice. Un fallo puede dejar elementos no vigentes, conservando el índice anterior. El bloqueo se mantiene durante la adquisición: comenzar la orquestación futura de forma secuencial.

## Identidad e incertidumbre

Una serie, una consulta, un canal y una versión estadística son entidades distintas. La firma depende de su algoritmo y de los campos que el descriptor incorpora; no demuestra comparabilidad científica ni reconstruye por sí sola una publicación pasada.

En INPC los títulos mezclan clasificación y nombres que contienen comas. Sin un nombre completo esperado, `generico=None` y `generico_verificado=False`; título/ruta conservan la evidencia. Con contexto se contrasta el sufijo literal del título, bajo la precondición de que el llamador obtuvo el nombre completo de una fuente verificada. El indicador booleano acredita ese contraste, no certifica una concordancia científica.

Los descriptores v2 reciben ese contexto en adquisiciones individuales y lotes. Caché y snapshots anteriores conservan sus descriptores v1. Una reinterpretación histórica posterior exige un trabajo independiente autorizado. Véase [ADR-001](adr/001-contexto-inpc.md).

## Capacidades históricas de Ronda 04

IQY tiene parser separado del REST Banxico y del árbol INPC, reutilizando el mismo almacén. El catálogo común preserva identidad proveedor/sistema/ID y contextos, sobre el buscador actual. El coordinador es secuencial: progreso operativo y checkpoints no sustituyen el snapshot científico.

Los contratos, evidencia y límites están en [contratos históricos](contratos-historicos.md), la decisión de checkpoints en [ADR-002](adr/002-checkpoints-operativos.md), y las relaciones implementadas en [HIST-006](HIST-006.md). No se han implementado empalmes automáticos ni un registro de proveedores en línea.
