# SIEI

**Sistema de Información Económica para la Investigación**

Biblioteca de Python para adquirir, validar, conservar y reutilizar información económica de fuentes oficiales. Centraliza el almacenamiento de datos y sus versiones sin sustituir la metodología ni el código de cada investigación.

- Autor: Nahum Caleb Juarez Espinosa.
- Versión: 0.1.0 (experimental).
- Licencia: [BSD-3-Clause](LICENSE).

El desarrollo cuenta con asistencia de IA y está sujeto a revisión humana. Las validaciones técnicas no constituyen una certificación de validez científica.

## Instalación y calidad

El paquete requiere Python 3.13 o superior. Las pruebas documentadas se realizaron con Python 3.13.5 en Windows.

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

El bloqueo usa el sistema operativo y se libera al terminar el proceso; `writer.lock` permanece y no debe borrarse para desbloquear una operación activa. Un archivo residual vacío no impide continuar. No mezcle escritores de versiones antiguas y nuevas. Se ha probado Windows; la rama POSIX y las unidades de red requieren validación adicional.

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

Las dos pruebas archivadas se omiten explícitamente sin esa variable. Los demás casos son sintéticos y locales; no consumen APIs reales. Las pruebas de instalación convencional y las comprobaciones autenticadas se realizan por separado. Las capacidades y límites reales de cada proveedor deben revisarse antes de utilizarlo en resultados publicados.
