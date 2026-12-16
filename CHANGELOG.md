# Cambios

## 0.3.0 — candidata de publicación, 2026-12-16

### Capacidades

- Adquisición IQY mensual de Banxico con validación de identidad, frecuencia, referencia estadística y cobertura explícita.
- Catálogo histórico multiproveedor con contextos, procedencia, evidencia, conflictos e incertidumbre explícita.
- Coordinación secuencial de adquisiciones mediante planes deterministas, checkpoints y referencias exactas.
- Recuperación de finalización interrumpida mediante progreso v2, identidad de ejecución, intención persistente y registros exactos.
- Relaciones estadísticas documentales y linaje técnico de recursos y transformaciones declaradas.

### Correcciones y compatibilidad

- Validación estricta de cardinalidades enteras en relaciones estadísticas, rechazando booleanos, flotantes y registros inconsistentes.
- Dos pruebas de regresión para construcción y lectura de relaciones.
- Integración continua en Windows y Ubuntu 24.04 con Python 3.13.5.
- Sin cambios en las dependencias de ejecución respecto a B0.
- Los recibos v1 registrados conservan lectura. Los snapshots nuevos incorporan un marcador técnico diferenciado de las tareas científicas.
- No se adoptan automáticamente snapshots ambiguos ni se infieren equivalencias estadísticas.

### Validación

- Ronda 06: cinco consultas IQY reales, 624 pares Decimal coincidentes con originales archivados y recuperación offline sin consultas adicionales.
- Ronda 07: 268 pruebas aprobadas sin omisiones en Windows y cobertura con ramas del 88.1176 %.
- CI: 261 pruebas aprobadas y siete pruebas archivadas omitidas en cada plataforma.
- Preservación verificada de los 961 archivos del almacén compartido.
- Construcción definitiva y validación del wheel pendientes de evidencia independiente.

### Límites

- Sin adquisiciones estadísticas nuevas durante la Ronda 07.
- Sin empalmes automáticos, migraciones históricas ni decisiones metodológicas de consumidores.
- No se acredita durabilidad ante cortes eléctricos, compatibilidad con macOS ni unidades de red.

## 0.2.0 — B0

Artefacto validado en Ronda 03. Sus bytes, originales, snapshots y referencia Git permanecen conservados.
