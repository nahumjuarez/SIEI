# HIST-006: relaciones y linaje (diseño, sin implementación)

Una relación no sustituye IDs ni autoriza empalmes. Se distinguirán reexpresión, sucesión, división, fusión, cambio metodológico y equivalencia candidata. El consumidor decide comparabilidad científica.

Registro mínimo propuesto: id estable del registro; tipo; extremos origen/destino como listas de identidades (proveedor,sistema,id), referencias exactas opcionales por extremo; dirección; alcance temporal con frecuencia/convención explícitas; cardinalidad; evidencia de recursos (clave,sha256,version,localizador); estado de verificación; responsable/fecha de revisión cuando exista; versión del esquema; metadatos originales; parámetros de transformación cuando corresponda.

Estados: candidato, verificado o rechazado. Sin evidencia suficiente, mantener candidato o desconocido, nunca promover por semejanza textual. Una revisión no modifica silenciosamente registros anteriores: generar una nueva versión con procedencia.

Reexpresión registra fórmula y periodo de referencia, sin afirmar cambio de canasta ni crear ID oficial ficticio. Sucesión no implica igualdad de cifras; división/fusión admiten cardinalidades uno-a-varios y varios-a-uno; cambio metodológico puede ocurrir conservando ID. Equivalencia candidata no es equivalencia certificada. Cada relación incluye límites de comparabilidad y evidencia específica.

Invariantes futuras: extremos existentes en esquema HIST-004; cardinalidad consistente con listas únicas; no ciclos donde la semántica lo prohíba; intervalos coherentes; evidencia por afirmación; desconocidos explícitos; referencias exactas no sustituidas por caché actual; ninguna transformación automática por registrar una relación.

La implementación espera la revisión del esquema HIST-004 y los contratos de HIST-002/HIST-003. Pruebas propuestas: extremos homónimos entre proveedores, cambios metodológicos con mismo ID, relaciones múltiples, evidencia faltante, revisión versionada y reproducción de linaje desde snapshots sin red. No incorporar ingredientes, nutrición ni decisiones particulares de investigaciones consumidoras.
