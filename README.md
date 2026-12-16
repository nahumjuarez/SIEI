# SIEI

**Sistema de Información Económica para la Investigación**

Biblioteca de Python para adquirir, validar, conservar y reutilizar información económica de fuentes oficiales. Centraliza el almacenamiento de datos y sus versiones sin sustituir la metodología ni el código de cada investigación.

- Autor: Nahum Caleb Juarez Espinosa.
- Versión candidata: 0.3.0 (experimental; sin publicar).
- Licencia: [BSD-3-Clause](LICENSE).

El desarrollo cuenta con asistencia de IA y está sujeto a revisión humana. Las validaciones técnicas no constituyen una certificación de validez científica.

## Instalación y calidad

El paquete requiere Python 3.13 o superior. Las pruebas documentadas se realizaron con Python 3.13.5 en Windows y Ubuntu 24.04.

Desde la raíz del repositorio, para una instalación nueva en Windows (PowerShell):

```powershell
py -3.13 -m venv .venv
.\.venv\Scripts\python.exe -m pip install ".[excel]"
```

Para desarrollo local, con instalación editable y herramientas de calidad:

```powershell
.\.venv\Scripts\python.exe -m pip install -e ".[excel,dev]"
.\.venv\Scripts\python.exe -m unittest discover -v
.\.venv\Scripts\python.exe -m ruff check --no-cache .
.\.venv\Scripts\python.exe -m ruff format --check --no-cache .
.\.venv\Scripts\python.exe -m coverage run -m unittest discover
.\.venv\Scripts\python.exe -m coverage report
```

Dependencias ordinarias: requests, pandas y keyring. `excel` añade openpyxl; `dev` añade Ruff, coverage.py y pip-audit. Las herramientas de desarrollo no son dependencias ordinarias. Ruff comprueba errores de sintaxis/nombres/importaciones, instrucciones compactas, argumentos mutables y cierres de bucles; no certifica validez científica. No se hacen solicitudes al importar.

## Adquisición y uso independiente

Cada investigación conserva su repositorio, código, entorno, metodología y resultados. SIEI recibe una ruta absoluta, explícita o mediante `SIEI_DATOS`:

```python
from pathlib import Path

from siei import Almacen, inegi

ruta = Path.home() / "datos" / "siei"
almacen = Almacen(str(ruta))
usado = inegi.obtener("1002000001", almacen=almacen)
datos = inegi.a_dataframe(usado.contenido, numerico=True)
print(usado.estado, usado.sha256)
```

La ruta del ejemplo apunta a una carpeta de datos dentro del directorio personal del usuario. Puede sustituirse por cualquier ruta absoluta apropiada, preferentemente fuera del repositorio.

Las credenciales se leen únicamente al adquirir: servicio keyring `SIEI`, usuarios `INEGI` y `BANXICO`. No se persisten URLs autenticadas. INEGI exige un token en la ruta HTTP: evite activar registros de depuración de requests/urllib3 que puedan capturarla.

Se conservan `inegi.descargar`, `descargar_catalogo`, `a_dataframe` y `catalogo_a_dataframe`. Descargar siempre solicita bytes; obtener devuelve un recurso con almacenamiento. Solo BISE y BIE-BISE están admitidos. El banco se conserva en la identidad de consulta; la respuesta INEGI no permite verificarlo independientemente. Se contrastan ID y geografía disponible. INEGI no ofrece aquí filtro remoto de periodo; no se simula uno.

Banxico contrasta ID, fechas e intervalo sin exigir observaciones para días sin publicación. Banco Mundial contrasta país ISO, indicador, periodo, duplicados y conteos de página. Un intervalo anual explícito debe incluir todas las celdas, incluso nulos publicados: es una política conservadora del cliente, no una promesa universal de cobertura de la API. No se rellenan años ausentes ni se aceptan páginas parciales. Respuestas estructuralmente válidas sin observaciones son tablas vacías; errores de servicio y esquemas inesperados se rechazan.

Los valores publicados se mantienen separados de `valor`, una conversión Float64 explícita. Se rechazan marcadores desconocidos, valores no finitos y pérdida decimal visible. Float64 sigue siendo una aproximación binaria. Use originales y Decimal cuando necesite exactitud; `numerico=False` permite recuperar valores que no admite Float64. No se convierten automáticamente los periodos en fechas.

## Snapshots exactos: cambio intencional de interfaz

```python
# Puede cambiar el caché durante los cálculos; se fija el objeto consumido.
almacen.snapshot("investigacion_v1", [usado])
exacto = almacen.historico("investigacion_v1", inegi.clave("1002000001"))
```

Desde esta versión, `snapshot(nombre, [clave])` se rechaza porque una clave sola no identifica qué versión se consumió. Sustituya esa llamada por `[recurso]`, conservado desde la adquisición. Los snapshots antiguos de formato 1 siguen siendo recuperables; los nuevos usan formato 2. No se modifican ni migran automáticamente los antiguos.

El recurso conserva bytes y manifiesto interno inmutables. `metadatos` devuelve una copia profunda. Antes de fijar se contrastan bytes, hash, clave, procedencia y referencia histórica dentro del mismo almacén. Se rechazan recursos externos sin adquisición explícita, referencias fabricadas y claves duplicadas. Los nombres de snapshots no se sobrescriben.

Un snapshot de datos no reproduce por sí solo una investigación: también hacen falta código, entorno, decisiones metodológicas y condiciones de utilización de las fuentes.

Para añadir un proveedor, use `adquirir(headers) -> Descarga`, un `validar(bytes)` que genere un error ante contenido inválido y, opcionalmente, `describir(bytes) -> dict`. El almacén no conoce la API. Si aporta `firma_estadistica`, agrupa por clave, fuente, firma, algoritmo y `metodologia`; coloque allí todos los metadatos científicamente relevantes. Los demás metadatos siguen conservándose en la referencia exacta. Las agrupaciones antiguas no se reinterpretan ni se comparan automáticamente entre algoritmos diferentes.

## Actualización y política de conservación

```python
r = inegi.obtener("1002000001", almacen=almacen, actualizar=True)
r = inegi.obtener("1002000001", almacen=almacen, sin_conexion=True)
r = inegi.obtener("1002000001", almacen=almacen, ttl=3600)
```

TTL se expresa en segundos; `None` permite reutilizar sin vencimiento. Estados: actualizado, sin_cambios, reutilizado, desactualizado y cambio_metodologico_potencial. `ErrorActualizacion` no entrega datos viejos silenciosamente: `local()` permite recuperarlos deliberadamente. Los proveedores revalidan también respuestas recuperadas del caché.

| Campo o estructura | Significado |
|---|---|
| `comprobado` | Última comprobación HTTP correcta. |
| `ultima_adquisicion` | Último GET 200 que transfirió el cuerpo; ausente en algunos manifiestos antiguos. |
| `adquirido` | Primera adquisición registrada de esa representación y procedencia. |
| `version` | Referencia histórica exacta de bytes y metadatos. |
| `version_estadistica` | Agrupación según firma del descriptor; sin descriptor usa bytes conservadoramente. |
| Snapshot | Versión protegida por una investigación o demostración. |

Un 304 actualiza únicamente el manifiesto operativo. Un 200 idéntico tampoco crea historial nuevo. Si solo cambian encabezados HTTP, se actualizan los controles. Si cambian bytes, se conserva otra representación exacta, aunque el descriptor indique igual contenido estadístico. Para INEGI la firma excluye Header/LASTUPDATE, ordena observaciones y normaliza representaciones decimales sin alterar originales. Las firmas solo se comparan bajo el mismo algoritmo; una primera actualización puede registrar el cambio de descriptor del motor. No certifica comparabilidad científica; otros proveedores sin descriptor específico conservan la distinción por bytes.

Se utilizan validadores del mismo GET que produjo el contenido. Sin ellos se descarga y compara el hash: no se afirma haber evitado la transferencia. No hay reintentos automáticos ni consultas masivas; HTTP 429 genera error.

```text
almacen/
├── objetos/<sha256>
├── cache/<hash-clave>.json
├── historial/<hash-clave>/<version>.json
├── snapshots/<nombre>.json
└── writer.lock
```

El contenido se valida antes de publicar el índice vigente. Temporales, fsync y reemplazo en el mismo directorio protegen la operación probada. Un fallo puede dejar un objeto o historial no vigente, pero no debe sustituir el índice anterior. No se intenta adivinar una recuperación a partir del archivo más reciente.

El bloqueo usa el sistema operativo y se libera al terminar el proceso; `writer.lock` permanece y no debe borrarse para desbloquear una operación activa. Un archivo residual vacío no impide continuar. No mezcle escritores de versiones antiguas y nuevas. Los mecanismos de bloqueo y recuperación se han probado en Windows y Ubuntu 24.04 sobre los sistemas de archivos de los entornos examinados. Las unidades de red y la durabilidad ante cortes eléctricos requieren validación adicional.

```python
diagnostico = almacen.auditar_objetos()
```

La auditoría enumera objetos vigentes, históricos, protegidos, no referenciados, faltantes y errores. Es exclusivamente de simulación: no incluye una operación de eliminación. Un objeto no referenciado no constituye autorización para borrarlo. Los históricos previos se conservan. Se requieren respaldos externos al almacén.

## Catálogo actualizable y búsqueda

```python
import json

import pandas as pd

from siei import actualizar_catalogo, buscar

maestro = actualizar_catalogo(almacen=almacen, actualizar_fuentes=True)
catalogo = pd.DataFrame(json.loads(maestro.contenido))
candidatos = buscar(catalogo, "tortillas", banco="BIE-BISE")
```

La actualización comprueba catálogos BISE/BIE-BISE y el XLSX oficial de equivalencias. Usa TTL y solicitudes condicionales; reconstruye solo cuando cambian referencias de insumos o la versión de transformación. Conserva el último maestro válido ante errores. `sin_conexion=True` recupera el maestro local sin consultar fuentes.

El maestro y sus contextos tienen orden determinista; reordenar filas de una fuente no cambia su contenido canónico. Los insumos se identifican por clave, hash, versión y adquisición. El XLSX se lee sin extraer archivos al disco: límite de 10 MiB comprimidos, 100 MiB expandidos y 10,000 entradas; se rechazan rutas inseguras. Estos límites pertenecen a este catálogo, no constituyen un importador genérico de ZIP o microdatos.

Una fila por proveedor/banco/ID; las relaciones del Excel se conservan como contextos candidatos. No sustituyen identificadores ni certifican equivalencias. Las búsquedas aceptan palabras completas, frases entre comillas y filtros de ruta/geografía en el mismo contexto. Frecuencia, base y periodo requieren columnas verificadas; no se infieren del nombre. El ejemplo `examples/catalogo_local.py` permite importar archivos previos con hashes, sin HTTP.

## Metodología, exportaciones y automatización

`reexpresar` calcula explícitamente `100 * I_t / I_b` para una sola serie/geografía comparable. Rechaza referencias ausentes, duplicadas, nulas o cero. No cambia canasta ni ponderadores, ni empalma series. Los metadatos publicados y las transformaciones derivadas permanecen separados. Un índice de precios no es un precio monetario de una canasta.

```powershell
python -m siei --almacen RUTA_ABSOLUTA inegi 1002000001 --actualizar
python -m siei --almacen RUTA_ABSOLUTA catalogo --actualizar
python -m siei --almacen RUTA_ABSOLUTA buscar tortillas
python examples/manifiesto_investigacion.py DIRECTORIO_NUEVO
```

La demostración utiliza únicamente datos sintéticos y crea una investigación aislada con CSV más manifiesto JSON y Excel con hojas de observaciones, metadatos y procedencia. El manifiesto registra hashes, snapshot, periodos y software. No se declara conformidad con Frictionless Data Package. La CLI ordinaria puede exportar CSV; conserve su snapshot y procedencia por separado.

No hay tareas programadas, servidores, interfaces administrativas ni servicios permanentes. Un registro de verificaciones humanas y un comparador detallado de revisiones quedan pendientes: descargar o validar técnicamente no verifica un indicador científicamente.

## Pruebas oficiales archivadas

Configure `SIEI_ARCHIVOS` con la ruta absoluta de la carpeta que contiene las respuestas oficiales archivadas requeridas por `tests/test_archived.py`. La siguiente ruta es ilustrativa y debe adaptarse a la ubicación real de los archivos:

```powershell
$env:SIEI_ARCHIVOS = Join-Path $HOME "datos\inegi"
.\.venv\Scripts\python.exe -m unittest discover -v
```

Las dos pruebas INEGI archivadas se omiten explícitamente sin esa variable; el
ensayo INPC adicional se habilita con SIEI_INPC_PILOTO, como se explica abajo. Los demás casos son sintéticos y locales; no consumen APIs reales. Las pruebas de instalación convencional y las comprobaciones autenticadas se realizan por separado. Las capacidades y límites reales de cada proveedor deben revisarse antes de utilizarlo en resultados publicados.

## Índices históricos INPC por ciudad y genérico (ampliación local)

`from siei import inpc` incorpora el exportador oficial de
[INEGI, estructura112](https://www.inegi.org.mx/app/indicesdeprecios/Estructura.aspx?idEstructura=112),
rama **mensual, base segunda quincena de diciembre2010**. Se comprobó con tortilla
de maíz y huevo en Puebla e Iguala. Son índices de precios ciudad–genérico, no
precios promedio monetarios ni sustitutos nacionales. B0/CON-001 dispone de un wheel local verificado de la versión 0.2.0, sin publicación remota.
Los cambios históricos posteriores requieren una validación de artefacto propia.

```python
from siei import Almacen, inpc

almacen = Almacen(RUTA_ABSOLUTA_DEL_ALMACEN)
recurso = inpc.obtener(
    "252758",  # Tortilla de maíz, Puebla: ID verificado en estructura112
    generico="Tortilla de maíz",  # Control exacto de identidad contra el CSV recibido
    ciudad="Puebla, Pue.",
    inicio=2001,
    fin=2012,  # Años completos, como admite el formulario oficial
    almacen=almacen,
)
datos = inpc.a_dataframe(recurso.contenido, generico="Tortilla de maíz")
metadata = inpc.metadatos(recurso.contenido, generico="Tortilla de maíz")
almacen.snapshot("piloto_inpc_nuevo", [recurso])
exacto = almacen.historico("piloto_inpc_nuevo", inpc.clave("252758", 2001, 2012))
```

`RUTA_ABSOLUTA_DEL_ALMACEN` es una ruta definida por el investigador. No se instala
ni configura otro almacén. Se mantienen TTL, `actualizar=True`, `sin_conexion=True`
y snapshots exactos existentes. Los snapshots nunca se sobrescriben.

La exportación hace POST al formulario `Exportacion.aspx?INPtipoExporta=CSV`.
Sus campos se verificaron en el JavaScript oficial: selección `e|ID,`, tipo
`Niveles`, metadata1, orientación vertical y años explícitos. Se prefirió este
mecanismo de exportación a la automatización de navegador. La respuesta original,
incluida su fecha de consulta, se conserva como bytes; una firma estadística excluye
solo esa fecha y normaliza la representación decimal para detectar cambios reales.
No se descartan los originales ni se reescriben los archivos del proveedor.

El parser reconoce el CSV Windows-1252 del formulario y UTF-8 con BOM, valida el
identificador de serie, el genérico, la ciudad, frecuencia mensual, unidad, referencia,
duplicados, valores positivos finitos y todos los meses de los años solicitados.
Una respuesta HTTP200 con HTML de error se rechaza. Las ausencias no se imputan.
`OBS_VALUE` conserva el texto original; `valor` es una conversión numérica derivada
mediante las reglas de precisión existentes. `numerico=False` omite esa conversión.
`TIME_PERIOD` usa YYYY-MM. Los metadatos quedan también en `df.attrs['serie']`.

Los IDs son de **series completas**, no códigos de ingrediente ni códigos genéricos
intercambiables entre ciudades. El módulo exige nombres oficiales exactos y no busca
IDs mediante semejanza textual. Para ampliar la cobertura se debe verificar la ruta
mensual→ciudad→objeto del gasto→genérico en el árbol y contrastarla con la metadata
recibida. Las ramas actuales pueden mostrar «Servicio no disponible» para fechas
posteriores al cierre de la base2010; eso no significa que su CSV histórico esté vacío.

El piloto se puede adquirir y congelar con:

```powershell
.\.venv\Scripts\python.exe examples\inpc_piloto.py --almacen RUTA_ABSOLUTA_DEL_ALMACEN --salida output\inpc\mi_piloto --snapshot mi_piloto_inpc
```

Para repetirlo sin red, use otra carpeta de salida y el mismo nombre:

```powershell
.\.venv\Scripts\python.exe examples\inpc_piloto.py --almacen RUTA_ABSOLUTA_DEL_ALMACEN --salida output\inpc\repeticion --snapshot mi_piloto_inpc --sin-conexion
```

El ejemplo tiene cuatro IDs documentados, valida144 observaciones por serie durante
2001–2012 y guarda CSV derivado, metadatos y manifiesto con versiones/hashes. No
importa ni modifica IPPCN. Su evidencia real está en `output/inpc/INFORME.md`,
ignorado por Git. No se añaden dependencias nuevas.

Las pruebas ordinarias siguen sin Internet. El ensayo sobre el piloto oficial
congelado es optativo y separado:

```powershell
$env:SIEI_INPC_PILOTO = RUTA_ABSOLUTA_DE_LA_CARPETA_DEL_PILOTO
.\.venv\Scripts\python.exe -m unittest tests.test_archived.InpcArchivedTests -v
Remove-Item Env:SIEI_INPC_PILOTO
```

**Integración posterior con IPPCN.** Los índices originales permanecen en su base
estadística. Si la revisión metodológica aprueba la normalización individual a
febrero2001, la operación es explícita y se aplica fuera del motor:

```python
from siei import reexpresar

normalizado = reexpresar(datos, "2001-02", comparable=True)
# periodo = TIME_PERIOD; indice = indice_reexpresado.
# serie = metadata['serie']; recurso = versión y sha256 del recurso exacto.
# ciudad/alimento requieren la concordancia aprobada de IPPCN.
```

`comparable=True` es una declaración del investigador, no una certificación de
continuidad. Una serie retrospectiva continua no garantiza que coincida con la
versión que se utilizó en2012. El cambio de base2010 incluyó modificaciones de
clasificación; se debe revisar la apertura tortilla/tostadas antes de homologar
series anteriores. Véase el [documento histórico de INEGI](https://www.inegi.org.mx/contenidos/productos/prod_serv/contenidos/espanol/bvinegi/productos/nueva_estruc/702825070045.pdf),
secciones1.3 y1.3.1. La transición Banco de México–INEGI de2011 no se resuelve
creando un empalme manual: para este piloto se consumió una sola serie publicada
por INEGI para cada combinación, sin mezclar proveedores.

**Diagnóstico seguro.** `ErrorActualizacion` conserva su comportamiento y no devuelve
una versión vieja automáticamente. Ahora expone `codigo` y `http` cuando el proveedor
emite un `ErrorFuente` acotado; no copia mensajes arbitrarios, cuerpos ni URL de la
excepción original. Categorías: conexión, HTTP, respuesta inválida, identidad de
serie/genérico/geografía, periodicidad, referencia y cobertura. Los errores de
argumentos locales son `ValueError`. Un HTTP400 no se etiqueta como «serie inexistente»
sin evidencia: el mismo ID puede funcionar en el exportador y fallar en la API del
Banco de Indicadores. Los proveedores que aún no tipifican la causa conservan
`codigo='actualizacion'`. Consulte `local()` solo mediante una decisión explícita.


### Catálogo y exportación INPC por lotes

`inpc.catalogo(nodo, nivel=..., expandir=True, almacen=a)` reproduce el despliegue
oficial de un nodo observado. `inpc.nodos_catalogo(r.contenido)` devuelve jerarquía,
identificadores explícitos, hojas y metadatos publicados. Un nodo sin ID no es una
serie inferida ni una prueba de inexistencia; pueden repetirse consultas fallidas.

`inpc.obtener_lote(fichas, inicio=2001, fin=2012, almacen=a)` acepta hasta50 fichas
con `serie`, `generico` y `ciudad` oficiales. Guarda un CSV original multicolumna y
valida todas las identidades y todos los meses antes de publicarlo. Los IDs se
ordenan y deduplicarlos corresponde al consumidor; una repetición se rechaza.
`inpc.metadatos(bytes, serie=id)` e `inpc.a_dataframe(bytes, serie=id)` seleccionan
una columna explícita. Un CSV con varias series exige esa selección; no se escoge
silenciosamente la primera. La firma estadística excluye solo fecha de consulta.

Agrupe por años disponibles antes de exportar: una serie iniciada en2002 no cubre
la base febrero2001. No se rellena su historia ni se reexpresa automáticamente.
El almacén admite un escritor: ejecute sus adquisiciones secuencialmente y
reutilice las versiones locales. Los snapshots fijan los recursos efectivamente
consumidos; los lotes conservan también sus columnas originales adicionales.


Para adquisición diagnóstica, `obtener_lote(..., completo=False)` conserva marcadores
oficiales de ausencia, incluido `NA`, sin rellenarlos. El modo predeterminado sigue
exigiendo cobertura numérica completa, también al reutilizar un recurso guardado.
La cuadrícula de meses y las identidades se validan en ambos modos. La disponibilidad
anunciada en el árbol no garantiza ausencia de `NA` dentro del intervalo.

En nombres con comas, pase el genérico completo observado en catálogo a
`metadatos(..., serie=id, generico=nombre)` y `a_dataframe` con los mismos argumentos.
Se verifica el sufijo literal completo del título oficial; separar el título solo
por su última coma truncaría esos nombres. El título y la ruta originales se
conservan íntegros para verificar su contexto de clasificación.


## Consolidación 0.2.0 y documentación de desarrollo

Sin contexto, `inpc.metadatos` y `inpc.a_dataframe` conservan título/ruta y devuelven
`generico=None`, `generico_verificado=False`. No se infiere un nombre separando comas,
incluso cuando el último segmento parece un nombre simple. Pase `generico=nombre`
completo previamente verificado para contrastarlo con el título. Esto cambia el valor
inferido de versiones anteriores de forma intencional para evitar información engañosa.

`inpc.describir(bytes, genericos={"123": "Nombre completo"})` admite un mapa completo
por ID. `obtener` y `obtener_lote` propagan las identidades ya validadas; las nuevas
adquisiciones usan descriptores `inpc.csv.decimal.v2` o `inpc.csv.lote.decimal.v2`.
Los recursos existentes conservan sus descriptores anteriores, también offline:
no hay migración ni regeneración automática. Para reinterpretarlos se requerirá un
trabajo independiente que preserve las referencias históricas.

`inpc.catalogo` revalida contenido adquirido, de caché y offline. Su transporte
admite 200/304 bajo el contrato del almacén; el 304 se ha comprobado mediante
simulación, sin afirmar que se observó en el servicio real. Un rechazo no repara
el recurso automáticamente ni activa red durante offline.

- [Contribuir y verificar](CONTRIBUTING.md).
- [Instrucciones operativas para agentes](AGENTS.md).
- [Contratos arquitectónicos](docs/arquitectura.md).
- [Programa histórico y condiciones de B0](docs/ROADMAP.md).
- [Decisión sobre contexto INPC](docs/adr/001-contexto-inpc.md).

B0 fue aprobado tras construir y verificar su wheel desde el commit exacto.
Los resultados de la instalación editable o del wheel 0.1.0 anterior no acreditan
otros artefactos. Las ramas históricas posteriores se validarán por separado en HIST-007.


## Capacidades históricas en desarrollo (Ronda04)

B0/CON-001 fue aprobado en el commit `860e589`. Las capacidades siguientes se
implementan en ramas locales posteriores: no forman parte del wheel B0 ya validado
ni constituyen una publicación nueva. La versión no se cambia en esta ronda.

- `from siei import banxico_iqy`: parser mensual IQY, `validar`, `metadatos`,
  `a_dataframe`, `describir` y adquisición explícita sobre el almacén existente.
  `completo=True` exige cobertura solicitada; `False` admite la intersección publicada.
  `version=2` del servicio se mantiene separado de la referencia estadística recibida.
- `catalog_sources.normalizar_recurso` y `construir_catalogo_historico` conservan
  procedencia, evidencia y contextos de varias fuentes; `buscar` sigue siendo el
  buscador único. Sus nuevos filtros `intervalo` y `modo_temporal` consultan cobertura
  anunciada, sin cambiar el filtro `periodo` anterior.
- `acquisition.crear_plan` y `acquisition.ejecutar`: coordinación secuencial mediante
  callbacks, con manifiesto de progreso y checkpoints exactos. No hay descargas
  concurrentes ni reintentos universales para HTTP400/429. Un trabajo incompleto
  no produce silenciosamente un snapshot completo.

Las pruebas ordinarias son sintéticas y no requieren los originales privados.
`SIEI_IQY_ARCHIVOS` habilita el contraste IQY archivado y
`SIEI_BANXICO_DIRECTORIO` la muestra CP103. La evidencia acredita 624 pares IQY
archivados y 421 IDs de ese directorio, sin afirmar exhaustividad histórica.

Véanse [contratos y límites](docs/contratos-historicos.md),
[checkpoints operativos](docs/adr/002-checkpoints-operativos.md),
[diseño de relaciones](docs/HIST-006.md) y [estado del programa](docs/ROADMAP.md).
Toda adquisición real o uso del almacén compartido requiere autorización propia;
esta ronda utilizó únicamente respuestas existentes y almacenes temporales.

## Candidata 0.3.0

Añade finalización recuperable mediante intención persistente y marcador técnico explícito en el snapshot, junto con relaciones documentales y linaje técnico versionados. Véanse [contratos históricos](docs/contratos-historicos.md), [HIST-006](docs/HIST-006.md) y [cambios](CHANGELOG.md). Los recibos antiguos se leen; snapshots sin recibo ni intención acreditable conservan revisión manual.

Validación local completa en Windows con Python 3.13.5: 268 pruebas aprobadas sin omisiones y cobertura con ramas del 88.1176 %. La integración continua acredita Windows y Ubuntu 24.04, con 261 pruebas aprobadas y siete pruebas archivadas omitidas en cada plataforma. No se acredita compatibilidad con macOS, unidades de red ni durabilidad ante cortes eléctricos. La construcción y validación del artefacto definitivo requieren evidencia independiente. No se han realizado adquisiciones estadísticas nuevas durante la Ronda 07 ni empalmes automáticos.
