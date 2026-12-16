# Contribuir a SIEI

## Cambios y revisión

Definir problema, invariantes, alcance y permisos. Revisar `git status --short`, el diff y los archivos nuevos. Trabajar en una rama temática desde una referencia identificada; preservar cambios existentes. Añadir únicamente rutas revisadas al staging. Los commits deben separar corrección, documentación y preparación de artefactos cuando eso facilite la revisión.

Para defectos, escribir una regresión que falle por la causa esperada, aplicar la solución mínima y revisar efectos secundarios. No debilitar aserciones para ocultar fallos. Un cambio intencional de contrato requiere actualizar pruebas, documentación y criterios de compatibilidad. Los valores, identificadores y casos sintéticos no acreditan disponibilidad empírica.

## Entorno y controles

Usar el entorno virtual del proyecto. La instalación de herramientas o dependencias necesita autorización; los requisitos se declaran en `pyproject.toml`. No activar entornos de consumidores.

Desde la raíz, con dependencias ya disponibles:

```powershell
$env:PYTHONDONTWRITEBYTECODE = "1"
.\.venv\Scripts\python.exe -B -m unittest discover -v
.\.venv\Scripts\python.exe -B -m ruff check --no-cache .
.\.venv\Scripts\python.exe -B -m ruff format --check --no-cache .
.\.venv\Scripts\python.exe -B -m pip check
git diff --check
```

La suite ordinaria usa datos sintéticos y temporales. La suite ordinaria usa datos sintéticos y temporales. Las siete pruebas archivadas se habilitan mediante `SIEI_ARCHIVOS`, `SIEI_INPC_PILOTO`, `SIEI_IQY_ARCHIVOS` y `SIEI_BANXICO_DIRECTORIO`; sin los insumos correspondientes se omiten explícitamente. En ejecuciones protegidas, copiar los insumos necesarios a un temporal externo y ajustar allí el manifiesto de prueba, sin cambiar el original. Bloquear el transporte real de requests, las conexiones y keyring; restringir escrituras a ese temporal. Los subprocesos de pruebas deben conservar `PYTHONDONTWRITEBYTECODE=1` y su aislamiento.

Coverage está configurado con ramas. Sobrescribir `COVERAGE_FILE` con una ruta temporal externa antes de ejecutarlo para evitar la salida predeterminada en `.git`. No usar una ruta de almacén real para pruebas de persistencia.

```powershell
# Definir antes COVERAGE_FILE con un archivo de un directorio temporal externo.
.\.venv\Scripts\python.exe -B -m coverage run -m unittest discover
.\.venv\Scripts\python.exe -B -m coverage report
```

La cobertura mide ejecución, no validez de las aserciones. Ruff comprueba reglas estáticas y formato. `pip check` verifica requisitos instalados; `pip-audit` consulta vulnerabilidades conocidas y requiere acceso de red autorizado. Ejecutarlo sin `--fix`, con caché temporal y sin resolver o instalar dependencias cuando solo se audita el entorno. No interpretar ninguno de estos controles como certificación científica o de seguridad absoluta.

## Seguridad y originales

Las credenciales solo se consultan al adquirir y no se registran. No persistir URLs autenticadas, cuerpos de error o excepciones arbitrarias. Las pruebas usan secretos sintéticos y mocks. No añadir originales privados ni evidencia ignorada al staging; revisar su redistribución antes de publicar fixtures.

Los snapshots y las referencias históricas se preservan. Una reinterpretación genera un derivado nuevo autorizado, nunca una reescritura silenciosa. Las decisiones específicas del consumidor no pertenecen al proveedor.

## Versionado y artefactos

La versión candidata declarada es 0.3.0; el artefacto B0 0.2.0 fue validado en Ronda 03 y permanece intacto. La instalación editable puede seguir declarando una versión anterior hasta reinstalar; comprobar `importlib.metadata.version("siei")`, `siei.__file__` y el commit por separado. No reinstalar automáticamente.

Construir desde un commit exacto y un árbol limpio, con backend disponible y autorizado. `pyproject.toml` exige setuptools>=77; si falta, detener esa fase e informar el requisito. No usar aislamiento que descargue herramientas automáticamente cuando las instalaciones no están autorizadas.

Verificar hash y contenido del wheel, instalarlo sin edición en un entorno independiente autorizado y comprobar importación desde site-packages y pruebas sobre ese artefacto. Un wheel anterior no acredita el código actual. Reproducibilidad del código, de los datos y de los bytes del wheel son garantías diferentes.

Una referencia común aprobada requiere todas las verificaciones del roadmap, incluido el artefacto; B0 ya las completó. Push, merge a main, tags y releases requieren autorización expresa; la CI existente no los autoriza por sí misma.


## Pruebas históricas y worktrees

Los worktrees de Ronda04 usan entornos propios y dependencias declaradas. Comprobar
`siei.__file__`: al probar fuentes debe apuntar al src de ese worktree, sin reutilizar
la instalación editable antigua. La validación de un wheel exige una instalación
no editable independiente, como se describe arriba.

Además de las variables archivadas anteriores, `SIEI_IQY_ARCHIVOS` apunta a una
carpeta externa con `http/` y `SIEI_BANXICO_DIRECTORIO` al HTML autorizado. Ambas son
optativas; sin materiales externos la suite ordinaria debe funcionar y marcar esas
pruebas como omitidas. No copiar fixtures privados a Git. Para controles protegidos,
usar copias temporales, bloquear red/credenciales y escrituras compartidas también
en subprocesos, y guardar coverage fuera del árbol.

Registrar los hallazgos de pip-audit con la versión efectiva y distinguir herramientas
(instalador, linter, auditor) de dependencias runtime. No usar --fix ni actualizar el
entorno de desarrollo compartido sin autorización. Un resultado funcional verde no
oculta avisos de seguridad o límites de plataforma pendientes.
