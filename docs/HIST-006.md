# HIST-006: relaciones estadísticas y linaje técnico

Implementado en `siei.lineage`, con registros JSON y recursos derivados versionados, sin dependencias nuevas. Una relación no sustituye identidades ni autoriza empalmes. El consumidor decide comparabilidad científica.

## Relaciones documentales

`crear_relacion(tipo, origen, destino, *, estado="candidato", alcance=None, evidencia=(), revision=None, observaciones="", parametros=None)` crea una afirmación dirigida con ID SHA-256 determinista. Los extremos son listas de identidades exactas `{proveedor, sistema, id}` de HIST-004; el ID conserva texto y ceros. `construir_relaciones(registros, *, catalogo)` exige que todas existan en el catálogo y conserva únicamente las identidades usadas como contexto autocontenido.

Tipos: `reexpresion`, `sucesion`, `division`, `fusion`, `cambio_metodologico`, `equivalencia_candidata`. División exige 1→N (N>=2), fusión N→1 y los demás 1→1. No se repiten identidades dentro de un extremo. Reexpresión admite mismo ID y exige `parametros={formula, referencia, ...}` explícitos; la fórmula se documenta, nunca se ejecuta. No se infieren cambios de canasta, equivalencias o cobertura.

Estados: `candidato`, `desconocido`, `verificado`, `rechazado`. Verificado exige revisión `{responsable, fecha}` con zona horaria y evidencia documental completa. Es una declaración externa de revisión humana; el módulo no certifica su veracidad. `equivalencia_candidata` nunca admite estado verificado.

`alcance=None` conserva desconocimiento. Un alcance explícito contiene `desde`, `hasta`, `frecuencia` y convención `inclusiva`. Los límites ISO anual, mensual o diario deben tener igual precisión y orden válido. No se deduce una malla desde el texto de frecuencia.

Cada evidencia contiene `{documento, localizador, recurso}`; los desconocidos son `None`. Una referencia documental simple contiene `{clave, sha256, version}`; `version=None` representa históricos sin identificador explícito. Las referencias declaradas no acreditan existencia física. Las observaciones y parámetros conservan límites metodológicos. No se inventan relaciones empíricas a partir del directorio CP103.

Los duplicados exactos se deduplican; declaraciones diferentes permanecen. Se enumeran estados contradictorios de una misma afirmación y sucesiones opuestas con intervalos contemporáneos comparables. Intervalos desconocidos o de distinta frecuencia/precisión no permiten inferir oposición temporal. No se impone un DAG general; tampoco se pretende detectar toda contradicción científica.

## Persistencia y lectura

`guardar_relaciones(clave, documento, *, almacen, recursos=())` valida y guarda un derivado local con actualización explícita, sin ignorar argumentos por TTL. `recursos` permite aportar evidencia física validada del mismo almacén: debe corresponder a referencias simples declaradas. La metadata distingue estos registros comprobados de referencias solamente declaradas. Contenido idéntico es idempotente; un cambio conserva una nueva versión y los snapshots anteriores.

`leer_relaciones(bytes)` valida el documento autocontenido `siei.relaciones.v1` sin red ni catálogo móvil. Rechaza IDs, conflictos o esquemas alterados, claves JSON duplicadas y datos no finitos. Los registros individuales usan `siei.relacion.v1`.

## Linaje técnico

`registrar_linaje(clave, *, insumos, resultado, transformacion, almacen)` valida recursos reales del mismo almacén y fija sus registros inmutables completos. Conserva dos versiones de una misma clave y deduplica registros exactos; rechaza resultado idéntico a un insumo. `transformacion={nombre, version, parametros}` describe código y parámetros, sin ejecutar la transformación. `leer_linaje(bytes)` valida `siei.linaje.v1` offline.

El linaje técnico no demuestra relaciones estadísticas. Tampoco conserva automáticamente snapshots de todos los insumos, código o entorno: el llamador debe protegerlos para una reproducción completa. Los registros legacy conservan versión desconocida, sin reescribir originales.

Las pruebas usan fixtures sintéticos y almacenes temporales. La prueba optativa CP103 acredita únicamente fuente archivada→normalización→registro técnico y recuperación desde snapshot; no afirma sucesión o equivalencia empírica.
