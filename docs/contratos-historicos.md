# Contratos históricos implementados

## Identidades y evidencia

Una serie se identifica por `(proveedor, sistema, id)`; el ID es texto y conserva sus ceros. Una consulta añade canal y parámetros normalizados. Un recurso conserva clave, SHA-256, versión y procedencia exacta del almacén. La firma estadística depende del descriptor, su algoritmo y metodología. La versión nativa del proveedor, cuando exista, es un campo separado.

Cobertura solicitada, anunciada y entregada son conceptos diferentes. Un catálogo observado hoy no acredita su vigencia en otra fecha. Los desconocidos son `None`; metadata original, normalizada, evidencia y procedencia permanecen separadas. No se certifican equivalencias ni comparabilidad por semejanza de nombres.

## Banxico IQY: HIST-002 e HIST-003

`from siei import banxico_iqy` expone `clave`, `validar`, `metadatos`, `describir`, `obtener` y `a_dataframe`. El módulo procesa una serie mensual con el HTML observado y `HTMLParser` estándar. HTTP 200 y MIME Excel no acreditan contenido válido. Institución, identidad, campos, fechas, duplicados, tabla inequívoca y cobertura se comprueban antes de aceptar.

`obtener(serie, inicio=..., fin=..., completo=True, almacen=..., **opciones)` utiliza el almacén actual. `completo=True` exige el intervalo solicitado; `False` admite exactamente la intersección con la disponibilidad anunciada, sin huecos ni imputación. La política se revalida también en caché/offline y no cambia la clave de consulta. Esta clave distingue IQY de REST y conserva los parámetros fijos del contrato observado. `version=2` no es una base estadística.

`a_dataframe(..., numerico=False)` conserva cifras textuales y periodos originales; la conversión Float64 optativa aplica las reglas de precisión compartidas. El título no se divide para inventar ciudad o genérico. Geografía y versión nativa permanecen desconocidas. Los avisos generales publicados, incluido el observado en SP1, se conservan. El descriptor determinista es `banxico.iqy.mensual.decimal.v1`.

HIST-003 verificó cinco originales existentes, 480 observaciones locales y 144 de control, con coincidencia Decimal exacta de 624 pares frente a exportaciones alternativas archivadas. Las locales entregan enero de 2001–diciembre de 2010 con referencia 2Q diciembre de 2010; SP1 entrega enero de 2001–diciembre de 2012 con referencia 2Q julio de 2018. No son sustitutos. Se probaron snapshots temporales y offline. Esta evidencia archivada no es una nueva adquisición en línea ni acredita formatos, frecuencias, marcadores o revisiones no observados.

## Catálogo multiproveedor: HIST-004

`catalog_sources` contiene normalizadores puros para CL_INDICATOR INEGI, nodos INPC112, lista REST Banxico y controles input/label de directorios Banxico. `normalizar_recurso(recurso, almacen=..., fuente=..., **contexto)` verifica primero la referencia pública del almacén. Los normalizadores de bytes comprueban coherencia de la procedencia declarada y marcan `verificada_en_almacen=False`; no certifican que esa referencia exista.

`catalog.construir_historico` (también `construir_catalogo_historico` desde la raíz) combina por identidad, conservando contextos, originales, procedencias y evidencia. Las discrepancias no se sobrescriben: se registran como conflictos y los campos normalizados sin valor único quedan desconocidos. Los vínculos entre original y procedencia se conservan mediante hashes. CL_UNIT y CL_FREQ contienen códigos auxiliares y no son catálogos de series para este normalizador.

Se reutiliza `buscar`, con filtros anteriores intactos y compatibilidad `RUTA_BIE`/`DESCRIPCIÓN ÁREA`. Contextos comunes `ruta`/`geografia` contradictorios con sus equivalentes legacy se rechazan. Ambos filtros deben coincidir dentro del mismo contexto.

Los nuevos argumentos `intervalo=(YYYY-MM, YYYY-MM)` y `modo_temporal` aplican sobre cobertura **anunciada**, inclusive: `exacta` exige mismos extremos, `interseccion` algún solapamiento y `completa` que la fuente anuncie todo el intervalo. Una cobertura desconocida no pasa el filtro. El argumento anterior `periodo` mantiene su semántica. El filtro no acredita ausencia de huecos o NA en observaciones.

La muestra empírica Banxico de esta ronda es CP103: 421 controles explícitos, 421 IDs únicos y sus contextos. No se heredan frecuencia, geografía o base del encabezado global a fichas que no los acreditan. No es el universo histórico completo, una comprobación REST ni un catálogo de todas las revisiones pasadas. No hubo nuevas descargas.

## Coordinador secuencial: HIST-005

`acquisition.crear_plan(tareas)` fija una secuencia no vacía. Cada tarea contiene `clave`, `consulta={proveedor,sistema,canal,parametros}` y `validacion` con versión explícita. El orden de tareas forma parte del plan; el orden de claves JSON no cambia la identidad. No incluir credenciales, URL autenticadas o callbacks en datos serializados.

`ejecutar` recibe plan, almacén, ruta absoluta de progreso y callbacks `adquirir(tarea, almacen)->Recurso` y `validar(tarea,recurso)`. Los callbacks estadísticos corresponden al contrato de validación registrado. Antes de completar se comprueba almacén, clave, integridad y validación. No hay registro universal de proveedores ni descarga concurrente.

Estados: pendiente, en_curso, completada, espera_reintento, bloqueada y fallida. Se persisten progreso atómico y un bloqueo por trabajo. `max_intentos` cuenta intentos iniciados, incluidos los interrumpidos. El presupuesto y la versión de política se preservan al reanudar. El reintento solo se considera para causas tipificadas de conexión/HTTP y mediante callback explícito; no hay reglas universales para HTTP 400/429 ni límites REST trasladados a IQY. Tras un fallo definitivo o bloqueo no se inician nuevas adquisiciones del trabajo; pueden reconciliarse recursos ya existentes sin red, conservando estados terminales. Reloj y espera pueden sustituirse en pruebas.

Cada tarea tiene un checkpoint operativo `trabajo_*`, creado con snapshot/historico/validar_recurso públicos. Protege el recurso exacto incluso si luego cambia la caché. Si una interrupción ocurrió tras adquirir y antes de registrar progreso, se reconcilia el checkpoint o recurso local validado. Corrupción, checkpoint registrado ausente o referencia discrepante detienen la recuperación; no se sustituyen automáticamente.

El snapshot científico final se separa del progreso. Una ejecución incompleta solo puede generar un snapshot parcial explícito con `permitir_parcial=True`, identificado como tal. El recibo final conserva alcance, ruta relativa del Path público retornado y SHA-256. Un snapshot parcial registrado conserva su alcance histórico aunque después se reconcilien más recursos: ampliar esa entrega exige otro nombre explícito. Un snapshot ajeno no se adopta. Desde Ronda 05, el progreso v2 persiste intención y marcador técnico antes del snapshot. La entrega incluye recursos científicos más el marcador; el recibo los distingue. Se reconcilia únicamente correspondencia exacta de ejecución, plan, referencias, procedencia y alcance. Snapshots antiguos sin intención ni recibo siguen bajo revisión manual. Véase [ADR-003](adr/003-finalizacion-recuperable.md).

La ejecución automática validada inicialmente usa proveedores simulados. Una prueba de integración adicional usa IQY sintético, catálogo y el mismo almacén, sin servicio real. Para usar proveedores en línea o el almacén compartido hace falta autorización específica. Véase [ADR-002](adr/002-checkpoints-operativos.md).

## Relaciones y revisión de contratos

`from siei import lineage` expone las relaciones documentales y el linaje técnico separados. Esquemas, APIs, cardinalidades, incertidumbre y límites se especifican en [HIST-006](HIST-006.md). No ejecuta empalmes.

API-001 revisó directamente IQY, catálogo y coordinador y sus regresiones: políticas estricta/disponible también en caché/offline, mallas mensuales sin huecos, consulta distinta de serie/base; identidades compuestas, evidencia/conflictos y contextos sin mezclar, filtros sobre cobertura anunciada y compatibilidad INEGI; planes deterministas, límites terminales y checkpoints exactos. No se acreditó un defecto adicional en IQY/catálogo que justificara cambiar su API. El cambio semántico deliberado es la finalización recuperable documentada en ADR-003. La integración de proveedores sigue probada con transporte sintético y evidencia archivada, sin adquirir estadísticas nuevas.
